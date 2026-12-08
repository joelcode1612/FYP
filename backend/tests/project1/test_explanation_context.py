from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.explanation_context import (
    build_context, compare_expectation, deterministic_demo, prepare_request,
    validate_context_output,
)


def measurement(v=10):
    return {'Q': 12, 'S': 11, 'A': 11, 'V': v}


def options(counts, *, v=10, non_substantive=()):
    from decimal import Decimal
    result = []
    for code, count in counts.items():
        result.append({'code': code, 'label': code.replace('_', ' ').title(),
                       'count': count, 'percentage': str((Decimal(count) * 100 / v).quantize(Decimal('0.0001')))
                       if v else None})
    return result


def compare(expected, values=None, *, v=10, response='single_select',
            state='SYNTHETIC_PREVIEW_ONLY', non_substantive=()):
    values = values or {'A': 6, 'B': 3, 'C': 1}
    return compare_expectation(expected_codes=expected, options=options(values, v=v),
        measurement=measurement(v), response_kind=response, render_state=state,
        non_substantive_codes=list(non_substantive))


def test_expected_dominant_tied_zero_and_multiple_options_are_deterministic():
    assert compare(['A'])['state'] == 'EXPECTED_CODE_HIGHEST_COUNT'
    tied = compare(['A'], {'A': 4, 'B': 4, 'C': 2})
    assert tied['state'] == 'EXPECTED_CODE_TIED_FOR_HIGHEST'
    zero = compare(['C'], {'A': 6, 'B': 4, 'C': 0})
    assert zero['state'] == 'EXPECTED_CODE_ZERO_SELECTIONS'
    multi = compare(['A', 'B'])
    assert multi['state'] == 'MULTIPLE_EXPECTED_CODES_PER_OPTION'
    assert [item['code'] for item in multi['items']] == ['A', 'B']


def test_missing_refusal_not_shown_and_insufficient_are_not_negative_preferences():
    assert compare(None)['state'] == 'EXPECTATION_UNAVAILABLE'
    assert compare(['A'], v=0)['state'] == 'INSUFFICIENT_EVIDENCE'
    assert compare(['REFUSED'], {'A': 8, 'REFUSED': 2}, non_substantive=['REFUSED'])['items'][0]['status'] == 'NON_SUBSTANTIVE_EXPECTED_CODE'
    hidden = compare(['A'], state='NOT_SHOWN')
    assert hidden['state'] == 'NOT_COMPARABLE_NOT_SHOWN'
    assert hidden['items'] == []


def _bound_context():
    from sitewise.services.business_context_v1 import source_hash
    packet = {'concept': {'name': 'Proposed café'}, 'business_description': {'summary': 'Kota Damansara café'},
              'limitations': []}
    bcb_hash = source_hash(packet)
    assignment = {'assessment_id': 'assessment-1', 'owner_user_id': 'owner-1',
        'revision': 14, 'confirmation_id': 'confirmation-1', 'context_id': 'context-1',
        'context_packet_hash': bcb_hash}
    bcb = {k: assignment[k] for k in ('assessment_id','owner_user_id','confirmation_id','context_id')}
    bcb.update({'assessment_revision': 14, 'packet_hash': bcb_hash,
        'lifecycle_status': 'PERSISTED', 'packet_json': {**packet, 'packet_hash': bcb_hash}})
    question = {'id': 'v7:question-1', 'version': 'question-version-1',
        'source_question_sha256': 'question-sha', 'type': 'single_select',
        'objective_id': 'O01', 'question_purpose': 'VALIDATION',
        'wording': {'EN': 'Which category? '}, 'validation': {'non_substantive_codes': ['REFUSED']},
        'measurement_specification': {'construct': 'Preference', 'limitations': 'Stated preference only.'}}
    expectation = {**assignment, 'assessment_revision': 14, 'action': 'CONFIRM', 'question_sha256': 'question-sha',
                   'expected_option_codes': ['A'], 'rationale': 'Owner hypothesis'}
    snapshot = {'id': 'snapshot-1', 'fingerprint': 'source-fingerprint',
        'question_version': 'question-version-1', 'campaign_id': 'campaign-1',
        'slot_id': 'v7:question-1', 'counts_json': {}}
    chart = {'question_id': 'v7:question-1', 'question_version': 'question-version-1',
        'campaign_id': 'campaign-1', 'evidence_context_hash': 'a' * 64,
        'render_state': 'SYNTHETIC_PREVIEW_ONLY', 'source_provenance': 'SYNTHETIC_TEST',
        'measurement': {'Q': 12, 'S': 11, 'A': 11, 'V': 10},
        'options': [{'code': 'A', 'label': 'Choice A', 'count': 6, 'percentage': '60.0000'},
                    {'code': 'B', 'label': 'Choice B', 'count': 4, 'percentage': '40.0000'}],
        'denominator_scope': 'V', 'admission': {'real_reportable': False}}
    return assignment, question, expectation, bcb, snapshot, chart


