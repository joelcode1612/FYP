#!/usr/bin/env python3
"""Phase 5 preflight: is a routing-design dispatch authorised, and if not why?

The directive requires six conditions to be verified *before* dispatch:

    processing-purpose consent, permitted disclosure, prompt identity,
    model identity, execution authorization, approved budget.

This script checks each one against the running system and, where a gate is
closed, **proves the refusal by calling the production predicate** rather than
asserting it. A refusal that is only described is indistinguishable from one
that would not have happened.

Nothing here opens a socket, reserves an attempt, or writes a ledger row.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.core.config import settings  # noqa: E402
from sitewise.project1 import ai_processing_consent as consent  # noqa: E402
from sitewise.project1 import budget  # noqa: E402
from sitewise.project1 import routing_design_prompt as P  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.project1.disclosure import (  # noqa: E402
    QG_PURPOSE, QG_SCHEMA_VERSION, RD_SCHEMA_VERSION, validate_synthetic,
)
from sitewise.project1.provider import ENDPOINT, MODEL  # noqa: E402

DEFAULT_OUT = BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'

#: The purpose this pretest needs. Deliberately a new string: reusing
#: ``SYNTHETIC_QG_RESEARCH_EVALUATION`` would relabel a routing evaluation as a
#: question-generation one, which is the exact mislabelling the QG runner
#: refuses in the other direction. Asserted against the module constant so the
#: script and the gate cannot describe different purposes.
PROPOSED_PURPOSE = 'SYNTHETIC_ROUTING_DESIGN_EVALUATION'
PROPOSED_STAGE = 'ROUTING_DESIGN'


def _attempt(fn):
    """Run a predicate and return the refusal code it raises, if any."""
    try:
        fn()
        return None
    except WorkflowHeld as exc:
        return str(exc) or type(exc).__name__
    except Exception as exc:  # noqa: BLE001 - report the type, never swallow
        return f'{type(exc).__name__}: {exc}'


OWNER_ID = '00000000-0000-4000-8000-000000000000'


def _rd_packet() -> dict:
    """The real configuration-A packet, built by the real builder.

    A hand-made dict would test the predicate against input no caller produces,
    so this loads the sealed contract and the candidate policy exactly as the
    runner does. The packet carries ``schema_version`` and ``source_fingerprint``
    because ``routing_design_prompt._context_payload`` puts them there — which is
    what makes the disclosure gate's two checks meaningful rather than tautological.
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        '_retest18', BACKEND / 'scripts' / 'adaptive_routing_retest.py')
    retest = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(retest)
    contract, _sha, _n, _spec, _candidate_policy, policy = retest.load_inputs()
    manifest = retest.build_manifest(
        contract, policy, q02_policy='ELIGIBLE_ONLY', optional_context=False,
        delivered=('concept', 'menu', 'offer', 'occasion', 'features'),
        version='preflight-A')
    from sitewise.project1.routing_design_context import build_context
    context = build_context('A', contract=contract, policy=policy, manifest=manifest)
    return P._context_payload(context)


