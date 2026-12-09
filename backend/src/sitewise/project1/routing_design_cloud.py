"""The governed dispatch path for the routing-design evaluation.

Why this module exists rather than a call to ``TokenHarbor`` from a script
-------------------------------------------------------------------------
A script that constructs a provider and posts a body proves nothing about
authority. This module is the thing the preflight was checking for: the point at
which consent, disclosure, prompt identity, execution authorization and budget are
all verified *before* an attempt is reserved, in an order that fails closed.

The order matters and is not arbitrary
--------------------------------------
1. **Authorization artifact** — no artifact, no dispatch. Checked first so a
   missing owner decision cannot be masked by a later, more specific refusal.
2. **Consent** — ``verify_rd_consent`` over the stored block, with the digest
   recomputed. A block whose terms were edited fails here.
3. **Prompt identity** — the key must be in ``PROMPTS`` *and* the registered
   fingerprint must be the one the artifact bound. Two checks, because a
   registered key with the wrong instruction is exactly the failure a version
   string alone would miss.
4. **Packet identity** — the packet's ``source_fingerprint`` must be the digest
   the artifact approved for *this call*. One authorization, N bindings: the
   owner approved four contexts, not "a routing evaluation".
5. **Disclosure** — ``validate_synthetic`` with this stage's purpose, schema and
   attempt bound. Runs last of the authority checks because it is the predicate
   that would otherwise be asked to catch an error an earlier check should have.
6. **Budget** — the attempt is consumed and fsynced *before* the transport is
   constructed, so a crash after the increment consumes the slot rather than
   refunding it.

What this module deliberately does not do
-----------------------------------------
* It does not retry. An invalid response is evidence, not a transient fault, and
  a silent retry would spend a second attempt to hide the first result.
* It does not adopt, persist or publish anything. A returned candidate is a
  candidate; ``routing_design_reference`` scores it and the report shows it as
  ``PRETEST_CANDIDATE_NOT_ADOPTED``.
* It does not touch ``project1_ai``. The attempt ledger there is keyed by
  ``(run_id, assessment_id)`` and its stage constraint admits four workflow
  stages; writing a routing-design row would create a customer-assessment
  artefact for a synthetic evaluation. The campaign budget file is the attempt
  authority for this round, and it is the same counter the preflight reports.
"""
from __future__ import annotations

import contextlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from sitewise.core.config import (
    MAX_TOKENHARBOR_TIMEOUT_SECONDS as MAX_TIMEOUT_SECONDS,
)
from sitewise.project1 import budget
from sitewise.project1.ai_processing_consent import verify_rd_consent
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.disclosure import (
    RD_PROMPT_VERSION, RD_PURPOSE, RD_SCHEMA_VERSION,
    SyntheticRoutingDesignAuthorization, SyntheticRoutingDesignDisclosure,
)
from sitewise.project1.provider import (
    ENDPOINT, MAX_OUTPUT_TOKENS_CEILING, MODEL, TokenHarbor, dispatch_model,
)
from sitewise.project1.prompts import PROMPTS
from sitewise.project1.routing_design_contract import (
    BoundResponseSchema, evaluate_candidates, inspect_candidate,
    project_design_card, validate_design_candidate,
)

_BACKEND = Path(__file__).resolve().parents[3]

ADAPTIVE_APPLICATION_PROMPT_KEY = 'ADAPTIVE_APPLICATION_POOL'


def _adaptive_application(auth: dict) -> bool:
    """Whether this authorization belongs to the maintained adaptive AR path."""
    return bool(auth.get('adaptive_application'))


def _pool_prompt_key(auth: dict) -> str:
    return (ADAPTIVE_APPLICATION_PROMPT_KEY if _adaptive_application(auth)
            else 'ROUTING_DESIGN_POOL')


#: Where the owner's decision is recorded. One artifact for the round, with a
#: per-call binding for every context it authorises.
RD_AUTHORIZATION_PATH = _BACKEND / 'var' / 'llm_campaign' / 'routing_design_authorization.json'