def test_context_and_provider_request_are_versioned_and_non_authorizing():
    values = _bound_context()
    context = build_context(assignment=values[0], release_id='release-1', manifest_hash='manifest-hash', campaign_id='campaign-1',
        question=values[1], expectation=values[2], bcb=values[3], snapshot=values[4], chart_spec=values[5])
    request = prepare_request(context)
    assert request['authority'] == 'NONE'
    assert request['prompt_version'] == 'EE01-CONTEXT-AWARE-1-CAND'
    assert request['interpretation_inputs']['comparison']['items'][0]['count'] == 6
    assert request['messages'][0]['role'] == 'system'
    assert 'business implications' in request['messages'][0]['content']
    assert request['messages'][1]['role'] == 'user'
    assert 'question-version-1' in request['messages'][1]['content']
    demo = deterministic_demo(context)
    assert demo['llm_execution'] == 'NOT_ATTEMPTED'
    assert demo['admitted'] is False and demo['real_reportable'] is False
    validate_context_output(demo, context)


def test_context_output_rejects_binding_comparison_numerical_and_scope_drift():
    values = _bound_context()
    context = build_context(assignment=values[0], release_id='release-1', manifest_hash='manifest-hash',
        campaign_id='campaign-1', question=values[1], expectation=values[2], bcb=values[3],
        snapshot=values[4], chart_spec=values[5])
    output = deterministic_demo(context)

    stale = {**output, 'bindings': {**output['bindings'], 'question_version': 'old'}}
    with __import__('pytest').raises(WorkflowHeld, match='BINDING_MISMATCH'):
        validate_context_output(stale, context)

    wrong_comparison = {**output, 'comparison': {**output['comparison'], 'state': 'EXPECTED_CODE_ZERO_SELECTIONS'}}
    with __import__('pytest').raises(WorkflowHeld, match='COMPARISON_MISMATCH'):
        validate_context_output(wrong_comparison, context)

    invented_number = {**output, 'sections': {**output['sections'],
        'business_implications': 'A total of 999 customers will respond.'}}
    with __import__('pytest').raises(WorkflowHeld, match='UNSUPPORTED_NUMBER'):
        validate_context_output(invented_number, context)

    unsupported_claim = {**output, 'sections': {**output['sections'],
        'business_implications': 'This proves demand.'}}
    with __import__('pytest').raises(WorkflowHeld, match='UNSUPPORTED_CLAIM'):
        validate_context_output(unsupported_claim, context)

    missing_limitations = {**output, 'sections': {**output['sections'], 'limitations': []}}
    with __import__('pytest').raises(WorkflowHeld, match='LIMITATIONS_REQUIRED'):
        validate_context_output(missing_limitations, context)


def test_context_rejects_stale_question_and_non_synthetic_demo():
    values = list(_bound_context())
    values[2] = {**values[2], 'assessment_revision': 13}
    context = build_context(assignment=values[0], release_id='release-1', manifest_hash='manifest-hash', campaign_id='campaign-1',
        question=values[1], expectation=values[2], bcb=values[3], snapshot=values[4], chart_spec=values[5])
    assert context['expectation']['binding'] == 'STALE_OR_MISMATCHED'
    values[5] = {**values[5], 'source_provenance': 'PRODUCTION'}
    # The comparison builder can read production evidence, but the synthetic
    # demonstration renderer must refuse to describe it.
    context = build_context(assignment=values[0], release_id='release-1', manifest_hash='manifest-hash',
        campaign_id='campaign-1', question=values[1], expectation=values[2],
        bcb=values[3], snapshot=values[4], chart_spec=values[5])
    with __import__('pytest').raises(WorkflowHeld):
        deterministic_demo(context)


def test_comparison_refuses_invalid_counts_and_measurement_hash():
    invalid = compare_expectation(expected_codes=['A'], options=[
        {'code': 'A', 'label': 'A', 'count': '6', 'percentage': '60'}],
        measurement=measurement(), response_kind='single_select',
        render_state='SYNTHETIC_PREVIEW_ONLY')
    assert invalid['state'] == 'MEASUREMENT_INVALID'

    values = list(_bound_context())
    values[5] = {**values[5], 'evidence_context_hash': ''}
    with __import__('pytest').raises(WorkflowHeld, match='MEASUREMENT_BINDING_INVALID'):
        build_context(assignment=values[0], release_id='release-1', manifest_hash='manifest-hash',
            campaign_id='campaign-1', question=values[1], expectation=values[2],
            bcb=values[3], snapshot=values[4], chart_spec=values[5])