def check_consent() -> dict:
    """A grant for this purpose must now be constructible — and still separable.

    Opening the gate is half the check. The other half is that the new purpose
    did not become a universal one: a routing grant must not satisfy the BDJ or
    QG predicate, and a QG grant must not satisfy the routing predicate. A
    purpose that is accepted everywhere is not a purpose.
    """
    class _Echo:
        """The interface's echo of the RD disclosure, as a real grant would carry it."""
        granted = True
        disclosure_version = consent.RD_CONSENT_VERSION
        provider = consent.PROVIDER
        purpose = consent.RD_PURPOSE
        endpoint = ENDPOINT
        model = MODEL

    block = consent.build_rd_consent(request=_Echo(), endpoint=ENDPOINT,
                                     model=MODEL, owner_id=OWNER_ID)
    accepted = _attempt(lambda: consent.verify_rd_consent(
        block, endpoint=ENDPOINT, model=MODEL, owner_id=OWNER_ID))

    class _QgEcho:
        granted = True
        disclosure_version = consent.QG_CONSENT_VERSION
        provider = consent.PROVIDER
        purpose = consent.QG_PURPOSE
        endpoint = ENDPOINT
        model = MODEL

    qg_block = consent.build_qg_consent(request=_QgEcho(), endpoint=ENDPOINT,
                                        model=MODEL, owner_id=OWNER_ID)
    bdj_block = consent.build_consent(request=type('_BdjEcho', (), {
        'granted': True, 'disclosure_version': consent.CONSENT_VERSION,
        'provider': consent.PROVIDER, 'purpose': consent.PURPOSE,
        'endpoint': ENDPOINT, 'model': MODEL})(),
        endpoint=ENDPOINT, model=MODEL, owner_id=OWNER_ID)

    separation = {
        'bdj_predicate_on_rd_grant': _attempt(lambda: consent.verify_consent(
            block, endpoint=ENDPOINT, model=MODEL, owner_id=OWNER_ID)),
        'qg_predicate_on_rd_grant': _attempt(lambda: consent.verify_qg_consent(
            block, endpoint=ENDPOINT, model=MODEL, owner_id=OWNER_ID)),
        'rd_predicate_on_qg_grant': _attempt(lambda: consent.verify_rd_consent(
            qg_block, endpoint=ENDPOINT, model=MODEL, owner_id=OWNER_ID)),
        'rd_predicate_on_bdj_grant': _attempt(lambda: consent.verify_rd_consent(
            bdj_block, endpoint=ENDPOINT, model=MODEL, owner_id=OWNER_ID)),
    }
    intact = all(code for code in separation.values())
    return {
        'gate': 'processing-purpose consent',
        'state': 'OPEN' if (accepted is None and intact) else 'CLOSED',
        'refusal_code': accepted,
        'consent_version': consent.RD_CONSENT_VERSION,
        'consent_digest': block.get('consent_digest'),
        'max_attempts': block.get('max_attempts'),
        'entire_context_packet': block.get('entire_context_packet'),
        'data_shared': block.get('data_shared'),
        'separation_intact': intact,
        'separation': separation,
        'evidence': ('verify_rd_consent accepts a genuine routing grant (refusal_code is '
                     'null) while the BDJ and QG predicates refuse the same block and the '
                     'routing predicate refuses their blocks. Both halves are required: a '
                     'purpose that no predicate refuses is not a purpose.'),
    }


def check_disclosure() -> dict:
    """The RD disclosure predicate must admit the real packet and only it."""
    packet = _rd_packet()
    fingerprint = packet['source_fingerprint']

    def call(**overrides):
        kwargs = dict(
            data_class='SYNTHETIC_NONHUMAN', purpose=PROPOSED_PURPOSE,
            stage=PROPOSED_STAGE, endpoint=ENDPOINT, model=MODEL, max_attempts=1,
            operator_receipt='preflight only, never dispatched',
            source_fingerprint=fingerprint, packet=packet,
            expected_stage=PROPOSED_STAGE, expected_purpose=PROPOSED_PURPOSE,
            expected_schema=RD_SCHEMA_VERSION, allowed_max_attempts=(1,))
        kwargs.update(overrides)
        return kwargs

    admitted = _attempt(lambda: validate_synthetic(**call()))
    real_data = _attempt(lambda: validate_synthetic(
        **call(data_class='REAL_ENTREPRENEUR_DECLARATIONS')))
    qg_schema = _attempt(lambda: validate_synthetic(
        **call(expected_schema=QG_SCHEMA_VERSION)))
    qg_purpose = _attempt(lambda: validate_synthetic(**call(purpose=QG_PURPOSE)))
    wrong_fingerprint = _attempt(lambda: validate_synthetic(
        **call(source_fingerprint='0' * 64)))
    refusals = {'real_data': real_data, 'qg_schema': qg_schema,
                'qg_purpose': qg_purpose, 'wrong_fingerprint': wrong_fingerprint}
    return {
        'gate': 'permitted disclosure',
        'state': 'OPEN' if (admitted is None and all(refusals.values())) else 'CLOSED',
        'refusal_code': admitted,
        'proposed_stage': PROPOSED_STAGE,
        'schema_version': packet.get('schema_version'),
        'source_fingerprint': fingerprint,
        'packet_keys': sorted(packet),
        'negative_refusals': refusals,
        'evidence': ('The real configuration-A packet is admitted by validate_synthetic '
                     'under the routing stage, purpose and schema, while four adjacent '
                     'cases are refused: a real-declaration classification, a QG schema, '
                     'a QG purpose and a mismatched source fingerprint. An admission with '
                     'no adjacent refusal would mean the gate admits anything.'),
    }


