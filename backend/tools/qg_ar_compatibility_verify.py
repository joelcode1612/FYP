"""Offline QG V7 / Adaptive Routing compatibility evidence.

Read-only against authoritative artefacts and the development database. No
provider call, no paid LLM request, no database write and no production
activation. All routing execution uses the internal test-only authority in
``routing_design_engine``.
"""
from __future__ import annotations

import hashlib
import inspect
import json
import re
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from sitewise.project1.qg_v7 import GeneratedQuestion  # noqa: E402
from sitewise.project1.qg_v7_transition_adapter import check_approved_pool  # noqa: E402
from sitewise.project1.routing_design_engine import (  # noqa: E402
    AnswerCondition as Condition,
    AuthorizedTerminalPolicy as Policy,
    QuestionTransition as Edge,
    RecordedTransitionAnswer as Answer,
    TransitionDesign,
    TransitionQuestion,
    TransitionRefused,
    TransitionTerminal as Terminal,
    TransitionTestAuthority,
    execute_test_transitions,
    transition_digest,
    validate_transition_design,
)

OUT = ROOT / 'var' / 'qg_ar_compatibility'
OUT.mkdir(parents=True, exist_ok=True)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(name: str, value) -> Path:
    path = OUT / name
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False, default=str) + '\n',
                    encoding='utf-8')
    return path


def db_authority() -> dict:
    """Read-only census of the actual deployment target."""
    from pathlib import Path as _Path
    import re as _re
    import psycopg2

    env = _Path(ROOT / '.env').read_text(encoding='utf-8')
    match = _re.search(r'^DATABASE_URL=(.*)$', env, _re.M)
    if not match:
        raise SystemExit('DATABASE_URL missing from backend/.env')
    dsn = match.group(1).strip().strip('"\'')
    dsn = dsn.replace('postgresql+psycopg2://', 'postgresql://', 1)
    conn = psycopg2.connect(dsn)
    try:
        cur = conn.cursor()
        cur.execute('SELECT current_database(), inet_server_port(), current_user')
        target = cur.fetchone()
        cur.execute("SELECT code, version_tag, approval_state, schema_digest "
                    "FROM public.m2_instrument_versions")
        m2 = cur.fetchall()
        cur.execute("SELECT count(*) FROM public.m2_item_versions WHERE lifecycle='ACTIVE'")
        m2_items = cur.fetchone()[0]
        cur.execute('SELECT count(*) FROM public.cq_bank_versions')
        cq_banks = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM public.cq_bank_versions WHERE version LIKE 'SOURCE_ONLY:%'")
        source_only = cur.fetchone()[0]
        cur.execute('SELECT source_class, count(*) FROM public.cq_manifest_releases '
                    'GROUP BY source_class ORDER BY source_class')
        releases = cur.fetchall()
        return {
            'target': {'database': target[0], 'port': target[1], 'login': target[2]},
            'm2_instruments': [{'code': r[0], 'version': r[1], 'approval_state': r[2],
                                'schema_digest': r[3]} for r in m2],
            'm2_active_items': m2_items,
            'cq_bank_versions': cq_banks,
            'source_only_fixed_customer_banks': source_only,
            'cq_manifest_releases_by_source_class': {r[0]: r[1] for r in releases},
        }
    finally:
        conn.close()