def test_exact_reference_period_text_does_not_authorize_invented_measurements():
    values = list(_bound_context())
    values[1] = {**values[1], 'wording': {'EN': 'Thinking about the past 30 days, choose one.'}}
    context = build_context(assignment=values[0], release_id='release-1', manifest_hash='manifest-hash',
        campaign_id='campaign-1', question=values[1], expectation=values[2],
        bcb=values[3], snapshot=values[4], chart_spec=values[5])
    output = deterministic_demo(context)
    valid = {**output, 'sections': {**output['sections'],
        'concept_interpretation': context['question']['wording']}}
    validate_context_output(valid, context)
    invalid = {**output, 'sections': {**output['sections'],
        'customer_research_findings': 'There were 30 substantive responses.'}}
    with __import__('pytest').raises(WorkflowHeld, match='UNSUPPORTED_NUMBER'):
        validate_context_output(invalid, context)


def _execution_context_fixture():
    from sitewise.project1.explanation_technical import bind
    from sitewise.project1.explanation_context import bind_execution_context
    values = _bound_context()
    context = build_context(assignment=values[0], release_id='release-1', manifest_hash='manifest-hash',
        campaign_id='campaign-1', question=values[1], expectation=values[2], bcb=values[3],
        snapshot=values[4], chart_spec=values[5])
    packet = {'context_id': 'a' * 64, 'source_fingerprint': 'source-fingerprint',
        'snapshot_hash': 'source-fingerprint', 'snapshot_id': 'snapshot-1',
        'measurement_ruleset_id': 'question-version-1', 'task_mode': 'CLAIM_EXPLANATION',
        'reference_universe': [], 'question': {'question_id': 'v7:question-1'}}
    chart = {'spec': {**values[5], 'admission': {'real_reportable': False}}}
    packet = bind(packet, chart)
    return context, bind_execution_context(packet, context)


def test_genuine_path_binds_full_context_without_changing_existing_output_schema():
    from copy import deepcopy
    from sitewise.project1.explanation_context import execution_context_enabled, context_source_fingerprint
    from sitewise.project1.explanation_prompt import build_request
    from sitewise.project1.explanation_technical import CONTEXT_PROMPT_VERSION
    context, packet = _execution_context_fixture()
    assert execution_context_enabled(packet)
    assert packet['context_id'] == context['context_hash']
    assert packet['snapshot_hash'] == context_source_fingerprint(context)
    request = build_request(None, packet, prompt_version=CONTEXT_PROMPT_VERSION)
    assert request['output_schema_version'] == 'ee01-explanation/1'
    assert request['context_aware']['expectation']['codes'] == ['A']
    assert request['required_echo']['context_id'] == context['context_hash']
    changed = deepcopy(packet)
    changed['context_aware']['expectation']['codes'] = ['B']
    assert not execution_context_enabled(changed)
    with __import__('pytest').raises(WorkflowHeld):
        build_request(None, changed, prompt_version=CONTEXT_PROMPT_VERSION)


def test_execution_guard_requires_comparison_and_expected_option():
    from sitewise.project1.explanation_context import validate_execution_context
    from sitewise.project1.explanation_technical import baseline
    context, packet = _execution_context_fixture()
    candidate = baseline(packet).model_copy(update={'origin': 'LLM',
        'summary': 'Expected comparison: ' + context['comparison']['state'] + '. Test interpretation.',
        'research_interpretation': 'Expected option A is compared with simulated responses.'})
    assert validate_execution_context(candidate, packet) is None
    assert validate_execution_context(candidate.model_copy(update={'summary': 'Wrong comparison.'}), packet)
    assert validate_execution_context(candidate.model_copy(update={'research_interpretation': 'Unbound comparison.'}), packet)


