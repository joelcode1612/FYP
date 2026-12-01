"""QG V7 generation over HTTP: one objective, many questions, one attempt.

Why this module exists
----------------------
Two generation pathways already exist and they answer different questions:

* ``api/v1/qg_candidate_live.py`` — the legacy batch. It walks *objectives* and
  makes one governed attempt per objective, so ``selected[:quantity]`` bounds
  the number of objectives attempted, and one objective can never yield more
  than one question. Its own docstring says so.
* ``project1/qg_v7.py`` — the V7 contract. One attempt covers every selected
  objective and returns a *list* of questions per objective, bounded by
  ``policy.requested_count``.

This module exposes the second one. It does not re-implement either: it composes
``qg_v7_input.build_input`` (source binding), ``qg_v7.validate_output``
(integrity), ``qg_authorization`` + ``qg_attempt`` (spend accounting),
``provider.TokenHarbor`` (dispatch) and ``qg_v7_store`` (persistence).

The quantity question
---------------------
``quantity`` here means *new questions*, never *objectives*. One selected
objective with ``quantity=10`` is one authorization, one attempt, one dispatch,
and up to ten persisted questions. A shortfall is reported with the reasons the
model gave, never padded.
"""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import text

from sitewise.core import config as core_config
from sitewise.project1 import provider as provider_module
from sitewise.project1 import qg_attempt, qg_authorization, qg_v7_store
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.prompts import PROMPTS
from sitewise.project1.qg_v7 import (
    PROMPT_KEY, CandidateService, Input, Output, validate_output,
)
from sitewise.project1.qg_v7_input import build_input

SERVICE_VERSION = 'QG-V7-HTTP/1'

#: The only model identities this deployment may dispatch. A request naming
#: anything else is refused rather than silently mapped onto one of these.
ALLOWED_MODELS = (
    'deepseek-v4.1-flash-1017',
    'deepseek-v4.1-flash-1017-fast',
    'mimo-v2.6-flash:free',
)