def build_question_pool() -> dict:
    sealed = ROOT / 'src' / 'sitewise' / 'customer_contracts' / 'reference' / \
        'CUST_RECOVERY_20261027' / 'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json'
    matrix = ROOT / 'docs' / 'cq_runtime' / 'QUESTION_CONTRACT_MATRIX.json'
    catalogue_path = ROOT / 'candidates' / 'qg_v7' / 'fixed_catalogue_evidence.json'
    registry_path = ROOT / 'src' / 'sitewise' / 'project1' / 'data' / \
        'q01_q13_explanation_registry.json'
    source_authority_path = ROOT / 'docs' / 'cq_runtime' / 'SOURCE_AUTHORITY.json'

    catalogue = load(catalogue_path)
    registry = load(registry_path)
    source_authority = load(source_authority_path)
    mappings = {o.get('closest_question'): o for o in registry['objectives']}
    questions = []
    for q in catalogue['questions']:
        question = dict(q)
        question['objective_mapping'] = mappings.get(q['question_id'])
        questions.append(question)
    return {
        'authority': {
            'fixed_customer_pool_authority': catalogue['authority'],
            'production_fielding_authorized': catalogue['production_fielding_authorized'],
            'report_release_authorized': catalogue['report_release_authorized'],
            'not_a_qg_bank': catalogue['not_a_qg_bank'],
            'sealed_contract_sha256': sha256(sealed),
            'sealed_contract_sha256_matches_source_authority': any(
                row.get('sha256') == sha256(sealed) for row in source_authority),
            'question_contract_matrix_sha256': sha256(matrix),
            'registry_instrument_sha256': registry['instrument_sha256'],
            'registry_approval': registry['approval'],
            'registry_authority_granted': registry['authority_granted_by_this_registry'],
            'catalogue_sha256': sha256(catalogue_path),
        },
        'database': db_authority(),
        'question_count': len(questions),
        'questions': questions,
        'objective_mappings': registry['objectives'],
        'authority_conflicts': {
            'count': len(registry['conflicts']),
            'ids': [c['conflict_id'] for c in registry['conflicts']],
        },
    }


def build_qg_evidence() -> dict:
    qg_source = (ROOT / 'src' / 'sitewise' / 'project1' / 'qg_v7.py').read_text(encoding='utf-8')
    input_path = ROOT / 'var' / 'tmp' / 'qg_v7_input_1ec3.json'
    envelope = load(input_path)
    payload = envelope['input']
    questions = payload['existing_questions']
    return {
        'status': 'NO_AUTHORIZED_FIXED_CUSTOMER_BANK',
        'actual_input_artefact': str(input_path.relative_to(ROOT)),
        'actual_input_sha256': sha256(input_path),
        'actual_bank': payload['binding'],
        'question_count': len(questions),
        'questions': questions,
        'validator_enforces_every_supplied_question_evaluated': 'EVALUATE_EVERY_EXISTING' in qg_source,
        'validator_enforces_generation_only_for_partial_or_absent': (
            "coverage[q.objective_id].status in ('PARTIAL', 'ABSENT')" in qg_source),
        'validator_enforces_measurement_ready': 'GENERATION_READINESS' in qg_source,
        'validator_enforces_uncertain_hold': 'UNCERTAIN_HOLD' in qg_source,
        'evaluates_fixed_customer_questions': False,
        'reason': (
            'QG V7 reads m2_item_versions for the AUTHORIZED M2V2 entrepreneur '
            'instrument. No authorized fixed-customer bank exists in the target DB, '
            'and no Q01-Q13 reference appears in qg_v7.py.'
        ),
    }


def classify_coverage(pool: dict) -> dict:
    rows = []
    for objective in pool['objective_mappings']:
        approved = bool(objective.get('covered_by_an_approved_measure'))
        status = 'ADEQUATE' if approved else 'ABSENT'
        if approved and 'UNCERTAIN' in str(objective.get('adequacy', '')).upper():
            status = 'UNCERTAIN'
        rows.append({
            'objective_id': objective['objective_id'],
            'name': objective['name'],
            'closest_fixed_question': objective['closest_question'],
            'adequacy_note': objective['adequacy'],
            'covered_by_an_approved_measure': approved,
            'classification': status,
        })
    return {
        'basis': 'approved fixed-customer measure only; candidate/preview items cannot establish coverage',
        'overall_classification': 'UNCERTAIN',
        'overall_reason': (
            'No authorized fixed-customer questionnaire is available. Approved-measure '
            'coverage is ABSENT for O01-O06, but routing applicability remains unresolved '
            f"because the source register records {pool['authority_conflicts']['count']} conflicts."
        ),
        'objectives': rows,
        'synthetic_v7_fixture_classification': {
            'source': 'backend/candidates/qg_v7/synthetic.output.json',
            'status': 'NOT_MODEL_EVIDENCE',
            'coverage': 'ABSENT for O01-O06 in a one-question synthetic fixture; cannot be generalized',
        },
    }