def test_persisted_context_view_requires_live_audit_and_exact_context():
    from sitewise.project1.explanation_context import persisted_context_view, context_source_fingerprint
    context, packet = _execution_context_fixture()
    result = {'prompt_version': 'EE01-CONTEXT-AWARE-1-CAND', 'context_id': context['context_hash'],
        'source_fingerprint': context_source_fingerprint(context), 'snapshot_id': 'snapshot-1',
        'question_id': 'v7:question-1', 'execution_kind': 'AI_ATTEMPTED', 'outcome': 'AI_VALIDATED',
        'validation_status': 'valid', 'validation_rules': [f'V{i:02}' for i in range(1, 11)],
        'validation_failures': [], 'audit_gap': [], 'admitted': False,
        'model_requested': 'deepseek-v4.1-flash-1017', 'model_returned': 'deepseek-v4.1-flash-1017',
        'run_id': 'test-run', 'attempt_no': 1, 'result_id': 'test-result', 'request_sha256': 'b' * 64,
        'candidate': {'origin': 'LLM', 'observation_interpretation': 'TEST DATA ONLY',
            'summary': 'Expected comparison: ' + context['comparison']['state'] + '. Test expectation comparison.',
            'research_interpretation': 'Test concept interpretation.', 'planning_implication': 'Test implication.',
            'limitations': 'Synthetic test; not market evidence.'}}
    view = persisted_context_view(result, context)
    assert view['llm_execution'] == 'RETURNED_VALIDATED'
    assert view['admitted'] is False
    assert view['sections']['expectation_comparison'] == 'Test expectation comparison.'
    for key, value in [('outcome', 'DETERMINISTIC_ONLY'), ('model_returned', 'MOCKED'),
                       ('validation_rules', ['V01']), ('admitted', True), ('context_id', 'stale')]:
        with __import__('pytest').raises(WorkflowHeld):
            persisted_context_view({**result, key: value}, context)
    with __import__('pytest').raises(WorkflowHeld):
        validate_context_output(view, context)  # offline guard must stay offline-only


def test_context_candidate_runs_all_existing_engine_guards_and_store_roundtrip():
    from sitewise.project1.explanation_technical import baseline, CONTEXT_PROMPT_VERSION
    from sitewise.project1.explanation_execution import ExplanationExecutionService, result_record
    from sitewise.project1.explanation_store import build_result, InMemoryExplanationStore
    from sitewise.services.ee01_explanation_service import _numbers_in
    context, packet = _execution_context_fixture()
    t = packet['technical_interpretation']
    m = t['counts']
    observation = f"Q={m['Q']}; S={m['S']}; A={m['A']}; V={m['V']} "
    observation += ' '.join(f"{o['code']}={o['count']}/{o['denominator']}; percentage={o['percentage']}" for o in t['options'])
    observation += ' Highest codes: ' + ', '.join(t['highest_codes']) + ' Lowest codes: ' + ', '.join(t['lowest_codes'])
    candidate = baseline(packet).model_copy(update={'origin': 'LLM',
        'observation_interpretation': observation,
        'research_interpretation': 'Expected option A illustrates the owner hypothesis for the proposed café using simulated evidence only.',
        'planning_implication': 'Investigate this assumption with genuine customer evidence before commercial decisions.',
        'summary': 'Expected comparison: ' + context['comparison']['state'] + '. Synthetic test comparison only.'})
    class OfflineDispatch:
        last_execution = {'run_id': '00000000-0000-0000-0000-000000000001', 'attempt_no': 1,
            'prompt_version': CONTEXT_PROMPT_VERSION, 'model_requested': 'MOCKED-CONTEXT-TEST',
            'model_returned': 'MOCKED-CONTEXT-TEST', 'request_sha256': 'c' * 64}
        def __call__(self, packet):
            return candidate
    engine = ExplanationExecutionService(prompt_version=CONTEXT_PROMPT_VERSION)
    outcome = engine.execute(packet=packet, baseline=baseline(packet), effective_state='TECHNICAL_TEST_AUTHORIZED',
        allowed_claim_ids={t['claim_id']}, allowed_numbers=_numbers_in(packet),
        own_tokens={context['comparison']['state']}, execution_authorized=True,
        authorized_prompt_version=CONTEXT_PROMPT_VERSION, dispatch=OfflineDispatch())
    assert outcome.outcome == 'AI_VALIDATED', [(f.rule_id, f.code, f.detail) for f in outcome.validation if not f.passed]
    assert len(outcome.validation) == 10 and all(f.passed for f in outcome.validation)
    record = result_record(result=outcome, packet=packet, assessment_id='assessment-1',
        campaign_id='campaign-1', snapshot_id='snapshot-1', question_id='v7:question-1',
        ruleset_version='question-version-1', registry_version='registry-1', registry_sha256='d' * 64)
    saved = build_result(record=record, candidate=candidate, registry_version='registry-1',
        registry_sha256='d' * 64, result_id='test-result', owner_user_id='owner-1')
    store = InMemoryExplanationStore()
    store.record(saved)
    assert store.current(assessment_id='assessment-1', snapshot_id='snapshot-1', question_id='v7:question-1').source_fingerprint == packet['source_fingerprint']
    assert saved.research_interpretation == candidate.research_interpretation
    assert not saved.admitted