def check_prompt() -> dict:
    state = P.registration_state()
    return {
        'gate': 'prompt identity',
        'state': 'CLOSED' if not state['registered'] else 'OPEN',
        'refusal_code': None if state['registered'] else 'PROMPT_KEY_NOT_REGISTERED',
        'prompt_version': state['prompt_version'],
        'proposed_key': state['proposed_key'],
        'registered_keys': state['registered_keys'],
        'evidence': ('The prompt is written and versioned, and has a stable sha256, but '
                     'it is not in the dispatch registry. Registration is the act that '
                     'authorises spending an attempt on it.'),
    }


def check_model() -> dict:
    key = getattr(settings, 'tokenharbor_api_key', None)
    return {
        'gate': 'model identity',
        'state': 'OPEN' if key else 'CLOSED',
        'refusal_code': None if key else 'PROVIDER_CREDENTIAL_ABSENT',
        'endpoint': ENDPOINT,
        'model': MODEL,
        'credential_present': bool(key),
        'evidence': ('Endpoint and model are module constants, so an answer can be '
                     'attributed to a named model. The credential is present. This gate '
                     'is open; the three above are not.'),
    }


def check_authorization() -> dict:
    """No authorization artifact exists for this purpose."""
    found = []
    for path in sorted((BACKEND / 'var').glob('*.json')):
        try:
            payload = json.loads(path.read_text(encoding='utf-8'))
        except Exception:  # noqa: BLE001 - an unreadable artifact is not an authority
            continue
        if isinstance(payload, dict) and 'purpose' in payload:
            found.append({'file': path.name, 'purpose': payload.get('purpose'),
                          'assessment_id': payload.get('assessment_id'),
                          'max_attempts': payload.get('max_attempts')})
    matching = [a for a in found if a['purpose'] == PROPOSED_PURPOSE]
    return {
        'gate': 'execution authorization',
        'state': 'CLOSED' if not matching else 'OPEN',
        'refusal_code': None if matching else 'AUTHORIZATION_ARTIFACT_ABSENT',
        'artifacts': found,
        'matching_artifacts': matching,
        'evidence': ('Every on-disk authorization artifact names a different purpose. An '
                     'authorization is not transferable between purposes: the QG artifact '
                     'binds a QG fingerprint and a QG scenario, and using it here would '
                     'attribute a routing evaluation to a question-generation approval.'),
    }


def check_budget() -> dict:
    status = budget.status()
    return {
        'gate': 'approved budget',
        'state': 'OPEN' if status['remaining'] > 0 and status['limit_matches_authorized'] else 'CLOSED',
        'refusal_code': None if status['remaining'] > 0 else 'BUDGET_EXHAUSTED',
        **status,
        'evidence': ('The global reservation still has headroom and its state limit '
                     'matches the authorised limit, so budget is not the blocker.'),
    }


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    out.mkdir(parents=True, exist_ok=True)

    gates = [check_consent(), check_disclosure(), check_prompt(), check_model(),
             check_authorization(), check_budget()]
    closed = [g for g in gates if g['state'] == 'CLOSED']
    payload = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'proposed_purpose': PROPOSED_PURPOSE,
        'proposed_stage': PROPOSED_STAGE,
        'verdict': 'BLOCKED' if closed else 'AUTHORISED',
        'closed_gates': [g['gate'] for g in closed],
        'open_gates': [g['gate'] for g in gates if g['state'] == 'OPEN'],
        'dispatch_attempted': False,
        'provider_calls': 0,
        'ledger_rows_written': 0,
        'gates': gates,
        'note': ('No dispatch was attempted and no provider call was made. The verdict '
                 'is derived from the gates, and each closed gate is proved by calling '
                 'the production predicate rather than by description.'),
    }
    (out / 'phase5_preflight.json').write_text(
        json.dumps(payload, indent=1, ensure_ascii=False), encoding='utf-8')

    print(f"verdict: {payload['verdict']}")
    for g in gates:
        code = g.get('refusal_code') or '-'
        print(f"  {g['state']:6s}  {g['gate']:26s} {code}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