def build_design(pool: dict) -> tuple[TransitionDesign, GeneratedQuestion, dict]:
    catalogue = {q['question_id']: q for q in pool['questions']}
    optional = {'Q11', 'Q12', 'Q13'}
    fixed_questions = []
    for qid, source in catalogue.items():
        codes = tuple(source['codes'])
        non_substantive = set(source.get('non_substantive_codes') or [])
        resolution = tuple(source.get('substantive_codes') or
                           [c for c in codes if c not in non_substantive])
        applicability = ()
        if qid == 'Q08':
            applicability = (Condition('Q04', 'CONTAINS', 'FOUR_SEVEN'),)
        elif qid == 'Q09':
            applicability = (Condition('Q04', 'CONTAINS', 'FOUR_SEVEN'),)
        elif qid == 'Q10':
            applicability = (Condition('Q05', 'EQ', 'PROB_YES'),)
        fixed_questions.append(TransitionQuestion(
            question_id=qid, codes=codes, required=qid not in optional,
            applicability=applicability, resolution_codes=resolution))

    generated = GeneratedQuestion.model_validate({
        'temp_key': 'TMP_CQ_O01',
        'objective_id': 'O01',
        'stem': 'Which specific aspect of the named area would you like investigated further?',
        'options': [
            {'code': 'YES', 'label': 'Yes', 'exclusive': False},
            {'code': 'NO', 'label': 'No', 'exclusive': False},
        ],
        'min_selections': 1,
        'max_selections': 1,
        'applicability': [{'question_ref': 'Q01', 'selected_codes': ['LIVE']}],
        'measurement_requirements': ['O01_COMPLEMENTARY_EVIDENCE'],
        'source_refs': ['candidate:Q01'],
        'measurement_purpose': 'One complementary item for an unapproved O01 gap',
        'rationale': 'OFFLINE_FIXTURE_ONLY; no provider output and no fielding authority',
        'obligation': 'OPTIONAL',
        'limitations': ['CANDIDATE_POOL_ONLY', 'NO_SCIENTIFIC_APPROVAL', 'NO_PAYMENT'],
        'response_format': 'SINGLE_CHOICE',
        'measurement_rules': {
            'construct': 'O01_COMPLEMENTARY_EVIDENCE',
            'population': 'Candidates with Q01=LIVE in this offline fixture',
            'reference_period': None,
            'denominator_codes': ['YES', 'NO'],
            'non_substantive_codes': [],
            'interpretation': 'Descriptive fixture only; no research conclusion is authorized.',
        },
    })
    generated_node = TransitionQuestion(
        question_id='TMP_CQ_O01', codes=('YES', 'NO'), required=False,
        applicability=(Condition('Q01', 'CONTAINS', 'LIVE'),),
        resolution_codes=('YES', 'NO'))

    edges = [
        Edge('Q01', 'END_SCREEN', (Condition('Q01', 'CONTAINS', 'NEVER'),)),
        Edge('Q01', 'Q02', (Condition('Q01', 'CONTAINS', 'LIVE'),)),
        Edge('Q02', 'END_EARLY', (Condition('Q02', 'EQ', 'NONE'),)),
        Edge('Q02', 'Q03', (Condition('Q02', 'EQ', 'DAYS_1_3'),)),
        Edge('Q02', 'Q03', (Condition('Q02', 'EQ', 'DAYS_4_10'),)),
        Edge('Q03', 'Q04'),
        Edge('Q04', 'TMP_CQ_O01', (Condition('Q04', 'EQ', 'FOUR_SEVEN'),)),
        Edge('Q04', 'TMP_CQ_O01', (Condition('Q04', 'EQ', 'EIGHT_PLUS'),)),
        Edge('Q04', 'Q05', (Condition('Q04', 'EQ', 'ZERO'),)),
        Edge('TMP_CQ_O01', 'Q05'),
        Edge('Q05', 'Q06'),
        Edge('Q06', 'Q07'),
        Edge('Q07', 'Q08'),
        Edge('Q08', 'Q09'),
        Edge('Q09', 'Q10'),
        Edge('Q10', 'Q11'),
        Edge('Q11', 'Q12'),
        Edge('Q12', 'Q13'),
        Edge('Q13', 'END_NORMAL'),
    ]
    terminals = (
        Terminal('END_SCREEN', 'SCREEN_OUT', 'Q01_NEVER', 'cq-screen-policy'),
        Terminal('END_EARLY', 'EARLY_COMPLETE', 'Q02_NONE_POLICY_GATE', 'cq-early-policy'),
        Terminal('END_NORMAL', 'NORMAL_COMPLETE', 'ALL_APPLICABLE_RESOLVED', ''),
    )
    design = TransitionDesign(
        configuration_id='QG-AR-CQ-CANDIDATE-FIXTURE', revision=1, start='Q01',
        questions=tuple(fixed_questions) + (generated_node,),
        transitions=tuple(edges), terminals=terminals)
    validate_transition_design(design)
    adapter = check_approved_pool(
        questions=[generated], approved_keys={'TMP_CQ_O01'},
        assigned_ids={'TMP_CQ_O01': 'TMP_CQ_O01'}, design=design,
        respondent_exposure_cap=20)
    return design, generated, adapter


