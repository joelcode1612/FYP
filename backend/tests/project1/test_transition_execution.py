"""Internal synthetic fixtures only: approvals below carry no research authority.

Run with the external AR_CP073 safe runner, excluding shared DB conftest.
"""
from dataclasses import replace

import pytest

from sitewise.project1.routing_design_engine import (
    AnswerCondition as C, AuthorizedTerminalPolicy as Policy,
    QuestionTransition as E, RecordedTransitionAnswer as A,
    TransitionDesign as D, TransitionQuestion as InternalQ, TransitionTerminal as T,
    TransitionTestAuthority as Authority, TransitionRefused,
    execute_test_transitions as execute, transition_digest, validate_transition_design,
)


def Q(question_id, codes, **kwargs):
    # Explicit synthetic measurement-resolution policy, not a business rule.
    kwargs.setdefault('resolution_codes', tuple(c for c in codes if c not in {'UNSURE', 'REFUSED'}))
    return InternalQ(question_id, codes, **kwargs)


def fixture():
    return D('SYN-CP073', 1, 'a', (Q('a', ('YES', 'NO', 'UNSURE', 'REFUSED')),
                                  Q('b', ('YES', 'NO'))),
             (E('a', 'b'), E('b', 'done')),
             (T('done', 'NORMAL_COMPLETE', 'SYN_REQUIRED_ANSWERED'),))


def authority(d, policies=()):
    return Authority(transition_digest(d), d.configuration_id, d.revision,
                     'TESTONLY-AR-CP073', policies)


def run(d=None, answers=(), policies=(), **kw):
    d = d or fixture()
    return execute(d, authority=authority(d, policies), configuration_id=d.configuration_id,
                   revision=d.revision, answers=answers, **kw)


def a(q='a', *codes):
    return A(q, codes or ('YES',), 'SYN-EVENT-' + q)


def refused(code, fn):
    with pytest.raises(TransitionRefused, match='^' + code + '$'):
        fn()


def test_explicitly_routed_out_prerequisite_propagates_without_fabricated_answer():
    d=D('skip-chain',1,'a',(
        Q('a',('YES','NO')),
        Q('b',('YES','NO'),applicability=(C('a','EQ','YES'),)),
        Q('c',('YES','NO'),applicability=(C('b','EQ','YES'),))),
        (E('a','b'),E('b','c'),E('c','end')),
        (T('end','NORMAL_COMPLETE','All applicable questions completed'),))
    out=run(d,answers=(a('a','NO'),))
    assert out['status']=='NORMAL_COMPLETE'
    assert [t['question_id'] for t in out['trace'] if t.get('state')=='SKIP_NOT_APPLICABLE']==['b','c']
    assert [t['question_id'] for t in out['trace'] if t.get('state')=='RESOLVED']==['a']


def branching():
    d = fixture()
    return replace(d, transitions=(E('a', 'b', (C('a', 'EQ', 'YES'),)),
                                   E('a', 'done', (C('a', 'EQ', 'NO'),)), E('b', 'done')),
                   questions=(d.questions[0], replace(d.questions[1],
                              applicability=(C('a', 'EQ', 'YES'),))))


def terminal_design(kind):
    return D('SYN-CP073', 1, 'a', (Q('a', ('ELIGIBLE', 'INELIGIBLE', 'NO', 'STOP')),),
             (E('a', 'end'),), (T('end', kind, 'SYN_POLICY_OUTCOME', 'syn-policy'),))


def test_AR_T01_unconditional_transition():
    assert run(answers=(a(),))['next_question_id'] == 'b'


def test_AR_T02_conditional_transition():
    assert run(branching(), (a('a', 'YES'),))['next_question_id'] == 'b'
    assert run(branching(), (a('a', 'NO'),))['status'] == 'NORMAL_COMPLETE'


def test_AR_T03_earlier_answer_dependency():
    d = fixture()
    d = replace(d, transitions=(E('a', 'b'), E('b', 'done', (C('a', 'EQ', 'YES'),))))
    assert run(d, (a(), a('b')))['status'] == 'NORMAL_COMPLETE'