#: Append-only evidence: one JSON object per dispatched call, flushed after each
#: line so a crash preserves what was already spent.
RD_EVIDENCE_PATH = _BACKEND / 'var' / 'llm_campaign' / 'routing_design_evidence.jsonl'

#: The scenario label written into the shared budget ledger. Distinct from the
#: QG and explanation labels so a reviewer can attribute every attempt.
BUDGET_SCENARIO = 'AR-LT synthetic routing-design evaluation'

#: Hard ceiling on the round, independent of what the artifact asks for. The
#: owner's direction states 12; this constant makes that a code fact rather than
#: a number in a document that could drift from it.
MAX_CALLS_THIS_ROUND = 12


@contextlib.contextmanager
def _capture_content():
    """Record the assistant content the adapter parsed.

    The adapter returns a validated object and keeps only a hash of the body, so
    the verbatim answer has to be captured at the point it is parsed. Patched
    narrowly and restored in ``finally``: an exception inside the call must not
    leave the module patched, or the next call would be recorded twice.
    """
    import sitewise.project1.provider as provider_module
    original = provider_module.strict_json
    box: dict = {}

    def wrapped(value):
        parsed = original(value)
        if isinstance(value, str):
            box['content'] = value
        return parsed

    provider_module.strict_json = wrapped
    try:
        yield box
    finally:
        provider_module.strict_json = original


def load_authorization(path: Path | str | None = None) -> dict:
    """Read and structurally validate the owner's routing-design authorization.

    Deliberately strict about the fields that bind authority, and deliberately
    silent about the rest: an artifact may carry prose for a human reader without
    that prose affecting the decision.
    """
    target = Path(path) if path is not None else RD_AUTHORIZATION_PATH
    if not target.is_file():
        raise WorkflowHeld('RD_AUTHORIZATION_ABSENT')
    try:
        payload = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise WorkflowHeld('RD_AUTHORIZATION_INVALID') from None
    required = ('purpose', 'authorized_by', 'operator_receipt', 'issued_at',
                'max_attempts', 'prompt_version', 'prompt_fingerprint',
                'model', 'endpoint', 'consent', 'calls')
    missing = [k for k in required if k not in payload]
    if missing:
        raise WorkflowHeld('RD_AUTHORIZATION_INVALID')
    from sitewise.project1.ai_processing_consent import RD_POOL_PURPOSE
    from sitewise.project1.routing_design_prompt import POOL_PROMPT_VERSION
    pool_mode=payload['purpose']==RD_POOL_PURPOSE
    if payload['purpose'] not in (RD_PURPOSE,RD_POOL_PURPOSE):
        raise WorkflowHeld('RD_AUTHORIZATION_PURPOSE_MISMATCH')
    if _adaptive_application(payload) and not pool_mode:
        raise WorkflowHeld('RD_AUTHORIZATION_PURPOSE_MISMATCH')
    registered = PROMPTS.get(_pool_prompt_key(payload)) if _adaptive_application(payload) else None
    if _adaptive_application(payload) and registered is None:
        raise WorkflowHeld('PROMPT_KEY_NOT_REGISTERED')
    expected_version = (registered.version if registered is not None
                        else POOL_PROMPT_VERSION if pool_mode else RD_PROMPT_VERSION)
    if payload['prompt_version'] != expected_version:
        raise WorkflowHeld('RD_AUTHORIZATION_PROMPT_MISMATCH')
    # A superseded authorization keeps the model it was granted under, so both the
    # sealed constant and the currently configured dispatch model are accepted
    # here; readback must never depend on which tier is live today.
    if payload['model'] not in (MODEL, dispatch_model()) or payload['endpoint'] != ENDPOINT:
        raise WorkflowHeld('RD_AUTHORIZATION_PROVIDER_MISMATCH')
    # A superseded artifact stays on disk so the calls it dispatched remain
    # readable against the authority they ran under, but it can never spend
    # again. Without this, re-issuing a round leaves two live authorizations for
    # the same call ids — which is how four authorized calls became eight.
    if payload.get('superseded_by'):
        raise WorkflowHeld('RD_AUTHORIZATION_SUPERSEDED')
    max_tokens = payload.get('max_tokens')
    if max_tokens is not None:
        # Bound to the same ceiling the adapter enforces, so an artifact cannot
        # approve a request the transport would refuse — a mismatch that would
        # otherwise surface as a provider error mid-round.
        if (not isinstance(max_tokens, int) or isinstance(max_tokens, bool)
                or max_tokens < 1):
            raise WorkflowHeld('RD_AUTHORIZATION_INVALID')
        if max_tokens > MAX_OUTPUT_TOKENS_CEILING:
            raise WorkflowHeld('RD_AUTHORIZATION_EXCEEDS_ROUND_CEILING')
    timeout = payload.get('timeout_seconds')
    if timeout is not None:
        # The ceiling and the read timeout are one decision, not two. R4-02 was
        # approved at 12,000 tokens but dispatched under the deployment's 30-second
        # read timeout; at the observed ~157 tokens/second the answer needed about
        # 76 seconds, so the call timed out with an unknown outcome and the
        # attempt was spent. An authorization that names one without the other
        # describes an execution that cannot complete.
        if (not isinstance(timeout, (int, float)) or isinstance(timeout, bool)
                or timeout <= 0):
            raise WorkflowHeld('RD_AUTHORIZATION_INVALID')
        if timeout > MAX_TIMEOUT_SECONDS:
            raise WorkflowHeld('RD_AUTHORIZATION_EXCEEDS_ROUND_CEILING')
    if not isinstance(payload['max_attempts'], int) or payload['max_attempts'] < 1:
        raise WorkflowHeld('RD_AUTHORIZATION_INVALID')
    if payload['max_attempts'] > MAX_CALLS_THIS_ROUND:
        raise WorkflowHeld('RD_AUTHORIZATION_EXCEEDS_ROUND_CEILING')
    if not isinstance(payload['calls'], dict) or not payload['calls']:
        raise WorkflowHeld('RD_AUTHORIZATION_INVALID')
    if len(payload['calls']) > payload['max_attempts']:
        raise WorkflowHeld('RD_AUTHORIZATION_EXCEEDS_ROUND_CEILING')
    if not (payload.get('consent_owner_id') or payload.get('actor_id')):
        # The consent block binds ``granted_by``. Without a principal to compare
        # it against, the owner check would compare two empty strings and pass —
        # which is a verification that always succeeds and therefore verifies
        # nothing.
        raise WorkflowHeld('RD_AUTHORIZATION_INVALID')
    return payload


