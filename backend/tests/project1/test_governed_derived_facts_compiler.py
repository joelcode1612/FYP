"""Pure, database-free regression checks for governed derived facts.

No respondent data, provider call or release authority is used here. These are
mechanism tests for the existing ready-set compiler and interpreter.
"""
from dataclasses import asdict, replace

import pytest

from sitewise.project1.routing_design_engine import (
    AnswerCondition as C,
    AuthorizedTerminalPolicy,
    DERIVED_INTERNAL_PREFIX,
    DERIVED_FACT_VERSION,
    EvidenceMapping as M,
    EvidenceRequirement as R,
    QuestionTransition as E,
    ReadyQuestionRule as I,
    ReadySetPolicy,
    ReadySetTransitionDesign,
    RecordedTransitionAnswer as A,
    TransitionQuestion as Q,
    TransitionRefused,
    TransitionTerminal as T,
    TransitionTestAuthority,
    TransitionDesign,
    execute_test_transitions,
    evidence_catalogue_digest,
    transition_design_from_dict,
    transition_digest,
    validate_transition_design,
)

FACT_NODE = DERIVED_INTERNAL_PREFIX + 'F_BREAD'


def _record(**changes):
    row = {
        'fact_id': 'F_BREAD',
        'version': DERIVED_FACT_VERSION,
        'source_question_id': 'a',
        'true_codes': ['YES'],
        'resolution_codes': ['YES', 'NO'],
        'approval_ref': 'OWNER-GOVERNED-FACT/1',
        'definition_digest': 'unit-definition-digest',
        'pool_fingerprint': 'unit-confirmed-pool-digest',
        'authority': 'SERVER_OWNED_DERIVED_FACT',
    }
    row.update(changes)
    return row


def _design(record=None):
    ids = ('a', FACT_NODE, 'b', 'c')
    requirements = (
        R('R_a', 'source', 'respondents', True),
        R('R_fact', 'derived fact', 'respondents', False),
        R('R_b', 'conditional follow-up', 'respondents', True,
          (C(FACT_NODE, 'EQ', 'TRUE'),)),
        R('R_c', 'independent', 'respondents', True),
    )
    mappings = (
        M('a', 'R_a', ('YES', 'NO'), 'UNIT'),
        M(FACT_NODE, 'R_fact', ('TRUE', 'FALSE'), 'UNIT'),
        M('b', 'R_b', ('X', 'Y'), 'UNIT'),
        M('c', 'R_c', ('YES', 'NO'), 'UNIT'),
    )
    rules = (
        I('a', 'ASK_WHEN_APPLICABLE', None),
        I(FACT_NODE, 'EVIDENCE_ONLY', None),
        I('b', 'ASK_WHEN_APPLICABLE', None),
        I('c', 'ASK_WHEN_APPLICABLE', None),
    )
    policy = ReadySetPolicy('egd-cs-policy/1', 'RANK/1', 'STOP/1', 'TEST', '1', 'pending',
                            'UNIT-ONLY-NOT-SCIENTIFIC-ADOPTION', requirements,
                            mappings, rules, (('a', FACT_NODE),), 'DISABLED')
    policy = replace(policy, catalogue_digest=evidence_catalogue_digest(policy))
    questions = (
        Q('a', ('YES', 'NO', 'UNSURE', 'PREFER_NOT_TO_ANSWER'), True, (), ('YES', 'NO')),
        Q(FACT_NODE, ('TRUE', 'FALSE'), False, (), ('TRUE', 'FALSE')),
        Q('b', ('X', 'Y'), True, (C(FACT_NODE, 'EQ', 'TRUE'),), ('X', 'Y')),
        Q('c', ('YES', 'NO'), True, (), ('YES', 'NO')),
    )
    design = ReadySetTransitionDesign('UNIT-DERIVED-FACTS', 1, 'a', questions,
        tuple(E(q, ids[i + 1] if i + 1 < len(ids) else 'done') for i, q in enumerate(ids)),
        (T('done', 'NORMAL_COMPLETE', 'Declared collection scope complete'),),
        ready_set_policy=policy, derived_facts=(record or _record(),))
    validate_transition_design(design)
    return design


def _run(design, answers=()):
    authority = TransitionTestAuthority(transition_digest(design), design.configuration_id,
                                        design.revision, 'UNIT-ONLY')
    return execute_test_transitions(design, authority=authority,
        configuration_id=design.configuration_id, revision=design.revision, answers=answers)


def test_true_fact_is_internal_and_follow_up_is_next():
    result = _run(_design(), (A('a', ('YES',), 'evt-a'),))
    assert result['next_question_id'] == 'b'
    assert FACT_NODE not in result['ready_set']
    assert result['derived_fact_states'][FACT_NODE] == 'TRUE'
    assert result['eligibility'][FACT_NODE] == 'ATTEMPT_RESOLVED'


