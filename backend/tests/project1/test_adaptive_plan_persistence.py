"""Regression for server-owned measurement-plan persistence into the pool.

The adaptive application AR can only distinguish an applicable, a non-applicable
and an independent measurement when the planner's role survives from the QG
request into the confirmed pool. The QG response contract deliberately does not
echo that role, so the only authority is the plan persisted with the run. These
tests pin both directions: the plan is honoured when it exists, and its absence
still refuses rather than being guessed.
"""
from __future__ import annotations

import json

import pytest

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.questionnaire_measurement_plan import declared_plan_for_intent
from sitewise.services.adaptive_full_pool_ar import (
    _compact_ar_context,
    _follow_text,
    _role,
    _rules,
    build_application_full_pool_prompt,
    build_application_plan,
    derive_application_derived_facts,
)
from sitewise.services.v7_question_selection import _server_owned_plan

PRIMARY_ID = 'v7:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
FOLLOW_ID = 'v7:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'

PRIMARY_CODES = ('VERY_DIFFICULT', 'SOMEWHAT_DIFFICULT', 'NEITHER', 'SOMEWHAT_EASY')
FOLLOW_CODES = ('PARKING', 'DISTANCE', 'NOT_SURE')


def _question(candidate_id, *, objective, codes, construct, population,
              role=None, plan=None):
    rules = {
        'construct': construct,
        'population': population,
        'interpretation': 'Synthetic interpretation for ' + candidate_id,
        'reference_period': None,
        'denominator_codes': [c for c in codes if c != 'NOT_SURE'],
        'non_substantive_codes': ['NOT_SURE'] if 'NOT_SURE' in codes else [],
    }
    item = {
        'candidate_id': candidate_id,
        'objective_id': objective,
        'accepted_for_questionnaire': True,
        'selection_confirmed': True,
        'v7_question': {
            'question_purpose': 'VALIDATION',
            'response_format': 'SINGLE_CHOICE',
            'stem': 'Synthetic stem for ' + candidate_id,
            'measurement_role': role,
            'options': [{'code': code, 'label': code.replace('_', ' ').title(),
                         'order': index}
                        for index, code in enumerate(codes)],
            'measurement_rules': rules,
        },
    }
    if plan is not None:
        item['server_owned_plan'] = plan
    return item


def _pool(questions):
    return {
        'contract': 'sitewise-confirmed-question-pool/1',
        'assessment_id': '11111111-1111-4111-8111-111111111111',
        'confirmation_id': '22222222-2222-4222-8222-222222222222',
        'assessment_revision': 14,
        'context_packet_hash': 'a' * 64,
        'questions': list(questions),
    }


def _primary():
    return _question(
        PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
        construct='Perceived ease or difficulty reaching the confirmed location.',
        population='All eligible respondents in the confirmed study population.',
        role='PRIMARY',
        plan={'measurement_role': 'PRIMARY', 'construct': 'Perceived ease',
              'target_population': 'All eligible respondents',
              'applicability': 'ALL_ELIGIBLE_RESPONDENTS',
              'evidence_tier': 'MANDATORY_WHEN_APPLICABLE',
              'approval_ref': 'QG_APPLICATION_PLAN/QAMP-TEST'})


def _follow_up(prerequisites):
    plan = {'measurement_role': 'CONDITIONAL_FOLLOW_UP',
            'construct': 'Specific perceived barriers',
            'target_population': 'Respondents who report perceived difficulty',
            'applicability': 'RESPONDENTS_REPORTING_PERCEIVED_DIFFICULTY',
            'evidence_tier': 'CONDITIONALLY_MANDATORY_WHEN_APPLICABLE',
            'applicability_prerequisites': prerequisites,
            'approval_ref': 'QG_APPLICATION_PLAN/QAMP-TEST'}
    return _question(
        FOLLOW_ID, objective='O01', codes=FOLLOW_CODES,
        construct='Specific perceived barriers to reaching the location.',
        population='Respondents who report perceived difficulty',
        plan=plan)