def test_AR_T04_multiselect_preserves_all_applicable_followups():
    d = D('SYN-MULTI', 1, 'a', (Q('a', ('X', 'Y')),
          Q('b', ('YES',), applicability=(C('a', 'CONTAINS', 'X'),)),
          Q('c', ('YES',), applicability=(C('a', 'CONTAINS', 'Y'),))),
          (E('a', 'b'), E('b', 'c'), E('c', 'done')),
          (T('done', 'NORMAL_COMPLETE', 'SYN_ALL_FOLLOWUPS'),))
    assert run(d, (a('a', 'X', 'Y'),))['next_question_id'] == 'b'
    assert run(d, (a('a', 'X', 'Y'), a('b')))['next_question_id'] == 'c'
    assert run(d, (a('a', 'X', 'Y'), a('b'), a('c')))['status'] == 'NORMAL_COMPLETE'
    # An edge cannot hide the second applicable measurement.
    bypass = replace(d, transitions=(E('a', 'b'), E('b', 'done'), E('c', 'done'),
                                    E('a', 'c', (C('a', 'EQ', 'Y'),))))
    refused('AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED',
            lambda: run(bypass, (a('a', 'X', 'Y'), a('b'))))


def test_AR_T05_inapplicable_question_is_skipped_with_reason():
    d = fixture()
    d = replace(d, questions=(d.questions[0], replace(d.questions[1],
                applicability=(C('a', 'EQ', 'YES'),))))
    r = run(d, (a('a', 'NO'),))
    assert r['status'] == 'NORMAL_COMPLETE'
    assert {'question_id': 'b', 'state': 'SKIP_NOT_APPLICABLE'} in r['trace']


def test_AR_T06_unresolved_applicability_never_negative():
    d = fixture()
    d = replace(d, questions=(replace(d.questions[0], applicability=(C('b', 'EQ', 'YES'),)),
                             d.questions[1]))
    refused('AR_FORWARD_DEPENDENCY', lambda: run(d))


def test_AR_T07_explicit_test_screen_policy():
    d = terminal_design('SCREEN_OUT')
    p = (Policy('syn-policy', 'SCREEN_OUT', (C('a', 'EQ', 'INELIGIBLE'),)),)
    assert run(d, (a('a', 'INELIGIBLE'),), p)['status'] == 'SCREEN_OUT'


def test_AR_T08_negative_business_interest_is_not_screen_authority():
    d = terminal_design('SCREEN_OUT')
    p = (Policy('syn-policy', 'SCREEN_OUT', (C('a', 'EQ', 'INELIGIBLE'),)),)
    refused('AR_TERMINATION_UNAUTHORIZED', lambda: run(d, (a('a', 'NO'),), p))


def test_AR_T09_explicit_test_early_stop_and_obligations():
    d = terminal_design('EARLY_COMPLETE')
    p = (Policy('syn-policy', 'EARLY_COMPLETE', (C('a', 'EQ', 'STOP'),)),)
    assert run(d, (a('a', 'STOP'),), p)['status'] == 'EARLY_COMPLETE'


def test_AR_T10_premature_completion_rejected():
    d = fixture()
    d = replace(d, transitions=(E('a', 'done', (C('a', 'EQ', 'NO'),)),
                                E('a', 'b', (C('a', 'EQ', 'YES'),)), E('b', 'done')))
    refused('AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED', lambda: run(d, (a('a', 'NO'),)))


def test_AR_T11_normal_completion():
    assert run(answers=(a(), a('b')))['status'] == 'NORMAL_COMPLETE'


def test_AR_T12_circular_graph_rejected():
    d = fixture()
    d = replace(d, transitions=d.transitions + (E('b', 'a'),))
    refused('AR_CIRCULAR_GRAPH', lambda: run(d))


def test_AR_T13_unknown_question_rejected():
    d = fixture()
    refused('AR_UNKNOWN_QUESTION', lambda: run(replace(d, transitions=(E('a', 'unknown'),))))