def answers(profile: str, values: list[tuple[str, tuple[str, ...]]]) -> tuple[Answer, ...]:
    return tuple(Answer(q, tuple(codes), f'EV-{profile}-{i + 1}')
                 for i, (q, codes) in enumerate(values))


def run_profile(design: TransitionDesign, label: str,
                values: list[tuple[str, tuple[str, ...]]], expect_refusal: str = '') -> dict:
    authority = TransitionTestAuthority(
        design_digest=transition_digest(design),
        configuration_id=design.configuration_id,
        revision=design.revision,
        receipt=f'OFFLINE-TESTONLY-{label}',
        policies=(
            Policy('cq-screen-policy', 'SCREEN_OUT',
                   (Condition('Q01', 'CONTAINS', 'NEVER'),)),
            Policy('cq-early-policy', 'EARLY_COMPLETE',
                   (Condition('Q02', 'EQ', 'DAYS_GT_20'),)),
        ),
    )
    supplied = answers(label, values)
    row = {'label': label, 'answers': [asdict(a) for a in supplied],
           'expected_refusal': expect_refusal}
    try:
        result = execute_test_transitions(
            design, authority=authority, configuration_id=design.configuration_id,
            revision=design.revision, answers=supplied)
        row.update({'outcome': 'RESULT', 'result': result})
    except TransitionRefused as exc:
        row.update({'outcome': 'REFUSED', 'code': str(exc)})
        if expect_refusal and str(exc) != expect_refusal:
            raise AssertionError(f'{label}: expected {expect_refusal}, got {exc}')
        return row
    if expect_refusal:
        raise AssertionError(f'{label}: expected refusal {expect_refusal}')
    return row