def test_false_fact_skips_only_the_conditional_question():
    result = _run(_design(), (A('a', ('NO',), 'evt-a'),))
    assert result['next_question_id'] == 'c'
    assert result['eligibility']['b'] == 'INAPPLICABLE'
    assert result['derived_fact_states'][FACT_NODE] == 'FALSE'
    complete = _run(_design(), (A('a', ('NO',), 'evt-a'), A('c', ('YES',), 'evt-c')))
    assert complete['status'] == 'NORMAL_COMPLETE'


def test_unresolved_fact_blocks_follow_up_but_independent_question_continues():
    result = _run(_design(), (A('a', ('UNSURE',), 'evt-a'),))
    assert result['next_question_id'] == 'c'
    assert result['derived_fact_states'][FACT_NODE] == 'UNRESOLVED'
    assert result['eligibility'][FACT_NODE] == 'APPLICABILITY_UNRESOLVED'
    # The block is permanent, not temporary: the only answer that could resolve
    # the fact has already been given. The follow-up is still never asked and
    # still never becomes eligible; only the state label is more precise.
    assert result['eligibility']['b'] == 'APPLICABILITY_UNRESOLVED'
    assert result['eligibility']['b'] not in ('ELIGIBLE', 'ATTEMPT_RESOLVED', 'INAPPLICABLE')


def test_unresolved_fact_withholds_follow_up_instead_of_demanding_it():
    """A respondent who cannot judge is not trapped: the withheld follow-up is
    reported, never coerced to inapplicable, and never turned into evidence.

    The only remaining obligation here is R_a -- the respondent's own mandatory
    source answer was non-substantive. The gated follow-up no longer contributes
    an unfillable demand, which is what made this a dead end before.
    """
    result = _run(_design(), (A('a', ('UNSURE',), 'evt-a'), A('c', ('YES',), 'evt-c')))
    states = {e['requirement_id']: e['state'] for e in result['evidence']}
    assert states['R_b'] == 'APPLICABILITY_WITHHELD'
    assert result['unresolved_mandatory'] == ['R_a']
    assert [w['question_id'] for w in result['unresolved_applicability']] == ['b']
    assert result['unresolved_applicability'][0]['deciding_codes'] == {'a': ['UNSURE']}
    assert result['derived_fact_states'][FACT_NODE] == 'UNRESOLVED'
    assert result['eligibility']['b'] == 'APPLICABILITY_UNRESOLVED'


def test_refusal_and_uncertainty_remain_distinct_when_withheld():
    uncertain = _run(_design(), (A('a', ('UNSURE',), 'evt-a'), A('c', ('YES',), 'evt-c')))
    refused = _run(_design(), (A('a', ('PREFER_NOT_TO_ANSWER',), 'evt-a'), A('c', ('YES',), 'evt-c')))
    for result in (uncertain, refused):
        states = {e['requirement_id']: e['state'] for e in result['evidence']}
        assert states['R_b'] == 'APPLICABILITY_WITHHELD'
        assert 'R_b' not in result['unresolved_mandatory']
        assert result['eligibility']['b'] == 'APPLICABILITY_UNRESOLVED'
    assert (uncertain['unresolved_applicability'][0]['deciding_codes']['a']
            != refused['unresolved_applicability'][0]['deciding_codes']['a'])


def test_unanswered_source_is_temporary_not_withheld():
    """Nothing is withheld before the source is answered: the run waits."""
    result = _run(_design())
    assert result['status'] == 'AWAITING_ANSWER'
    assert result['next_question_id'] == 'a'
    assert 'unresolved_applicability' not in result


def test_ordinary_completion_carries_no_withheld_applicability():
    result = _run(_design(), (A('a', ('YES',), 'evt-a'), A('b', ('X',), 'evt-b'), A('c', ('YES',), 'evt-c')))
    assert result['status'] == 'NORMAL_COMPLETE'
    assert result['reason'] == 'DECLARED_COLLECTION_SCOPE_COMPLETE'
    assert 'unresolved_applicability' not in result


def test_internal_fact_cannot_be_supplied_as_a_respondent_answer():
    with pytest.raises(TransitionRefused, match='AR_INTERNAL_FACT_ANSWER_FORBIDDEN'):
        _run(_design(), (A(FACT_NODE, ('TRUE',), 'forged'),))


def test_unapproved_or_unbound_fact_record_is_refused():
    bad = _record(approval_ref='')
    with pytest.raises(TransitionRefused, match='AR_DERIVED_FACT_RECORD_INVALID'):
        _design(bad)
    stale = _record(pool_fingerprint='')
    with pytest.raises(TransitionRefused, match='AR_DERIVED_FACT_RECORD_INVALID'):
        _design(stale)


def test_roundtrip_preserves_governed_fact_binding():
    design = _design()
    decoded = transition_design_from_dict(asdict(design))
    assert transition_digest(decoded) == transition_digest(design)
    assert decoded.derived_facts == design.derived_facts


def test_empty_derived_facts_does_not_change_historical_digest():
    design = _design()
    legacy = asdict(design)
    legacy['derived_facts'] = []
    assert transition_digest(legacy) == transition_digest({k: v for k, v in legacy.items()
                                                          if k != 'derived_facts'})