# ---------------------------------------------------------------- receipt read

def test_server_owned_plan_absent_when_receipt_has_no_plan():
    assert _server_owned_plan({'receipt_json': {'request': {}}}) is None
    assert _server_owned_plan({'receipt_json': None}) is None
    assert _server_owned_plan({}) is None


def test_server_owned_plan_reads_dict_and_json_string_receipts():
    plan = {'plan_id': 'QAMP-X', 'measurement_role': 'CONDITIONAL_FOLLOW_UP',
            'target_population': 'Respondents who report difficulty',
            'construct': 'Barriers', 'applicability': 'CONDITIONAL',
            'applicability_prerequisites': [{'primary_measurement_id': PRIMARY_ID}]}
    for receipt in ({'measurement_plan': plan}, json.dumps({'measurement_plan': plan})):
        found = _server_owned_plan({'receipt_json': receipt})
        assert found['measurement_role'] == 'CONDITIONAL_FOLLOW_UP'
        assert found['target_population'] == 'Respondents who report difficulty'
        assert found['approval_ref'] == 'QG_APPLICATION_PLAN/QAMP-X'


def test_server_owned_plan_ignores_a_plan_without_a_role():
    assert _server_owned_plan({'receipt_json': {'measurement_plan': {'plan_id': 'X'}}}) is None


# ------------------------------------------------------------- rule resolution

def test_role_comes_from_the_persisted_plan():
    assert _role(_follow_up([])) == 'CONDITIONAL_FOLLOW_UP'
    assert _role(_primary()) == 'PRIMARY'


def test_role_falls_back_to_the_canonical_question_field():
    item = _question(PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
                     construct='c', population='p', role='CONDITIONAL_FOLLOW_UP')
    assert _role(item) == 'CONDITIONAL_FOLLOW_UP'


def test_undeclared_question_has_no_role_and_is_never_guessed():
    item = _question(PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
                     construct='c', population='p')
    assert _role(item) == ''


def test_canonical_population_satisfies_the_target_population_read():
    item = _question(PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
                     construct='c', population='All eligible respondents in the study area')
    assert _follow_text(item) == 'All eligible respondents in the study area'


def test_plan_falls_back_to_the_canonical_population_field():
    """With no persisted plan the canonical ``population`` is the only source."""
    item = _question(PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
                     construct='c', population='All eligible respondents in the study area')
    row = build_application_plan(_pool([item]))['plan']['measurements'][0]
    assert row['target_population'] == 'All eligible respondents in the study area'
    # Undeclared measurements are independent by default, never conditional.
    assert row['measurement_role'] == 'INDEPENDENT'
    assert row['applicability'] == 'ALL_ELIGIBLE_RESPONDENTS'


def test_a_declared_plan_population_outranks_the_question_text():
    row = build_application_plan(_pool([_primary()]))['plan']['measurements'][0]
    assert row['target_population'] == 'All eligible respondents'
    assert row['measurement_role'] == 'PRIMARY'


def test_provider_projection_forwards_the_population_statement():
    item = _primary()
    context = {'questions': [{
        'question_id': PRIMARY_ID,
        'measurement_specification': {
            'rules': dict(item['v7_question']['measurement_rules']),
            'options': item['v7_question']['options'],
        },
    }]}
    compact = _compact_ar_context(context)
    rules = compact['questions'][0]['measurement_specification']['rules']
    assert rules['population'].startswith('All eligible respondents')


# --------------------------------------------------------------- strictness