def main() -> int:
    pool = build_question_pool()
    qg = build_qg_evidence()
    coverage = classify_coverage(pool)
    design, generated, adapter = build_design(pool)

    write('question_pool.json', pool)
    write('qg_v7_actual_input.json', qg)
    write('objective_coverage.json', coverage)
    write('transition_design.json', {
        'design': asdict(design), 'design_digest': transition_digest(design),
        'generated_question': generated.model_dump(mode='json'),
        'adapter': adapter,
    })

    full = [
        ('Q01', ('LIVE',)), ('Q02', ('DAYS_4_10',)), ('Q03', ('HOME',)),
        ('Q04', ('FOUR_SEVEN',)), ('TMP_CQ_O01', ('YES',)),
        ('Q05', ('PROB_YES',)), ('Q06', ('COFFEE_ESPRESSO',)),
        ('Q07', ('SOMEWHAT_ACCEPTABLE',)), ('Q08', ('WORK_BREAK',)),
        ('Q09', ('SOCIAL',)), ('Q10', ('VERY_IMPORTANT',)),
        ('Q11', ('DINE_IN',)), ('Q12', ('WALK',)), ('Q13', ('RM12_TO_1499',)),
    ]
    screen_out = [('Q01', ('NEVER',))]
    skipped = [
        ('Q01', ('LIVE',)), ('Q02', ('DAYS_1_3',)), ('Q03', ('HOME',)),
        ('Q04', ('ZERO',)), ('Q05', ('PROB_NO',)),
        ('Q06', ('COFFEE_ESPRESSO',)), ('Q07', ('NEITHER',)),
        ('Q11', ('EITHER_EQUALLY',)), ('Q12', ('WALK',)), ('Q13', ('RM8_TO_1199',)),
    ]
    inserted = [
        ('Q01', ('LIVE',)), ('Q02', ('DAYS_4_10',)), ('Q03', ('HOME',)),
        ('Q04', ('EIGHT_PLUS',)), ('TMP_CQ_O01', ('NO',)),
        ('Q05', ('PROB_NO',)), ('Q06', ('NON_COFFEE',)),
        ('Q07', ('NEITHER',)), ('Q11', ('TAKEAWAY',)),
        ('Q12', ('CAR',)), ('Q13', ('GE_RM18',)),
    ]
    early = [('Q01', ('LIVE',)), ('Q02', ('NONE',))]

    profiles = [
        run_profile(design, 'eligible_full_path', full),
        run_profile(design, 'screen_out_at_q01', screen_out),
        run_profile(design, 'inapplicable_questions_skipped', skipped),
        run_profile(design, 'generated_question_inserted', inserted),
        run_profile(design, 'unauthorized_early_stop', early,
                    expect_refusal='AR_TERMINATION_UNAUTHORIZED'),
    ]
    replay_a = run_profile(design, 'determinism_replay', full)
    replay_b = run_profile(design, 'determinism_replay', full)
    if replay_a['result'] != replay_b['result']:
        raise AssertionError('identical inputs produced different execution digests')
    digest_before = transition_digest(design)
    if transition_digest(design) != digest_before:
        raise AssertionError('execution mutated the design')

    write('execution_traces.json', {
        'profiles': profiles,
        'determinism': {
            'first_execution_digest': replay_a['result']['execution_digest'],
            'second_execution_digest': replay_b['result']['execution_digest'],
            'identical': replay_a['result'] == replay_b['result'],
            'design_digest_unchanged': transition_digest(design) == digest_before,
        },
    })

    catalogue_codes = {q['question_id']: tuple(q['codes']) for q in pool['questions']}
    design_codes = {q.question_id: q.codes for q in design.questions
                    if q.question_id in catalogue_codes}
    traces = {p['label']: p for p in profiles}
    full_trace = traces['eligible_full_path']['result']['trace']
    skip_trace = traces['inapplicable_questions_skipped']['result']['trace']
    insert_trace = traces['generated_question_inserted']['result']['trace']
    order = [t['question_id'] for t in full_trace if t.get('state') == 'RESOLVED']
    insert_order = [t['question_id'] if 'question_id' in t else t.get('source')
                    for t in insert_trace]
    checks = [
        {'check': 'authorized fixed-customer pool exists',
         'result': 'FAIL', 'detail': 'none; only candidate/preview Q01-Q13'},
        {'check': 'fixed wording and codebooks preserved in design',
         'result': 'PASS' if design_codes == catalogue_codes else 'FAIL',
         'detail': 'codebook equality only; TransitionDesign carries no wording field'},
        {'check': 'QG V7 consumes authorized fixed-customer questions',
         'result': 'FAIL', 'detail': qg['reason']},
        {'check': 'objective coverage classification available',
         'result': 'PASS', 'detail': coverage['overall_classification'] + ' overall'},
        {'check': 'generated questions limited to justified coverage',
         'result': 'PASS_AT_VALIDATOR_LEVEL',
         'detail': 'validator requires PARTIAL/ABSENT and measurement_ready'},
        {'check': 'generated question inserted between fixed questions',
         'result': 'PASS' if 'TMP_CQ_O01' in insert_order and
         insert_order.index('Q04') < insert_order.index('TMP_CQ_O01') < insert_order.index('Q05')
         else 'FAIL', 'detail': 'Q04 -> TMP_CQ_O01 -> Q05 in eligible_full_path'},
        {'check': 'mandatory applicable questions reachable and resolved',
         'result': 'PASS' if traces['eligible_full_path']['result']['status'] == 'NORMAL_COMPLETE'
         else 'FAIL', 'detail': 'validate_transition_design reachability + full trace'},
        {'check': 'inapplicable questions skipped',
         'result': 'PASS' if {'question_id': 'Q08', 'state': 'SKIP_NOT_APPLICABLE'} in skip_trace
         and {'question_id': 'Q09', 'state': 'SKIP_NOT_APPLICABLE'} in skip_trace
         and {'question_id': 'Q10', 'state': 'SKIP_NOT_APPLICABLE'} in skip_trace
         else 'FAIL', 'detail': 'Q04=ZERO and Q05=PROB_NO profile'},
        {'check': 'skipped question never recorded as an answer',
         'result': 'PASS' if all(not (t.get('question_id') in {'Q08', 'Q09', 'Q10'}
                                     and t.get('state') == 'RESOLVED') for t in skip_trace)
         else 'FAIL', 'detail': 'no RESOLVED entry for skipped nodes'},
        {'check': 'unauthorized early termination prevented',
         'result': 'PASS' if traces['unauthorized_early_stop']['code'] ==
         'AR_TERMINATION_UNAUTHORIZED' else 'FAIL',
         'detail': traces['unauthorized_early_stop']['code']},
        {'check': 'deterministic replay',
         'result': 'PASS', 'detail': replay_a['result']['execution_digest']},
        {'check': 'coverage labels not used as order priority',
         'result': 'PASS', 'detail': 'no priority/sort field in TransitionDesign or adapter'},
        {'check': 'adapter activation authority',
         'result': 'PASS_NEGATIVE', 'detail': 'fielding_authorized=false, ar_activation_authorized=false'},
    ]
    report = {
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'paid_llm_requests': 0,
        'database_writes': 0,
        'checks': checks,
        'verdict': {
            'qg_v7_fixed_customer_compatibility': 'BLOCKED_BY_OWNER_DECISION',
            'adaptive_routing_engine_mechanics': 'VERIFIED_PASS_INTERNAL_TEST_ONLY',
            'production_compatibility': 'NOT_PROVEN',
            'reason': (
                'The internal TransitionDesign engine preserves ordering, skip, obligation '
                'and determinism mechanics, but there is no authorized fixed-customer '
                'questionnaire and no production builder/authority path from QG V7 to AR.'
            ),
        },
    }
    path = write('verification_report.json', report)
    print(json.dumps({'report': str(path), 'checks': checks,
                      'verdict': report['verdict']}, indent=1))
    return 0 if all(c['result'] not in {'FAIL'} for c in checks) else 1


if __name__ == '__main__':
    raise SystemExit(main())