# -- application compilation pathway (no database, no provider) ------------

POOL_A = 'v7:00000000-0000-4000-8000-000000000001'
POOL_B = 'v7:00000000-0000-4000-8000-000000000002'


def _pool_context():
    from sitewise.project1.derived_applicability_facts import DerivedBooleanFact
    from sitewise.project1.routing_design_context import build_confirmed_pool_context

    def item(qid, codes, substantive, non_substantive):
        return {'candidate_id': qid, 'accepted_for_questionnaire': True,
            'selection_confirmed': True, 'objective_id': 'O01',
            'v7_question': {'response_format': 'SINGLE_CHOICE', 'stem': 'Unit item',
                'options': [{'code': code, 'label': code} for code in codes],
                'measurement_rules': {'construct': 'Unit construct',
                    'denominator_codes': substantive,
                    'non_substantive_codes': non_substantive},
                'question_purpose': 'VALIDATION', 'obligation': 'REQUIRED',
                'min_selections': 1, 'max_selections': 1}}

    pool = {'contract': 'sitewise-confirmed-question-pool/1',
        'questions': [item(POOL_A, ['YES', 'NO', 'UNSURE'], ['YES', 'NO'], ['UNSURE']),
                      item(POOL_B, ['X', 'Y'], ['X', 'Y'], [])],
        'assessment_id': 'unit', 'confirmation_id': 'unit',
        'assessment_revision': 1, 'context_packet_hash': 'unit'}
    fact = DerivedBooleanFact('F_BREAD', POOL_A, ('YES',), ('YES', 'NO'),
                              'Bread selected', 'OWNER-GOVERNED-FACT/1')
    return build_confirmed_pool_context(pool, [fact])


def _pool_candidates(context):
    from sitewise.project1.routing_design_contract import validate_design_candidate

    dependent = {'candidate_id': 'UNIT-DEPENDENT', 'design_title': 'Conditional unit item',
        'related_objectives': ['O01'], 'related_questions': [POOL_B],
        'research_contribution': 'Unit dependency evaluation',
        'research_limitation': 'No population finding',
        'cause_conditions': [{'fact': 'F_BREAD', 'operator': 'IS_TRUE', 'values': [],
                              'source_ref': 'GOVERNED:F_BREAD'}],
        'logical_operator': 'ALL', 'declared_dependencies': [POOL_A],
        'routing_effects': [{'question_id': POOL_B, 'effect': 'ADMIT'}],
        'source_references': ['GOVERNED:F_BREAD'],
        'measurement_implications': 'Unit conditional measurement',
        'scientific_uncertainties': 'Not scientifically adopted'}
    independent = {'candidate_id': 'UNIT-INDEPENDENT', 'abstention_code': 'INDEPENDENT_QUESTION',
        'abstention_reason': 'No dependency', 'related_questions': [POOL_A],
        'related_objectives': ['O01']}
    return [validate_design_candidate(independent, context),
            validate_design_candidate(dependent, context)]


def _pool_policy():
    node = DERIVED_INTERNAL_PREFIX + 'F_BREAD'
    policy = ReadySetPolicy('egd-cs-policy/1', 'RANK/1', 'STOP/1', 'TEST', '1', 'pending',
        'UNIT-ONLY',
        (R('R_A', 'source', 'respondents', True),
         R('R_FACT', 'derived fact', 'respondents', False),
         R('R_B', 'follow-up', 'respondents', True, (C(node, 'EQ', 'TRUE'),))),
        (M(POOL_A, 'R_A', ('YES', 'NO'), 'UNIT'),
         M(node, 'R_FACT', ('TRUE', 'FALSE'), 'UNIT'),
         M(POOL_B, 'R_B', ('X', 'Y'), 'UNIT')),
        (I(POOL_A, 'ASK_WHEN_APPLICABLE', None),
         I(node, 'EVIDENCE_ONLY', None),
         I(POOL_B, 'ASK_WHEN_APPLICABLE', None)), (), 'DISABLED')
    return replace(policy, catalogue_digest=evidence_catalogue_digest(policy))


def test_application_compiler_accepts_governed_derived_fact_from_confirmed_pool():
    from sitewise.project1.routing_design_engine import compile_confirmed_pool_design

    context = _pool_context()
    assert 'F_BREAD' in context.derived_facts
    assert 'F_BREAD' in context.facts
    design = compile_confirmed_pool_design(context, _pool_candidates(context), revision=1,
        ready_set_policy=_pool_policy())
    assert design.derived_facts[0]['fact_id'] == 'F_BREAD'
    node = next(q for q in design.questions if q.question_id == DERIVED_INTERNAL_PREFIX + 'F_BREAD')
    assert node.required is False and node.resolution_codes == ('TRUE', 'FALSE')
    assert (POOL_A, DERIVED_INTERNAL_PREFIX + 'F_BREAD') in design.ready_set_policy.hard_dependencies
    validate_transition_design(design)
