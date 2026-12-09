"""Focused regression for the reusable application full-pool AR path."""
from __future__ import annotations

import pytest

from sitewise.project1.contracts import WorkflowHeld
from sitewise.services.adaptive_full_pool_ar import (
    STRICT_PROMPT_VERSION,
    build_application_full_pool_prompt,
    build_application_plan,
    derive_application_derived_facts,
    evaluate_application_full_pool_ar,
)


def _question(question_id, *, objective, role, target, options, purpose='VALIDATION'):
    return {
        'candidate_id': question_id,
        'objective_id': objective,
        'accepted_for_questionnaire': True,
        'selection_confirmed': True,
        'v7_question': {
            'question_purpose': purpose,
            'response_format': 'SINGLE_CHOICE',
            'stem': 'Synthetic stem',
            'options': [
                {'code': code, 'label': label, 'order': index}
                for index, (code, label) in enumerate(options)
            ],
            'measurement_rules': {
                'construct': 'Synthetic construct for ' + question_id,
                'planned_construct': 'Synthetic construct for ' + question_id,
                'planned_measurement_role': role,
                'target_population': target,
                'applicability': ('ANSWER_DRIVEN_CONDITIONAL_FOLLOW_UP'
                                  if role == 'CONDITIONAL_FOLLOW_UP'
                                  else 'ALL_ELIGIBLE_RESPONDENTS'),
                'evidence_tier': 'SUPPLEMENTARY',
                'requested_format': 'SINGLE_CHOICE',
                'denominator_codes': [code for code, _ in options
                                      if code not in ('NOT_SURE',)],
                'non_substantive_codes': ['NOT_SURE'] if any(
                    code == 'NOT_SURE' for code, _ in options) else [],
            },
        },
    }


def _pool(primary_options, follow_target):
    return {
        'contract': 'sitewise-confirmed-question-pool/1',
        'assessment_id': '11111111-1111-4111-8111-111111111111',
        'confirmation_id': '22222222-2222-4222-8222-222222222222',
        'assessment_revision': 3,
        'context_packet_hash': 'a' * 64,
        'questions': [
            _question('v7:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
                      objective='O01', role='PRIMARY',
                      target='All eligible respondents in the confirmed study population',
                      options=primary_options),
            _question('v7:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
                      objective='O01', role='CONDITIONAL_FOLLOW_UP',
                      target=follow_target,
                      options=[('FIRST', 'First follow-up option'),
                               ('SECOND', 'Second follow-up option')],
                      purpose='EXPLORATION'),
        ],
    }


def test_application_ar_derives_facts_from_current_pool_only():
    pool = _pool(
        [('TAKEAWAY', 'Takeaway'), ('DELIVERY', 'Delivery')],
        'Respondents who selected takeaway as the service mode',
    )
    facts, metadata = derive_application_derived_facts(pool)
    assert len(facts) == 1
    assert facts[0].source_question_id == 'v7:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
    assert facts[0].true_codes == ('TAKEAWAY',)
    assert facts[0].resolution_codes == ('TAKEAWAY', 'DELIVERY')
    assert metadata[0]['basis'] == 'TARGET_POPULATION_OPTION_MATCH'

    plan = build_application_plan(pool)
    assert plan['summary']['planned_measurements'] == 2
    assert plan['summary']['held_measurements'] == 0

    packet = build_application_full_pool_prompt(pool)
    assert packet['prompt_version'] == STRICT_PROMPT_VERSION
    assert packet['condition_fact_ids'] == [facts[0].fact_id]
    assert len(packet['canonical_context']['questions']) == 2
    assert packet['measurement_plan']['summary']['derived_fact_blueprints'] == 1
    dependency = packet['prompt_body']['response_schema']['$defs'][
        'ProposeCandidate']['properties']['declared_dependencies']
    assert dependency['maxItems'] == 1
    assert set(dependency['items']['enum']) == {
        'v7:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
        'v7:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb',
    }