def test_pool_without_a_conditional_follow_up_builds_an_independent_packet():
    """A pool of independent measurements is a legitimate outcome, not a failure.

    The packet must still be built, with an empty fact set and no proposal
    budget, so the only admissible disposition is a declared independence.
    """
    pool = _pool([_question(PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
                            construct='c', population='All eligible respondents')])
    facts, metadata = derive_application_derived_facts(pool)
    assert facts == [] and metadata == []
    packet = build_application_full_pool_prompt(pool, strict_dependencies=True)
    assert packet['no_conditional_relationships'] is True
    assert packet['derived_facts'] == []
    assert packet['condition_fact_ids'] == []
    assert packet['prompt_body']['response_schema']['properties']['proposals']['maxItems'] == 0
    assert 'NO GOVERNED APPLICABILITY FACT' in packet['prompt_body']['instruction']


def test_an_independent_packet_is_classified_as_legitimately_independent():
    from sitewise.project1.adaptive_relationship_evaluation import (
        LEGITIMATELY_INDEPENDENT, classify_adaptive_evaluation,
    )
    pool = _pool([_question(PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
                            construct='c', population='All eligible respondents')])
    packet = build_application_full_pool_prompt(pool, strict_dependencies=True)
    record = {'outcome': 'COMPLETE', 'parsed': {
        'proposals': [],
        'abstentions': [{'candidate_id': PRIMARY_ID,
                         'abstention_code': 'INDEPENDENT_QUESTION'}]}}
    evaluation = classify_adaptive_evaluation(
        record, expects_conditional=bool(packet['derived_facts']))
    assert evaluation.category == LEGITIMATELY_INDEPENDENT


def test_a_packet_with_no_conditions_still_rejects_a_proposal():
    """maxItems 0 is the structural guarantee, independent of the instruction."""
    pool = _pool([_question(PRIMARY_ID, objective='O01', codes=PRIMARY_CODES,
                            construct='c', population='All eligible respondents')])
    packet = build_application_full_pool_prompt(pool, strict_dependencies=True)
    assert packet['canonical_context']['facts'] == {}


def test_a_declared_follow_up_derives_exactly_one_governed_fact():
    follow = _follow_up([{'primary_measurement_id': PRIMARY_ID,
                          'relationship': 'SPECIFIC_BARRIERS_AFTER_REPORTED_DIFFICULTY',
                          'true_codes': ['VERY_DIFFICULT', 'SOMEWHAT_DIFFICULT']}])
    facts, metadata = derive_application_derived_facts(_pool([_primary(), follow]))
    assert len(facts) == 1 and len(metadata) == 1
    fact = facts[0]
    assert fact.source_question_id == PRIMARY_ID
    assert set(fact.true_codes) == {'VERY_DIFFICULT', 'SOMEWHAT_DIFFICULT'}
    assert metadata[0]['basis'] == 'EXPLICIT_APPLICABILITY_PREREQUISITE'
    assert metadata[0]['follow_up_question_id'] == FOLLOW_ID


def test_a_follow_up_without_a_resolvable_prerequisite_is_held():
    with pytest.raises(WorkflowHeld):
        derive_application_derived_facts(_pool([_primary(), _follow_up([])]))


def test_a_prerequisite_that_covers_every_code_is_held():
    follow = _follow_up([{'primary_measurement_id': PRIMARY_ID,
                          'true_codes': list(PRIMARY_CODES)}])
    with pytest.raises(WorkflowHeld) as held:
        derive_application_derived_facts(_pool([_primary(), follow]))
    assert str(held.value) == 'AR_APPLICATION_DERIVED_FACT_CODEBOOK_UNRESOLVED'


# ------------------------------------------------------- governed declaration

def test_declared_plan_exposes_a_real_conditional_follow_up():
    row = declared_plan_for_intent('AO03-I02')
    assert row['measurement_role'] == 'CONDITIONAL_FOLLOW_UP'
    assert row['applicability_prerequisites'][0]['primary_measurement_id'] == 'AO03-M-PRIMARY'


def test_declared_plan_is_none_for_undeclared_intents():
    assert declared_plan_for_intent('O01-NOT-PLANNED') is None
    assert declared_plan_for_intent('') is None


# ------------------------------------------- assessment-scoped declaration