class QgV7Refused(WorkflowHeld):
    """A named refusal with the HTTP status the route should return."""

    def __init__(self, code: str, status: int = 409, detail: dict | None = None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.detail = detail or {}


def _bind(conn, actor_id) -> None:
    from sitewise.repositories.m2_context_bindings import bind_restricted_principal
    from sitewise.services.business_context_v1 import ContextRefused
    try:
        bind_restricted_principal(conn, actor_id)
    except ContextRefused as exc:
        raise QgV7Refused(exc.code, 403) from None


def _authority(conn, *, assessment_id, confirmation_id, revision, objective_id):
    """The persisted authority for one permanent objective, or a refusal.

    Two forms are accepted, in the order the authorization contract accepts
    them. A decision is preferred because it needs no separate measurement
    specification: the owner approved the research objective, and the basis is
    recorded as ``PROPOSED_NOT_CONFIRMED`` so no reader mistakes it for an
    approved measurement.
    """
    # The registry uses O01..O06; the admission table stores the legacy O1..O6.
    # Strip the zero padding rather than the first character, or O03 looks up
    # '03' and never matches.
    legacy = ('O' + str(int(objective_id[1:]))) if objective_id.startswith('O') and objective_id[1:].isdigit() else objective_id
    row = conn.execute(text("""
        SELECT a.admission_id, a.proposal_id, a.objective_id,
               a.confirmation_id, a.confirmation_revision,
               d.decision_id, d.decision, d.source_fingerprint,
               d.context_packet_hash
          FROM public.m2_bdj_objective_admissions a
          LEFT JOIN LATERAL (
                SELECT decision_id, decision, source_fingerprint,
                       context_packet_hash
                  FROM public.m2_bdj_objective_decisions
                 WHERE proposal_id = a.proposal_id
                 ORDER BY decided_at DESC LIMIT 1) d ON TRUE
         WHERE a.assessment_id = :a
           AND a.objective_id = :o
         ORDER BY a.created_at DESC
         LIMIT 1
    """), {'a': str(assessment_id), 'o': legacy}).mappings().one_or_none()
    if row is None:
        raise QgV7Refused(f'QG_V7_OBJECTIVE_NOT_AUTHORIZED_{objective_id}', 409)
    if (str(row['confirmation_id']) != str(confirmation_id)
            or int(row['confirmation_revision']) != int(revision)):
        raise QgV7Refused(f'QG_V7_OBJECTIVE_AUTHORITY_STALE_{objective_id}', 409)
    if not row['decision_id'] or str(row['decision']) != 'APPROVED':
        raise QgV7Refused(f'QG_V7_OBJECTIVE_NOT_APPROVED_{objective_id}', 409)
    return {'admission_id': str(row['admission_id']),
            'decision_id': str(row['decision_id']),
            'objective_kind': qg_authorization.KIND_MANDATORY,
            'measurement_basis': qg_authorization.BASIS_PROPOSED,
            # The authorization must bind the fingerprint and context hash the
            # *approval* was recorded against, which is what the decision row
            # carries. The BCB packet hash stays the run's source identity; the
            # two are different records and must not be conflated.
            'source_fingerprint': str(row['source_fingerprint']),
            'context_packet_hash': str(row['context_packet_hash'])}


def generate(engine, *, actor_id, assessment_id, confirmation_id, context_id,
             objective_ids, quantity, model=None, generate_fn=None) -> dict:
    """Run one governed V7 attempt. Returns the persisted envelope.

    ``generate_fn`` exists so offline verification can supply a deterministic
    answer through the *same* gate sequence. The route never passes it; only
    tests and rehearsal tools do.
    """
    if not objective_ids:
        raise QgV7Refused('QG_V7_NO_OBJECTIVE_SELECTED', 422)
    if not isinstance(quantity, int) or isinstance(quantity, bool) or not 1 <= quantity <= 20:
        raise QgV7Refused('QG_V7_QUANTITY_OUT_OF_RANGE', 422)

    chosen_model = model or provider_module.MODEL
    if chosen_model not in ALLOWED_MODELS:
        raise QgV7Refused('QG_V7_MODEL_NOT_AUTHORIZED', 422,
                          {'model': chosen_model, 'allowed': list(ALLOWED_MODELS)})

    source, provenance = build_input(
        engine, actor_id=actor_id, assessment_id=assessment_id, bank='customer',
        candidate_pool_cap=max(20, quantity), requested_count=quantity,
        objective_ids=list(objective_ids))
    if str(provenance['confirmation_id']) != str(confirmation_id):
        raise QgV7Refused('QG_V7_CONFIRMATION_MISMATCH', 409)
    if str(provenance['context_id']) != str(context_id):
        raise QgV7Refused('QG_V7_CONTEXT_MISMATCH', 409)

    eligible = {o.objective_id: o for o in source.objectives if o.eligible()}
    missing = [o for o in objective_ids if o not in eligible]
    if missing:
        raise QgV7Refused('QG_V7_OBJECTIVE_NOT_ELIGIBLE', 409,
                          {'objectives': missing,
                           'eligible': sorted(eligible)})

    prompt = PROMPTS[PROMPT_KEY]
    with engine.connect() as conn:
        _bind(conn, actor_id)
        authorities = {
            oid: _authority(conn, assessment_id=assessment_id,
                            confirmation_id=confirmation_id,
                            revision=provenance['revision'], objective_id=oid)
            for oid in dict.fromkeys(objective_ids)
        }
        authority = authorities[objective_ids[0]]
        # The existing authorization and attempt schemas bind exactly one
        # objective decision. Do not spend that authority on other objectives.
        if len(authorities) != 1:
            raise QgV7Refused('QG_V7_MULTI_OBJECTIVE_AUTHORIZATION_REQUIRED', 409,
                              {'objectives': list(authorities)})

    authorization = qg_authorization.issue(
        engine, actor_id=actor_id, assessment_id=assessment_id,
        confirmation_id=confirmation_id, assessment_revision=provenance['revision'],
        source_fingerprint=authority['source_fingerprint'],
        context_id=context_id, context_packet_hash=authority['context_packet_hash'],
        objective_id=objective_ids[0],
        # Decision-bound, not admission-bound. The admission form requires an
        # approved measurement specification, and none exists for this objective;
        # the owner's own approval of the proposal is the authority the contract
        # accepts in its place. The basis is recorded as PROPOSED_NOT_CONFIRMED,
        # so the row never claims an approved measurement it does not have.
        objective_admission_id=None,
        objective_decision_id=authority['decision_id'],
        objective_kind=authority['objective_kind'],
        measurement_basis=authority['measurement_basis'],
        measurement_id=None, measurement_version=None,
        prompt_version=prompt.version, prompt_sha256=prompt.fingerprint,
        ttl=timedelta(hours=1))

    reservation = qg_attempt.reserve(
        engine, actor_id=actor_id,
        authorization_id=authorization['authorization_id'],
        assessment_id=assessment_id, confirmation_id=confirmation_id,
        assessment_revision=provenance['revision'],
        objective_decision_id=authority['decision_id'])

    messages = prompt.messages(source.model_dump(mode='json', by_alias=True),
                               Output.model_json_schema())
    execution = {'execution_mode': 'LIVE', 'model_provider': 'tokenharbor',
                 'model_requested': chosen_model, 'model_returned': None}
    receipt = {'authority': {'admission_id': authority['admission_id'],
                            'objective_decision_id': authority['decision_id'],
                            'measurement_basis': authority['measurement_basis']},
               'context_id': context_id,
               'context_packet_hash': provenance['bcb_fingerprint'],
               'prompt_version': prompt.version,
               'prompt_sha256': prompt.fingerprint,
               'input_adapter': 'QG-V7-INPUT/1',
               'requested_count': quantity,
               'selected_objective_ids': list(objective_ids),
               'model_requested': chosen_model,
               'service_version': SERVICE_VERSION,
               'authorization_id': str(authorization['authorization_id'])}

    if generate_fn is not None:
        raw = generate_fn(messages, Output)
        execution['execution_mode'] = 'DETERMINISTIC'
        execution['model_provider'] = 'deterministic-fixture'
        execution['model_requested'] = 'deterministic-fixture'
    else:
        if not core_config.tokenharbor_available():
            raise QgV7Refused('PROVIDER_NOT_CONFIGURED', 503)
        adapter = provider_module.TokenHarbor(
            core_config.settings.tokenharbor_api_key, enabled=True,
            structured_mode=core_config.settings.tokenharbor_structured_mode,
            timeout=core_config.provider_timeout_seconds(),
            identity_exception=core_config.settings.tokenharbor_model_identity_exception,
            model=chosen_model, max_tokens=core_config.provider_max_tokens())
        raw = adapter.complete(messages, Output)
        execution.update(adapter.last_execution or {})
        execution['execution_mode'] = 'LIVE'
        execution['model_provider'] = 'tokenharbor'
        execution['model_requested'] = chosen_model
        execution['model_returned'] = (adapter.last_execution or {}).get('model_returned')

    output = raw if isinstance(raw, Output) else Output.model_validate(
        raw.model_dump(mode='json') if hasattr(raw, 'model_dump') else raw)
    validate_output(source, output)
    validated = CandidateService().evaluate(
        source=source, expected_binding=source.binding,
        raw_output=output.model_dump(mode='json'))
    receipt['validation'] = validated['output_fingerprint']
    receipt['tokens'] = (execution.get('usage') or {})
    receipt['finish_reason'] = execution.get('finish_reason')

    written = qg_v7_store.persist(
        engine, actor_id=actor_id, source=source, output=output, receipt=receipt,
        authorization_id=authorization['authorization_id'], execution=execution)

    return {
        'contract_version': 'qg-v7-draft-02',
        'service_version': SERVICE_VERSION,
        'run_id': written['run_id'],
        'assessment_id': assessment_id,
        'confirmation_id': confirmation_id,
        'context_id': context_id,
        'revision': provenance['revision'],
        'objective_ids': list(objective_ids),
        'requested_count': quantity,
        'generated_count': len(output.generated_questions),
        'persisted_question_ids': written['questions_created'],
        'already_existed': written['questions_already_existed'],
        'shortfall': max(0, quantity - len(output.generated_questions)),
        'unresolved_requirements': [u.model_dump() for u in output.unresolved_requirements],
        'objective_coverage': [c.model_dump() for c in output.objective_coverage],
        'execution': {k: execution.get(k) for k in
                      ('execution_mode', 'model_provider', 'model_requested',
                       'model_returned', 'http_status', 'finish_reason', 'usage')},
        'authorization': {'authorization_id': str(authorization['authorization_id']),
                          'consumed': bool(reservation.get('reserved'))},
        'input_sha256': written['input_sha256'],
        'output_sha256': written['output_sha256'],
        'questions': [q.model_dump(mode='json') for q in output.generated_questions],
        'fielding_authorized': False,
        'scientific_acceptance': False,
    }


__all__ = ['ALLOWED_MODELS', 'QgV7Refused', 'SERVICE_VERSION', 'generate']