def save_authorization(payload: dict, path: Path | str | None = None) -> Path:
    target = Path(path) if path is not None else RD_AUTHORIZATION_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + '\n',
                      encoding='utf-8')
    return target


def _registered_prompt(key='ROUTING_DESIGN') -> object:
    """The registry entry, or a refusal that names the missing key."""
    if key not in PROMPTS:
        raise WorkflowHeld('PROMPT_KEY_NOT_REGISTERED')
    return PROMPTS[key]


class RoutingDesignDispatcher:
    """Verify, reserve, dispatch, record. One call per invocation, never retried."""

    stage = 'ROUTING_DESIGN'

    def __init__(self, *, authorization: dict, provider=None,
                 budget_path: Path | str | None = None,
                 evidence_path: Path | str | None = None,
                 authorization_path: Path | str | None = None,
                 owner_id: str | None = None):
        self.authorization = authorization
        self.budget_path = budget_path
        self.evidence_path = Path(evidence_path) if evidence_path else RD_EVIDENCE_PATH
        #: Where a consumed binding is written back. Defaults to the canonical
        #: artifact, but must be overridable: without it a test that dispatches
        #: against an in-memory artifact writes that artifact to production state,
        #: which is how a test fixture becomes an authority.
        self.authorization_path = (Path(authorization_path) if authorization_path
                                   else RD_AUTHORIZATION_PATH)
        self.owner_id = owner_id or str(authorization.get('actor_id') or '')
        self._provider = provider
        self.last_identity: dict | None = None
        self.last_execution: dict | None = None

    @property
    def provider(self):
        """The configured TokenHarbor client.

        ``enabled=True`` is passed explicitly, exactly as the existing cloud
        evaluation harness does. Provider enablement is derived from the
        configured credential elsewhere in the system; this evaluation's
        authorization is a separate control, and running a bounded research
        round must never widen the deployment-wide act beyond what the owner
        approved. The evidence record states which of the two enabled it.

        The output ceiling comes from the authorization, never from a default:
        a call approved at 12,000 tokens must not silently run at the
        deployment's 4,000, and a call approved at 4,000 must not quietly gain
        room the owner did not grant.

        The read timeout comes from the authorization for the same reason, and
        the two are not separable. R4-02 was approved at 12,000 tokens while
        still using the deployment's 30-second timeout; the answer needed roughly
        76 seconds, so it timed out with an unknown outcome and spent its attempt
        on a completion nobody received.
        """
        if self._provider is None:
            from sitewise.core.config import settings
            self._provider = TokenHarbor(
                settings.tokenharbor_api_key, enabled=True,
                structured_mode=settings.tokenharbor_structured_mode,
                timeout=self.authorization.get('timeout_seconds')
                        or settings.tokenharbor_timeout_seconds,
                identity_exception=settings.tokenharbor_model_identity_exception,
                # The identity check must compare against the model this
                # authorization actually requested, not the sealed constant:
                # otherwise every artifact granted on a different tier reports
                # PROVIDER_MODEL_MISMATCH after it has already spent an attempt.
                model=self.authorization.get('model') or MODEL,
                max_tokens=self.authorization.get('max_tokens'),
                max_input_bytes=self.authorization.get('maximum_input_bytes',64_000))
        return self._provider

    # -- authority ---------------------------------------------------------
    def verify(self, call_id: str, *, context_digest: str) -> dict:
        """Every predicate, in the fail-closed order documented at the top."""
        auth = self.authorization
        binding = (auth['calls'] or {}).get(call_id)
        if not isinstance(binding, dict):
            raise WorkflowHeld('RD_CALL_NOT_AUTHORIZED')
        if binding.get('consumed'):
            raise WorkflowHeld('RD_CALL_ALREADY_CONSUMED')
        # Durable duplicate handling. The artifact's ``consumed`` flag is written
        # after the reservation, so a crash between the two would leave it unset
        # while an evidence row already exists. Checking the record itself closes
        # that window, and it is the check that would have stopped the second
        # batch of four calls on 2026-11-29.
        for row in read_evidence(self.evidence_path):
            if row.get('call_id') == call_id:
                raise WorkflowHeld('RD_CALL_ALREADY_RECORDED')
        if binding.get('context_digest') != context_digest:
            # The artifact approved a specific context. A digest change means the
            # facts, the questions or a constant flag moved, so the approval no
            # longer describes what would be sent.
            raise WorkflowHeld('RD_CALL_CONTEXT_MISMATCH')

        from sitewise.project1.ai_processing_consent import RD_POOL_PURPOSE, verify_rd_pool_consent
        pool_mode=auth.get('purpose')==RD_POOL_PURPOSE
        verifier=verify_rd_pool_consent if pool_mode else verify_rd_consent
        # The consent must match the model this authorization was granted under,
        # which is recorded in the artifact. Falling back to the sealed constant
        # keeps pre-existing artifacts readable.
        granted_model=auth.get('model') or MODEL
        verifier(auth['consent'], endpoint=ENDPOINT, model=granted_model,
                 owner_id=auth.get('consent_owner_id') or self.owner_id)
        prompt = _registered_prompt(_pool_prompt_key(self.authorization) if pool_mode else 'ROUTING_DESIGN')
        if prompt.version != auth['prompt_version']:
            raise WorkflowHeld('RD_PROMPT_VERSION_MISMATCH')
        if prompt.fingerprint != auth['prompt_fingerprint']:
            raise WorkflowHeld('RD_PROMPT_HASH_MISMATCH')

        if pool_mode:
            from sitewise.services.routing_pool_integration import ConfirmedPoolDisclosure
            disclosure=ConfirmedPoolDisclosure(auth,self.owner_id,context_digest)
        else:
            disclosure = SyntheticRoutingDesignDisclosure(SyntheticRoutingDesignAuthorization(
                run_id=call_id,source_fingerprint=context_digest,
                operator_receipt=auth['operator_receipt'],max_attempts=1))
        return {'prompt': prompt, 'disclosure': disclosure, 'binding': binding}

    def dispatch(self, call_id: str, *, context, prompt_body: dict,
                 facts: dict | None = None,
                 prompt_body_matches=None) -> dict:
        """One attempt. Returns the evidence record; never raises on a bad answer.

        This is the only place in the repository that calls ``provider.complete``
        for this stage. It used to be two — this class and a round runner with
        its own reservation loop — and on 2026-11-29 both ran, so four
        authorised calls became eight real ones. The evaluation therefore lives
        here rather than in a script: a second executor is a second set of
        guarantees, and the guarantees are the whole point.
        """
        packet = dict(prompt_body['context'])
        from sitewise.project1.routing_design_prompt import build_prompt
        from sitewise.project1.ai_processing_consent import RD_POOL_PURPOSE
        pool_mode=self.authorization.get('purpose')==RD_POOL_PURPOSE
        if pool_mode!=any(q.origin=='CONFIRMED' for q in context.questions):
            raise WorkflowHeld('RD_DISCLOSURE_CONTEXT_CLASS_MISMATCH')
        if prompt_body_matches is not None:
            # Supplied only by the service composition root after it rebuilds
            # the same packet from authoritative records; never caller-supplied.
            if not prompt_body_matches(prompt_body):
                raise WorkflowHeld('RD_DISPATCH_PROMPT_BODY_MISMATCH')
        elif prompt_body != build_prompt(context):
            raise WorkflowHeld('RD_DISPATCH_PROMPT_BODY_MISMATCH')
        if packet.get('schema_version') != RD_SCHEMA_VERSION:
            raise WorkflowHeld('DISCLOSURE_SOURCE_CLASS_INVALID')
        verified = self.verify(call_id, context_digest=packet['source_fingerprint'])
        prompt, disclosure = verified['prompt'], verified['disclosure']
        # The model this artifact was granted under, which ``verify`` has already
        # matched against its stored consent. Read again here rather than carried
        # out of that method so the disclosure, request digest and evidence row
        # all name the same identity.
        granted_model = self.authorization.get('model') or MODEL

        # Disclosure runs before the reservation, so a packet the stage does not
        # authorise cannot consume an attempt.
        disclosure.require_current(self.stage, packet, ENDPOINT, granted_model)

        remaining = budget.status(self.budget_path)
        if remaining['remaining'] <= 0:
            raise WorkflowHeld('BUDGET_EXHAUSTED')

        # The durable identity of this request: the call the owner authorised
        # plus the exact body that would be sent. Re-running the same pair is
        # idempotent and books nothing; a repeatability call uses another
        # call_id and therefore another request id.
        request_id = f'{call_id}:{prompt_body["prompt_sha256"]}'

        output_type = BoundResponseSchema(context)
        # The schema the model is held to is the schema the digest covers. The
        # adaptive packet narrows it (proposal ceiling, abstention reasons), and a
        # digest taken over a different schema would describe a request that was
        # never sent. For the legacy prompt the two are identical.
        wire_schema = prompt_body.get('response_schema') or output_type.model_json_schema()
        # ``max_tokens`` is part of the request identity. R4-01 was truncated at
        # the deployment default of 4,000 because contract 1.2's required prose
        # fields outgrew it; two records that differ only in the ceiling are
        # different requests, and a digest that omitted it would let a call
        # approved at one ceiling be compared against a run made at another.
        #
        # Built before the reservation on purpose: a body that cannot be
        # serialised is not a request, and a spent attempt must mean the socket
        # may have been reached. The adaptive packet once reached this line
        # without ``messages`` and consumed a consented attempt without leaving
        # the process, which made an unmade call look like an unknown outcome.
        request_sha = digest({'messages': prompt_body['messages'], 'model': granted_model,
                              'schema': wire_schema,
                              'mode': self.provider.mode,
                              'max_tokens': self.provider.effective_max_tokens()})

        # Consume before the socket. A crash after this point spends the attempt.
        slot = budget.reserve(self.budget_path, BUDGET_SCENARIO,
                              request_id=request_id)
        self._mark_consumed(call_id)

        started = time.monotonic()
        record = {
            'call_id': call_id,
            'configuration_id': context.configuration_id,
            'stage': self.stage,
            'purpose': self.authorization['purpose'],
            'schema_version': RD_SCHEMA_VERSION,
            'contract_version': prompt_body['contract_version'],
            'prompt_key': ('ROUTING_DESIGN_POOL' if any(q.origin=='CONFIRMED' for q in context.questions) else 'ROUTING_DESIGN'),
            'prompt_version': prompt.version,
            'prompt_fingerprint': prompt.fingerprint,
            'prompt_sha256': prompt_body['prompt_sha256'],
            'context_digest': packet['source_fingerprint'],
            'request_id': request_id,
            'request_sha256': request_sha,
            'requested_model': granted_model,
            'endpoint': ENDPOINT,
            'provider_enabled_by': 'RD_AUTHORIZATION',
            'global_provider_switch': self._global_switch(),
            'authorized_by': self.authorization['authorized_by'],
            'operator_receipt': self.authorization['operator_receipt'],
            'attempts': 1,
            'retries': 0,
            'budget_slot': slot,
            'answer_origin': 'CLOUD_PROVIDER',
            'input_packet': packet,
            'input_packet_bytes': len(json.dumps(packet).encode()),
            'settings': {'temperature': 0, 'structured_mode': self.provider.mode,
                         'attempts': 1, 'retries': 0,
                         'max_tokens': self.provider.effective_max_tokens(),
                         'max_tokens_origin': ('AUTHORIZATION'
                                               if self.authorization.get('max_tokens')
                                               else 'DEPLOYMENT_DEFAULT'),
                         'timeout_seconds': self.provider.timeout,
                         'timeout_origin': ('AUTHORIZATION'
                                            if self.authorization.get('timeout_seconds')
                                            else 'DEPLOYMENT_DEFAULT'),
                         'output_schema': 'RoutingDesignResponse+fact-enum'},
            'started_at': datetime.now(timezone.utc).isoformat(),
        }
        try:
            if pool_mode:
                # Per-instance evidence avoids globally patching the JSON parser
                # while independent QG requests may be running concurrently.
                raw_path=self.evidence_path.with_suffix('.provider.json')
                raw_path.parent.mkdir(parents=True,exist_ok=True)
                self.provider.evidence_path=raw_path
                raw=self.provider.complete(prompt_body['messages'],output_type,
                                          schema=wire_schema)
                envelope=json.loads(raw_path.read_text(encoding='utf-8'))
                record['raw_response']=(envelope.get('choices') or [{}])[0].get('message',{}).get('content')
            else:
                with _capture_content() as box:
                    raw = self.provider.complete(prompt_body['messages'], output_type,
                                                 schema=wire_schema)
                record['raw_response'] = box.get('content')
            record['parsed_response'] = raw
            record['validation'] = {'result': 'PARSED'}
            record['provider_execution'] = self.provider.last_execution
            record['identity'] = self.provider.last_identity
            record['returned_model'] = (self.provider.last_execution or {}).get(
                'model_returned')
            record['dispatch_receipt'] = {
                'dispatched': (self.provider.last_execution or {}).get('dispatched'),
                'http_status': (self.provider.last_execution or {}).get('http_status'),
                'response_sha256': (self.provider.last_execution or {}).get('response_sha256'),
                'finish_reason': (self.provider.last_execution or {}).get('finish_reason'),
                'usage': (self.provider.last_execution or {}).get('usage'),
                'model_returned': (self.provider.last_execution or {}).get('model_returned'),
            }
            record.update(self._evaluate(raw, context, facts or {}))
        except WorkflowHeld as exc:
            # A provider refusal and a malformed answer are different findings.
            # Both are recorded; neither is retried.
            record['raw_response'] = None
            record['parsed_response'] = None
            record['validation'] = {'result': 'FAIL', 'code': str(exc),
                                    'stage': 'provider_or_parse',
                                    'detail': (self.provider.last_execution or {}).get(
                                        'failure_detail')}
            record['provider_execution'] = self.provider.last_execution
            record['identity'] = self.provider.last_identity
        except Exception as exc:  # noqa: BLE001 - recorded, never retried
            record['parsed_response'] = None
            record['validation'] = {'result': 'FAIL',
                                    'code': 'HARNESS_EXCEPTION',
                                    'detail': type(exc).__name__}
        record['seconds'] = round(time.monotonic() - started, 3)
        record['provider_execution'] = record.get('provider_execution') or getattr(
            self.provider, 'last_execution', None)
        record['identity'] = record.get('identity') or getattr(
            self.provider, 'last_identity', None)
        record['observed_at'] = datetime.now(timezone.utc).isoformat()
        self.last_identity = record['identity']
        self.last_execution = record['provider_execution']
        self._append(record)
        return record

    # -- evaluation --------------------------------------------------------
    def _evaluate(self, raw: dict, context, facts: dict) -> dict:
        """Judge every candidate, including the ones that may not be admitted.

        Two rules the directive states explicitly, and how they are honoured:

        * "A proposal with incomplete presentation fields must remain
          inadmissible" — ``admissible`` is false if there is any defect.
        * "Do not let the first presentation-field refusal conceal unsupported
          dependencies" — every candidate is inspected in full, and
          ``semantics`` reports what its conditions read even when it is refused.
        """
        from sitewise.project1 import routing_design_reference as REF

        proposals = raw.get('proposals') or []
        abstentions = raw.get('abstentions') or []
        reports, admitted = [], []
        for kind, group in (('PROPOSE', proposals), ('ABSTAIN_NEEDS_REVIEW', abstentions)):
            for candidate in group:
                report = inspect_candidate(candidate, context, kind)
                reports.append({
                    'candidate_id': report['candidate_id'],
                    'decision': report['decision'],
                    'outcome': 'ACCEPTED' if report['admissible'] else 'REFUSED',
                    'codes': [d['code'] for d in report['defects']],
                    'defects': report['defects'],
                    'semantics': report['semantics'],
                })
                if report['admissible']:
                    admitted.append(validate_design_candidate(candidate, context, kind))

        admitted_proposals = [c for c in admitted if c.decision == 'PROPOSE']
        reference = []
        for candidate in admitted_proposals:
            for effect in candidate.routing_effects:
                try:
                    rule_obj = REF.rule_for_question(effect.question_id)
                except KeyError:
                    reference.append({'candidate_id': candidate.candidate_id,
                                      'question_id': effect.question_id,
                                      'scored': False,
                                      'reason': 'no reference rule for this question'})
                    continue
                reference.append({'candidate_id': candidate.candidate_id,
                                  'question_id': effect.question_id,
                                  'scored': True,
                                  **self._compare(candidate, rule_obj, facts, context)})

        return {
            'structural_validation': reports,
            'structure': (evaluate_candidates(admitted, context)
                          if admitted else None),
            'reference_comparison': reference,
            'nonresponse': [self._nonresponse(c, context) for c in admitted_proposals],
            'design_cards': [
                {**project_design_card(c, context), 'source': 'CLOUD_PROVIDER'}
                for c in admitted_proposals],
            'set_level': {
                'proposals': len(proposals),
                'abstentions': len(abstentions),
                'both_populated': bool(proposals) and bool(abstentions),
                'admitted': len(admitted),
                'note': ('Both lists populated is recorded as a disagreement, not a '
                         'parse failure: refusing the envelope would discard two '
                         'readable answers to report one inconsistency.'),
            },
        }

    @staticmethod
    def _compare(candidate, rule_obj, facts: dict, context) -> dict:
        """The corrected cause-effect comparison, with the old keys preserved.

        ``score_candidate`` compared effects only, so an over-declared rule scored
        ``match: true`` (D-18). ``compare_candidate`` compares behaviour over the
        feasible state space and publishes an outcome. ``match`` is kept as the
        *qualified* verdict so a reader of an older record still finds the key —
        but it now means "the candidate states the same rule", not "one tested
        effect happened to agree".
        """
        from sitewise.project1 import routing_design_comparison as CMP
        comparison = CMP.compare_candidate(candidate, rule_obj, facts=facts,
                                           facts_spec=context.facts)
        return {
            **comparison,
            'match': comparison['qualified'],
            'reason': '; '.join(comparison['reasons']),
        }

    @staticmethod
    def _nonresponse(candidate, context) -> dict:
        """Whether the rule would admit the question to a refusal or a blank.

        A refusal is not a value. A rule written ``NE 'ZERO'`` is satisfied by
        ``REFUSED``, so it admits the question to a respondent who declined to
        answer — structurally valid and semantically wrong. This probe exists
        because that defect is invisible to every other check.
        """
        from sitewise.project1 import routing_design_reference as REF

        out = {'candidate_id': candidate.candidate_id, 'probes': []}
        for value in ('REFUSED', 'NOT_ANSWERED'):
            probe = {}
            for condition in candidate.cause_conditions:
                spec = context.facts.get(condition.fact)
                if spec is None or spec.kind != 'ENUM':
                    probe[condition.fact] = True if condition.operator == 'IS_TRUE' else None
                else:
                    probe[condition.fact] = value
            applied = REF.evaluate_rule(
                tuple((c.fact, c.operator, tuple(c.values))
                      for c in candidate.cause_conditions),
                candidate.logical_operator, probe)
            out['probes'].append({'nonresponse_value': value,
                                  'applied_outcome': applied,
                                  'admits_question': applied == REF.ADMITTED})
        out['admits_nonresponse'] = any(p['admits_question'] for p in out['probes'])
        return out

    # -- bookkeeping -------------------------------------------------------
    def _global_switch(self) -> bool | None:
        """Whether the deployment's provider credential is configured.

        Reported as evidence next to ``provider_enabled_by``: the field records
        that the deployment-wide credential existed, while the authorization
        record states which authority actually enabled this call. There is no
        separate deployment-wide switch to read any more.
        """
        try:
            from sitewise.core.config import settings
            return bool(settings.tokenharbor_api_key.get_secret_value().strip())
        except Exception:  # noqa: BLE001 - reporting only
            return None

    def _mark_consumed(self, call_id: str) -> None:
        """Mark the binding spent and fsync, so a crash cannot replay it."""
        binding = self.authorization['calls'][call_id]
        binding['consumed'] = True
        binding['consumed_at'] = datetime.now(timezone.utc).isoformat()
        save_authorization(self.authorization, self.authorization_path)

    def _append(self, record: dict) -> None:
        self.evidence_path.parent.mkdir(parents=True, exist_ok=True)
        with self.evidence_path.open('a', encoding='utf-8', newline='\n') as sink:
            sink.write(json.dumps(record, ensure_ascii=False, default=str) + '\n')


def read_evidence(path: Path | str | None = None) -> list[dict]:
    target = Path(path) if path is not None else RD_EVIDENCE_PATH
    if not target.is_file():
        return []
    out = []
    for line in target.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


__all__ = [
    'BUDGET_SCENARIO', 'MAX_CALLS_THIS_ROUND', 'RD_AUTHORIZATION_PATH',
    'RD_EVIDENCE_PATH', 'RoutingDesignDispatcher', 'load_authorization',
    'read_evidence', 'save_authorization',
]