def test_AR_T14_invalid_answer_code_rejected():
    refused('AR_INVALID_ANSWER_CODE', lambda: run(answers=(a('a', 'BOGUS'),)))
    d = fixture()
    refused('AR_INVALID_ANSWER_CODE', lambda: run(replace(d, transitions=(
        E('a', 'b', (C('a', 'EQ', 'BOGUS'),)), E('b', 'done')))))


def test_AR_T15_ambiguous_transitions_rejected():
    d = fixture()
    refused('AR_TRANSITION_AMBIGUOUS', lambda: run(replace(d,
        transitions=d.transitions + (E('a', 'done'),)), (a(),)))


def test_AR_T16_missing_transition_is_failure_not_completion():
    d = fixture()
    refused('AR_TRANSITION_MISSING', lambda: run(replace(d, transitions=(
        E('a', 'b', (C('a', 'EQ', 'YES'),)), E('b', 'done'))), (a('a', 'NO'),)))


def test_AR_T17_duplicate_answer_or_presentation_prevented():
    refused('AR_DUPLICATE_ANSWER_OR_PRESENTATION', lambda: run(answers=(a(), a())))
    refused('AR_DUPLICATE_ANSWER_OR_PRESENTATION', lambda: run(answers=(
        a(), A('b', ('YES',), 'SYN-EVENT-a'))))


def test_AR_T18_replay_is_identical_and_does_not_mutate():
    d = fixture()
    before = transition_digest(d)
    assert run(d, (a(), a('b'))) == run(d, (a(), a('b')))
    assert transition_digest(d) == before


def test_AR_T19_actual_historical_session_selector_preserved():
    from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService
    from types import SimpleNamespace
    # Actual legacy _view, with pure injected routing rows; no DB/app import.
    from unittest.mock import patch
    rows = [{'slot_id': 'Q01', 'question_id': 'Q01', 'verdict': 'SHOWN', 'state': 'PENDING'}]
    unit = SimpleNamespace(latest=lambda sid: {}, exposure_map=lambda sid: {}, receipt=lambda sid: None)
    m = {'questions': [{'id': 'Q01', 'validation': {}, 'stimulus_dependencies': []}],
         'authorized_question_ids': ['Q01'], 'stimulus_order': [],'consent_version':'TEST-CONSENT/1'}
    s = dict(id='s', campaign_id='c', release_id='r', state='ACTIVE', consented=True,
             revision=1, locale='EN')
    svc = CustomerQuestionnaireService.__new__(CustomerQuestionnaireService)
    svc.reference = None
    svc.contract = {}
    with patch('sitewise.services.customer_questionnaire_service.route', return_value=(rows, {})), \
         patch('sitewise.project1.consent_notice.build_notice', return_value={}):
        v = svc._view(unit, s, {'manifest_hash': 'hash'}, m, {},
                      SimpleNamespace(scope='PRODUCTION', production_fielding_authorized=True,measurement_context={}))
    assert v['next_slot_id'] == 'Q01'
    assert v['can_submit'] is False


def test_AR_T20_stale_revision_rejected():
    d = fixture()
    refused('AR_CONFIGURATION_STALE', lambda: execute(d, authority=authority(d),
            configuration_id=d.configuration_id, revision=2))


def test_AR_T21_unauthorized_design_rejected():
    d = fixture()
    for auth in (None, replace(authority(d), receipt=''),
                 replace(authority(d), scope='PRODUCTION'),
                 replace(authority(d), design_digest='wrong')):
        refused('AR_DESIGN_UNAUTHORIZED', lambda: execute(d, authority=auth,
                configuration_id=d.configuration_id, revision=1))


def test_AR_T22_missing_stopping_policy_rejected():
    for kind in ('EARLY_COMPLETE', 'SCREEN_OUT'):
        refused('AR_TERMINATION_UNAUTHORIZED', lambda: run(terminal_design(kind), (a('a', 'STOP'),)))


@pytest.mark.parametrize('code', ['UNSURE', 'REFUSED'])
def test_unresolved_special_answers_require_explicit_branch(code):
    refused('AR_TRANSITION_MISSING', lambda: run(branching(), (a('a', code),)))


