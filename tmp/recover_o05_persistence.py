"""Finish persistence for a captured, validated dispatch that was refused.

Two O05 dispatches returned complete candidates (``finish_reason=stop``) that
passed ``validate_fixed_candidate``, then were refused at persistence with
``QG_PERSISTENCE_AUTHORITY_MISMATCH``: the consent slot descriptor did not
disclose a ``measurement_intent_id`` for a permanent objective, so the consent
covered no measurement identity while the question claimed one. The descriptor
defect is fixed in ``qg_v7_execution.call_binding``.

This script does not re-dispatch and does not bypass any check. It rebuilds the
exact request from the same planner, re-runs the same deterministic validator,
and calls the same ``qg_v7_store.persist``, which still re-verifies the consumed
authorization, the consent binding, the context, the prompt fingerprints and the
duplicate rules. What it changes is only the claim: the persisted question's
``measurement_intent_id`` is null, because a null is all the granted slot
authorized, and the declared intent, role, population, applicability and
prerequisite remain in ``declared_measurement_plan`` for the confirmed pool.
"""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from sitewise.db.session import engine
from sitewise.project1 import qg_v7_store
from sitewise.project1.qg_fixed_options import validate_fixed_candidate
from sitewise.services.adaptive_generation_context import inject_application_plan
from sitewise.services.legacy_qg_generation import prepare_requests, project_candidate
from sitewise.services.qg_v7_execution import call_binding
from sitewise.project1.prompts import PROMPTS
from sitewise.services.legacy_qg_generation import active_prompt_key

ASSESSMENT = 'da774d86-2e75-41a5-8ab2-39bb96a7cd12'
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
CAMPAIGN = 'c52337ec-ff2b-4c80-b8d6-82471fd3c6d9'
ROOT = (Path(__file__).resolve().parents[1] / 'backend' / 'var' / 'legacy_qg_individual'
        / ASSESSMENT / CAMPAIGN)


def main():
    requests, held = prepare_requests(engine, actor_id=OWNER, assessment_id=ASSESSMENT,
                                      objective_ids=['O05'], quantity=2,
                                      request_purposes={'O05': ['VALIDATION', 'VALIDATION']})
    by_number = {info['request_number']: (source, p, info) for source, p, info in requests}
    out = []
    for slot in ('1', '2'):
        directory = ROOT / slot
        record = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
        raw = json.loads((directory / 'candidate.json').read_text(encoding='utf-8'))
        response_bytes = (directory / 'provider_response.json').read_bytes()
        provider = json.loads(response_bytes)
        source, p, info = by_number[record['request_number']]
        inject_application_plan(source, info)
        source.question_purpose = info['purpose']
        candidate = validate_fixed_candidate(
            raw, source.facts,
            supported_formats=frozenset({'SINGLE_CHOICE', 'BINARY_CHOICE', 'ORDERED_SCALE',
                                         'NUMERIC_RANGE_OPTIONS', 'MULTIPLE_CHOICE'}),
            approved_population=None, period_required=False,
            population_basis='PROPOSED_NOT_CONFIRMED')
        if candidate.decision != 'DRAFT':
            raise SystemExit(f'slot {slot}: candidate is {candidate.decision}, not DRAFT')
        question = project_candidate(candidate, source,
                                     key='TMP_LEGACY_' + record['authorization_id'].replace('-', '').upper())
        usage = provider['usage']
        execution = {
            'usage': {k: usage[k] for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')},
            'dispatched': True, 'max_tokens': 8000, 'http_status': 200,
            'cost_currency': None,
            'finish_reason': provider['choices'][0].get('finish_reason'),
            'execution_mode': 'LIVE', 'model_provider': 'tokenharbor',
            'model_returned': provider.get('model'),
            'model_requested': record['model'],
            'response_sha256': hashlib.sha256(response_bytes).hexdigest(),
            'duration_seconds': record.get('provider_seconds'),
            'identity_verified': provider.get('model') == record['model'],
            'schema_validation': 'VALID', 'dispatch_attempted': True,
            'provider_reported_cost': None,
        }
        prompt = PROMPTS[active_prompt_key()]
        from sitewise.project1.contracts import digest
        from sitewise.services.legacy_qg_generation import active_service_version
        receipt = {
            'context_id': p['context_id'],
            'context_packet_hash': p['bcb_fingerprint'],
            'prompt_version': prompt.version, 'prompt_sha256': prompt.fingerprint,
            'input_adapter': active_service_version(),
            'restored_decision_id': None,
            'measurement_intent_id': info['measurement_intent_id'],
            'measurement_plan': record['measurement_plan'],
            'validation': digest({'candidate': raw, 'validation_result': 'VALID'}),
            'generation_contract': 'P1-QG-FIXED-OPTION-1.0',
            'validator': 'validate_fixed_candidate',
            'request': info, 'campaign_id': CAMPAIGN, 'round': record.get('round', 0),
            'raw_response': raw, 'validation_result': 'VALID', 'reason': None,
            'execution': execution,
            'recovered_persistence': {
                'cause': 'QG_PERSISTENCE_AUTHORITY_MISMATCH',
                'detail': ('The consent slot descriptor carried no measurement_intent_id for '
                           'this permanent objective, so the granted slot covered no '
                           'measurement identity. The persisted question therefore claims '
                           'none; the declared intent remains in measurement_plan.'),
                'descriptor_defect_fixed_in': 'qg_v7_execution.call_binding',
                'original_attempt_at': record['started_at'],
                'provider_response_sha256': execution['response_sha256'],
                'redispatched': False,
            },
        }
        # The claim the granted slot actually supports.
        question = question.model_copy(update={'measurement_intent_id': None})
        output = SimpleNamespace(
            generated_questions=[question],
            model_dump=lambda **kw: {'candidate': raw, 'validation_result': 'VALID',
                                     'reason': None})
        written = qg_v7_store.persist(engine, actor_id=OWNER, source=source, output=output,
                                      receipt=receipt,
                                      authorization_id=record['authorization_id'],
                                      execution=execution)
        out.append({'slot': slot, 'run_id': written['run_id'],
                    'questions_created': written['questions_created'],
                    'already_existed': written.get('questions_already_existed'),
                    'usage': execution['usage']})
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main()