ASSESSMENT = 'da774d86-2e75-41a5-8ab2-39bb96a7cd12'
PREREQUISITE = 'v7:10becdb2-bbee-5035-a1f8-113da5499dcd'


def _declared_source():
    from types import SimpleNamespace
    return SimpleNamespace(
        objectives=[SimpleNamespace(objective_id='O05', eligible=lambda: True)],
        bcb_packet={'measurement_readiness': []},
        payload={'business_conflicts': []},
        facts=SimpleNamespace(objective_text='Feature importance for the confirmed concept'),
        question_purpose=None)


def _plan_declared(monkeypatch, purposes, *, assessment=ASSESSMENT, objective='O05'):
    from sitewise.services import legacy_qg_generation as legacy
    monkeypatch.setattr(legacy, 'build_input', lambda *a, **k: (_declared_source(), {}))
    monkeypatch.setattr(legacy, 'scope_request_input', lambda *a: None)
    return legacy.prepare_requests(None, actor_id='fixture', assessment_id=assessment,
                                   objective_ids=[objective], quantity=len(purposes),
                                   request_purposes={objective: list(purposes)})


def test_a_declared_conditional_follow_up_is_dispatched_by_intent(monkeypatch):
    requests, held = _plan_declared(monkeypatch, ['VALIDATION', 'VALIDATION'])
    assert not held
    assert [r[2]['measurement_intent_id'] for r in requests] == [
        'O05-SEATING-DINEIN', 'O05-QUICKCOLLECTION-TAKEAWAY']
    plan = requests[0][0].payload['individual_request']['declared_measurement_plan']
    assert plan['measurement_role'] == 'CONDITIONAL_FOLLOW_UP'
    assert plan['applicability_prerequisites'][0]['primary_measurement_id'] == PREREQUISITE
    assert plan['applicability_prerequisites'][0]['true_codes'] == [
        'DINE_IN', 'EQUAL_PREFERENCE']


def test_a_declared_measurement_reaches_the_request_with_its_prerequisite(monkeypatch):
    requests, _ = _plan_declared(monkeypatch, ['VALIDATION'])
    plan = requests[0][0].payload['individual_request']['declared_measurement_plan']
    assert plan['applicability'] == 'RESPONDENTS_CHOOSING_DINE_IN'
    assert plan['evidence_tier'] == 'CONDITIONALLY_MANDATORY_WHEN_APPLICABLE'
    assert plan['target_population'].startswith('Respondents who report the dine-in')
    # The declared prerequisite is carried, including its triggering codes.
    assert plan['applicability_prerequisites'][0]['relationship'] == (
        'SEATING_IMPORTANCE_AFTER_DINE_IN_PREFERENCE')
    assert plan['applicability_prerequisites'][0]['derived_fact_id'] == (
        'DERIVED_DINE_IN_OR_EQUAL_PREFERENCE')


def test_a_purpose_the_declaration_does_not_define_is_refused(monkeypatch):
    with pytest.raises(WorkflowHeld) as held:
        _plan_declared(monkeypatch, ['EXPLORATION'])
    assert str(held.value) == 'QG_DECLARED_MEASUREMENT_PURPOSE_MISMATCH'


def test_an_undeclared_assessment_still_plans_from_the_catalogue(monkeypatch):
    requests, held = _plan_declared(monkeypatch, ['VALIDATION'], assessment='fixture')
    assert not held
    assert requests[0][0].payload['individual_request']['declared_measurement_plan'] is None
    assert requests[0][2]['measurement_intent_id'] is None


def test_the_declaration_is_scoped_to_one_assessment():
    from sitewise.project1 import assessment_measurement_declarations as declarations
    assert declarations.load(ASSESSMENT)['group_id'] == 'ADAPTIVE-GROUP-SERVICE-FORMAT-1'
    assert declarations.load('00000000-0000-4000-8000-000000000000') is None
    assert declarations.plan_rows('00000000-0000-4000-8000-000000000000') == {}
