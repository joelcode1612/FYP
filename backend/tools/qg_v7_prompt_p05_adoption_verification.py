"""Production-adoption verification for comparative candidate C.

This script is read-only with respect to the assessment database. It replays a
captured, genuinely generated C response through the real production input
builder, validator and generator control flow. Provider persistence, consent
issuance and question storage are replaced by local fakes, so no assessment row
is written and no additional cloud call is made.

Output:
  reports/qg_v7_prompt_reliability_20261207/production_adoption_test.json
  reports/qg_v7_prompt_reliability_20261207/PRODUCTION_ADOPTION_TEST.md
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'backend' / 'tools'))

from sqlalchemy import create_engine  # noqa: E402

import qg_v7_prompt_reliability_experiment as base  # noqa: E402
from sitewise.project1 import qg_v7_store  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.qg_fixed_options import (  # noqa: E402
    equivalent_question_measurement, validate_fixed_candidate,
)
from sitewise.project1.qg_v7_prompt_p05_candidate import (  # noqa: E402
    CANDIDATE_C_KEY, CANDIDATE_C_PROMPT,
)
from sitewise.project1.research_artifacts import validate_manifest  # noqa: E402
from sitewise.services import legacy_qg_generation as legacy  # noqa: E402
from sitewise.services import qg_v7_execution  # noqa: E402
from sitewise.services import qg_v7_generation  # noqa: E402
from sitewise.services.qg_recovery import classify  # noqa: E402

REPORT = base.OUT
EVIDENCE = REPORT / 'comparison_abc' / 'comparison.json'


def _check(name: str, ok: bool, evidence) -> dict:
    return {'name': name, 'status': 'PASS' if ok else 'FAIL', 'evidence': evidence}


def _source_for(payload: dict, facts, objective_id: str, purpose: str):
    return SimpleNamespace(
        policy=SimpleNamespace(selected_objective_ids=[objective_id]),
        facts=facts,
        payload=payload,
        objectives=[],
        question_purpose=purpose,
    )


def main() -> None:
    data = json.loads(EVIDENCE.read_text(encoding='utf-8'))
    records = data['cases']
    valid_c = [r for r in records if r['version'] == 'C_p05_quality'
               and (r.get('validation') or {}).get('status') == 'VALID']
    checks = []

    manifest = validate_manifest()
    entry = manifest['artifacts'][CANDIDATE_C_KEY]
    checks.append(_check(
        'registry-and-manifest',
        PROMPTS[CANDIDATE_C_KEY].fingerprint == entry['sha256'] and
        entry['purpose'] == 'active-integrity',
        {'version': CANDIDATE_C_PROMPT.version,
         'sha256': CANDIDATE_C_PROMPT.fingerprint,
         'purpose': entry['purpose']}))

    checks.append(_check(
        'candidate-is-active-and-consistent',
        legacy.PROMPT_KEY == CANDIDATE_C_KEY and
        qg_v7_execution.PROMPT_KEY == CANDIDATE_C_KEY,
        {'legacy_prompt_key': legacy.PROMPT_KEY,
         'execution_prompt_key': qg_v7_execution.PROMPT_KEY}))

    original_execution_key = qg_v7_execution.PROMPT_KEY
    try:
        qg_v7_execution.PROMPT_KEY = CANDIDATE_C_KEY
        source = SimpleNamespace(
            binding=SimpleNamespace(
                assessment_id='a', confirmation_id='c', revision=1,
                bcb_fingerprint='h'),
            policy=SimpleNamespace(selected_objective_ids=['O01']))
        binding = qg_v7_execution.call_binding(
            source, {'context_id': 'ctx'},
            {'registry_authority_id': 'reg'}, 'deepseek-v4.1-flash-1017',
            objective_id='O01', round_index=1, purpose='VALIDATION', ordinal=0)
        checks.append(_check(
            'consent-binding-under-candidate',
            binding['prompt_version'] == CANDIDATE_C_PROMPT.version and
            binding['prompt_sha256'] == CANDIDATE_C_PROMPT.fingerprint,
            {'prompt_version': binding['prompt_version'],
             'prompt_sha256': binding['prompt_sha256']}))
    finally:
        qg_v7_execution.PROMPT_KEY = original_execution_key

    engine = create_engine(base._database_url(), future=True)
    base_cases = {case['name']: case for case in base.CASES}
    projections = {}
    message_hashes = []
    for record in valid_c:
        case = base_cases[record['case']]
        actor_id = base._owner(engine, case['assessment'])
        payload = base._load_case(case)
        input_data = payload['input']
        messages = CANDIDATE_C_PROMPT.messages(
            input_data, base.CompactFixedOptionCandidate.model_json_schema())
        hashes = {
            'user': base._sha(messages[-1]['content']),
            'system': base._sha(messages[0]['content']),
        }
        same_as_evidence = (
            hashes['user'] == record['user_message_sha256'] and
            hashes['system'] == record['system_message_sha256'])
        message_hashes.append({'case': record['case'],
                               'same_as_cloud_evidence': same_as_evidence})
        checks.append(_check(
            f'production-input-and-prompt-binding:{record["case"]}',
            same_as_evidence, hashes))

        facts = base._facts(engine, actor_id, case)
        validation = base._validate(record['raw'], facts)
        checks.append(_check(
            f'production-validator:{record["case"]}',
            validation['status'] == 'VALID',
            validation))

        candidate = validate_fixed_candidate(
            record['raw'], facts,
            supported_formats=frozenset({
                'SINGLE_CHOICE', 'BINARY_CHOICE', 'ORDERED_SCALE',
                'NUMERIC_RANGE_OPTIONS', 'MULTIPLE_CHOICE'}),
            approved_population=None, period_required=False,
            population_basis='PROPOSED_NOT_CONFIRMED')
        source = _source_for(input_data, facts, case['objective'],
                             case['purpose'])
        projected = legacy.project_candidate(
            candidate, source, key='TMP_ADOPTION_VERIFY')
        body = projected.model_dump(mode='json')
        projections[record['case']] = body
        required = {
            'stem': body.get('stem'),
            'options': body.get('options'),
            'response_format': body.get('response_format'),
            'measurement_rules': body.get('measurement_rules'),
            'question_purpose': body.get('question_purpose'),
            'source_refs': body.get('source_refs'),
        }
        checks.append(_check(
            f'question-pool-and-expected-response-fields:{record["case"]}',
            bool(required['stem'] and required['options'] and
                 required['response_format'] and required['measurement_rules'] and
                 required['question_purpose']),
            {'option_count': len(required['options'] or []),
             'denominator_codes': (required['measurement_rules'] or {}).get(
                 'denominator_codes'),
             'non_substantive_codes': (required['measurement_rules'] or {}).get(
                 'non_substantive_codes')}))

    first = next(iter(projections.values()))
    duplicate = equivalent_question_measurement(first, first)
    other = next((body for key, body in projections.items()
                  if body is not first), None)
    distinct = None if other is None else equivalent_question_measurement(first, other)
    checks.append(_check(
        'duplicate-prevention',
        duplicate is True and distinct is False,
        {'same_question_duplicate': duplicate,
         'different_question_duplicate': distinct}))

    checks.append(_check(
        'recovery-classification-preserved',
        classify('VALIDATION_REJECTED', 'QG_CITED_FACT_NOT_CONFIRMED')['disposition']
        == 'RECOVERABLE' and
        classify('PROVIDER_EXECUTION_FAILED',
                 'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN')['disposition']
        == 'RECONCILE_FIRST',
        {
            'validation_rejected': classify(
                'VALIDATION_REJECTED', 'QG_CITED_FACT_NOT_CONFIRMED')['disposition'],
            'unknown_outcome': classify(
                'PROVIDER_EXECUTION_FAILED',
                'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN')['disposition'],
        }))

    # Full production generator control flow with local fakes. Only one genuine
    # C raw response is replayed; no provider call or assessment write is made.
    raw_case = valid_c[0]
    case = base_cases[raw_case['case']]
    actor_id = base._owner(engine, case['assessment'])
    originals = {
        'prompt_key': legacy.PROMPT_KEY,
        'token_available': legacy.config.tokenharbor_available,
        'token_harbor': legacy.provider.TokenHarbor,
        'issue': qg_v7_execution.issue,
        'reserve': legacy.qg_attempt.reserve,
        'bind': qg_v7_generation._bind,
        'authority': qg_v7_generation._authority,
        'persist': legacy.qg_v7_store.persist,
        'read': legacy.qg_v7_store.read,
    }
    from sitewise.services import qg_generation_status
    originals['status'] = qg_generation_status.read
    store = {}
    persist_capture = {}

    class FakeProvider:
        def __init__(self, *args, **kwargs):
            self.last_execution = {'http_status': 200,
                                   'usage': {'completion_tokens': 100},
                                   'schema_validation': 'VALID'}
            self.evidence_path = None

        def prepare_payload(self, messages, output_type):
            return {'messages': len(messages)}

        def complete(self, messages, output_type):
            return raw_case['raw']

    def fake_read(*args, **kwargs):
        return {'questions': list(store.values()), 'runs': []}

    def fake_persist(eng, *, actor_id, source, output, receipt, authorization_id, execution):
        question = output.generated_questions[0]
        row = question.model_dump(mode='json')
        row_id = qg_v7_store.question_id_for(source, question)
        store[row_id] = row
        persist_capture['receipt'] = receipt
        persist_capture['row_id'] = row_id
        persist_capture['authorization_id'] = authorization_id
        return {'run_id': str(uuid4()), 'questions_created': [row_id],
                'questions_already_existed': []}

    try:
        legacy.PROMPT_KEY = CANDIDATE_C_KEY
        legacy.config.tokenharbor_available = lambda: True
        legacy.provider.TokenHarbor = FakeProvider
        qg_v7_execution.issue = lambda *a, **k: {
            'authorization_id': str(uuid4()),
            'v7_consent_id': str(uuid4()),
            'restored_decision_id': None}
        legacy.qg_attempt.reserve = lambda *a, **k: None
        qg_generation_status.read = lambda *a, **k: {'unresolved': False}
        qg_v7_generation._bind = lambda *a, **k: None
        qg_v7_generation._authority = lambda *a, **k: {
            'registry_authority_id': 'reg', 'decision_id': None}
        legacy.qg_v7_store.persist = fake_persist
        legacy.qg_v7_store.read = fake_read
        probe, provenance = legacy.build_input(
            engine, actor_id=actor_id,
            assessment_id=case['assessment'], objective_ids=[case['objective']])
        with tempfile.TemporaryDirectory() as tmp:
            summary = legacy.generate(
                engine, actor_id=actor_id, assessment_id=case['assessment'],
                confirmation_id=provenance['confirmation_id'],
                context_id=provenance['context_id'],
                objective_ids=[case['objective']], quantity=1,
                request_purposes={case['objective']: [case['purpose']]},
                recovery_rounds=0, artifacts_root=tmp)
        checks.append(_check(
            'full-generator-replay-with-candidate-prompt',
            summary['yield']['persisted'] == 1 and
            summary['results'][0]['validation_result'] == 'VALID' and
            summary['results'][0]['prompt_version'] == CANDIDATE_C_PROMPT.version and
            summary['results'][0]['prompt_sha256'] == CANDIDATE_C_PROMPT.fingerprint,
            {
                'validation_result': summary['results'][0]['validation_result'],
                'prompt_version': summary['results'][0]['prompt_version'],
                'prompt_sha256': summary['results'][0]['prompt_sha256'],
                'persisted': summary['yield']['persisted'],
            }))
        checks.append(_check(
            'persistence-receipt-and-readback',
            persist_capture['receipt']['prompt_version'] ==
            CANDIDATE_C_PROMPT.version and
            persist_capture['receipt']['prompt_sha256'] ==
            CANDIDATE_C_PROMPT.fingerprint and
            persist_capture['row_id'] in store,
            {
                'receipt_prompt_version': persist_capture['receipt']['prompt_version'],
                'receipt_prompt_sha256': persist_capture['receipt']['prompt_sha256'],
                'readback_question_count': len(store),
            }))
    finally:
        legacy.PROMPT_KEY = originals['prompt_key']
        legacy.config.tokenharbor_available = originals['token_available']
        legacy.provider.TokenHarbor = originals['token_harbor']
        qg_v7_execution.issue = originals['issue']
        legacy.qg_attempt.reserve = originals['reserve']
        qg_generation_status.read = originals['status']
        qg_v7_generation._bind = originals['bind']
        qg_v7_generation._authority = originals['authority']
        legacy.qg_v7_store.persist = originals['persist']
        legacy.qg_v7_store.read = originals['read']

    # Adaptive Routing inputs are unchanged if the user message hash per case is
    # identical across A/B/C. Only the system-message hash may differ.
    input_parity = []
    by_case = {}
    for record in records:
        by_case.setdefault(record['case'], {})[record['version']] = record
    for name, versions in by_case.items():
        user_hashes = {v: r['user_message_sha256'] for v, r in versions.items()}
        system_hashes = {v: r['system_message_sha256'] for v, r in versions.items()}
        input_parity.append({
            'case': name,
            'same_user_message': len(set(user_hashes.values())) == 1,
            'different_system_messages': len(set(system_hashes.values())) == 3,
        })
    checks.append(_check(
        'adaptive-routing-input-parity',
        all(item['same_user_message'] and item['different_system_messages']
            for item in input_parity),
        input_parity))

    report = {
        'contract': 'QG-V7-P05-PRODUCTION-ADOPTION/1',
        'generated_at': __import__('datetime').datetime.now(
            __import__('datetime').timezone.utc).isoformat(),
        'candidate': {'key': CANDIDATE_C_KEY,
                      'version': CANDIDATE_C_PROMPT.version,
                      'sha256': CANDIDATE_C_PROMPT.fingerprint},
        'writes_to_assessment_database': False,
        'additional_cloud_calls': 0,
        'checks': checks,
        'overall': 'PASS' if all(c['status'] == 'PASS' for c in checks) else 'FAIL',
        'limitations': [
            'Consent issuance, provider dispatch and persistence were faked locally; '
            'the production database was not modified.',
            'The genuine C provider response was captured in the bounded cloud '
            'comparison and replayed; no new cloud call was made here.',
            'The isolated PostgreSQL test cluster was unavailable, so a live '
            'post-adoption campaign was not executed in this verification.',
        ],
    }
    (REPORT / 'production_adoption_test.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding='utf-8')

    lines = [
        '# QG V7 — production adoption verification for candidate C',
        '',
        f"Overall: **{report['overall']}**",
        '',
        'Read-only assessment database access; no additional provider call; no '
        'assessment row was written. Genuine C provider output from the bounded '
        'A/B/C comparison was replayed through the production input builder, '
        'validator and generator control flow.',
        '',
        '| Check | Status | Evidence |',
        '|---|---|---|',
    ]
    for check in checks:
        lines.append(f"| {check['name']} | {check['status']} | "
                     f"{json.dumps(check['evidence'], ensure_ascii=False)} |")
    lines += ['', '## Limitations', '']
    lines += [f'- {item}' for item in report['limitations']]
    (REPORT / 'PRODUCTION_ADOPTION_TEST.md').write_text(
        '\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'overall': report['overall'],
                      'failed': [c['name'] for c in checks
                                 if c['status'] == 'FAIL'],
                      'evidence': str(REPORT / 'PRODUCTION_ADOPTION_TEST.md')},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