def test_application_ar_accepts_valid_conditional_design_and_plans_recovery():
    pool = _pool(
        [('TAKEAWAY', 'Takeaway'), ('DELIVERY', 'Delivery')],
        'Respondents who selected takeaway as the service mode',
    )
    packet = build_application_full_pool_prompt(pool)
    fact_id = packet['condition_fact_ids'][0]
    record = {
        'outcome': 'COMPLETE',
        'parsed': {
            'proposals': [{
                'candidate_id': 'candidate-1',
                'related_questions': ['v7:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'],
                'cause_conditions': [{'fact': fact_id, 'operator': 'IS_TRUE'}],
                'validation': 'ACCEPTED',
                'compiler_defects': [],
            }],
            'abstentions': [],
        },
    }
    result = evaluate_application_full_pool_ar(packet, record)
    assert result['evaluation']['category'] == 'VALID_CONDITIONAL_DESIGN'
    assert result['recovery']['automatic_action'] == 'PREPARE_EGD_CS_INTEGRATION'


def test_application_ar_holds_ambiguous_prerequisite():
    pool = _pool(
        [('TAKEAWAY', 'Takeaway'), ('DELIVERY', 'Delivery')],
        'Respondents who selected neither takeaway nor delivery as the service mode',
    )
    pool['questions'].insert(1, _question(
        'v7:cccccccc-cccc-4ccc-8ccc-cccccccccccc',
        objective='O02', role='PRIMARY',
        target='All eligible respondents in the confirmed study population',
        options=[('TAKEAWAY', 'Takeaway'), ('DELIVERY', 'Delivery')]))
    with pytest.raises(WorkflowHeld) as exc:
        derive_application_derived_facts(pool)
    assert str(exc.value) == 'AR_APPLICATION_PREREQUISITE_AMBIGUOUS'


def _dispatcher_record(packet, *, verdict='ACCEPTED', defects=(), result='PARSED'):
    """The shape the confirmed-pool dispatcher actually returns.

    ``parsed_response`` plus a separate ``structural_validation`` list, rather than
    the classifier's ``parsed.proposals[].validation``. Both describe one contract.
    """
    follow_up = packet['canonical_context']['questions'][1]['question_id']
    return {
        'validation': {'result': result, 'code': 'AR_SCHEMA_INVALID' if result != 'PARSED' else None},
        'parsed_response': {
            'contract_version': 'p1-routing-design/1.2',
            'proposals': [{
                'candidate_id': 'candidate-1',
                'related_questions': [follow_up],
                'cause_conditions': [{'fact': packet['condition_fact_ids'][0],
                                      'operator': 'IS_TRUE'}],
            }],
            'abstentions': [],
        },
        'structural_validation': [{'candidate_id': 'candidate-1', 'outcome': verdict,
                                   'defects': list(defects)}],
    }


def test_a_dispatcher_record_is_classified_from_its_structural_validation():
    # Reading the dispatcher record without translation made two accepted
    # proposals look like an empty response, and a correct design was classified
    # MISSING_CONDITIONAL_MEASUREMENT with a regeneration recovery.
    pool = _pool(
        [('TAKEAWAY', 'Takeaway'), ('DELIVERY', 'Delivery')],
        'Respondents who selected takeaway as the service mode',
    )
    packet = build_application_full_pool_prompt(pool)
    result = evaluate_application_full_pool_ar(packet, _dispatcher_record(packet))
    assert result['evaluation']['category'] == 'VALID_CONDITIONAL_DESIGN'
    assert result['recovery']['automatic_action'] == 'PREPARE_EGD_CS_INTEGRATION'
    assert result['recovery']['full_regeneration'] is False


def test_a_rejected_dispatcher_proposal_is_not_a_valid_design():
    pool = _pool(
        [('TAKEAWAY', 'Takeaway'), ('DELIVERY', 'Delivery')],
        'Respondents who selected takeaway as the service mode',
    )
    packet = build_application_full_pool_prompt(pool)
    result = evaluate_application_full_pool_ar(
        packet, _dispatcher_record(packet, verdict='REJECTED', defects=['CONDITION_NOT_BOOLEAN']))
    assert result['evaluation']['category'] != 'VALID_CONDITIONAL_DESIGN'
    assert result['evaluation']['accepted_proposal_id'] is None


def test_an_unparsed_dispatcher_record_is_a_provider_or_schema_failure():
    pool = _pool(
        [('TAKEAWAY', 'Takeaway'), ('DELIVERY', 'Delivery')],
        'Respondents who selected takeaway as the service mode',
    )
    packet = build_application_full_pool_prompt(pool)
    record = _dispatcher_record(packet, result='FAIL')
    record['parsed_response'] = None
    result = evaluate_application_full_pool_ar(packet, record)
    assert result['evaluation']['category'] in ('AR_SCHEMA_FAILURE', 'AR_PROVIDER_FAILURE')
    assert result['evaluation']['provider_failures'] == 1