def test_operator_unavailable_prerequisite_and_future_events_rejected():
    d = fixture()
    refused('AR_UNSUPPORTED_OPERATOR', lambda: run(replace(d, transitions=(
        E('a', 'b', (C('a', 'PYTHON', 'YES'),)), E('b', 'done')))))
    refused('AR_FORWARD_DEPENDENCY', lambda: run(replace(d, transitions=(
        E('a', 'b', (C('b', 'EQ', 'YES'),)), E('b', 'done'))), (a(),)))
    refused('AR_ANSWER_SEQUENCE_INVALID', lambda: run(answers=(a('b'),)))


def test_early_policy_cannot_override_outstanding_measurement():
    d = fixture()
    d = replace(d, transitions=(E('a', 'done', (C('a', 'EQ', 'NO'),)),
        E('a', 'b', (C('a', 'EQ', 'YES'),)), E('b', 'done')),
        terminals=(T('done', 'EARLY_COMPLETE', 'SYN_STOP', 'syn-policy'),))
    p = (Policy('syn-policy', 'EARLY_COMPLETE', (C('a', 'EQ', 'NO'),)),)
    refused('AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED', lambda: run(d, (a('a', 'NO'),), p))


def test_malformed_design_and_unreachable_nodes():
    refused('AR_DESIGN_MALFORMED', lambda: validate_transition_design({}))
    d = fixture()
    refused('AR_UNREACHABLE_NODE', lambda: run(replace(d, questions=d.questions + (Q('c', ('YES',)),))))
    malformed = replace(d, questions=(replace(d.questions[0],
        applicability=(C('b', 'EQ', 'YES'),)), replace(d.questions[1], codes=None)))
    refused('AR_QUESTION_MALFORMED', lambda: validate_transition_design(malformed))


def test_nonresponse_is_not_measurement_resolution_without_explicit_policy():
    refused('AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED',
            lambda: run(answers=(a('a', 'REFUSED'), a('b'))))
    d = fixture()
    d = replace(d, questions=(replace(d.questions[0], resolution_codes=('YES', 'REFUSED')),
                             d.questions[1]))
    assert run(d, (a('a', 'REFUSED'), a('b')))['status'] == 'NORMAL_COMPLETE'
    refused('AR_MEASUREMENT_RESOLUTION_POLICY_REQUIRED', lambda: run(replace(d,
        questions=(replace(d.questions[0], resolution_codes=()), d.questions[1]))))


@pytest.mark.parametrize('change,code', [
    ({'version': 'future'}, 'AR_DESIGN_VERSION_OR_BINDING_INVALID'),
    ({'configuration_id': []}, 'AR_DESIGN_VERSION_OR_BINDING_INVALID'),
    ({'revision': True}, 'AR_DESIGN_VERSION_OR_BINDING_INVALID'),
    ({'start': []}, 'AR_NODE_INVALID_OR_DUPLICATE'),
    ({'questions': ()}, 'AR_DESIGN_MALFORMED'),
])
def test_internal_type_validation(change, code):
    refused(code, lambda: run(replace(fixture(), **change)))


def test_terminal_policy_cannot_use_unknown_or_malformed_conditions():
    d = terminal_design('EARLY_COMPLETE')
    for p in (Policy([], 'EARLY_COMPLETE', (C('a', 'EQ', 'STOP'),)),
              Policy('syn-policy', 'EARLY_COMPLETE', (C('unknown', 'EQ', 'STOP'),)),
              Policy('syn-policy', 'EARLY_COMPLETE', ())):
        refused('AR_POLICY_INVALID', lambda: run(d, (a('a', 'STOP'),), (p,)))


def test_current_graph_never_imported_into_ordinary_cq_paths():
    import inspect
    from sitewise.domain import cq_runtime
    from sitewise.services import customer_questionnaire_service
    for module in (cq_runtime, customer_questionnaire_service):
        source = inspect.getsource(module)
        assert 'execute_test_transitions' not in source
        assert 'TRANSITION_VERSION' not in source
