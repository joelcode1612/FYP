"""Approved R1–R7 mechanics against independent PV05 expected outcomes.

Symbolic policies below are unit-test authorities, never scientific adoption of
the actual eleven-item instrument, and never persisted customer observations.
"""
from dataclasses import asdict,replace
from itertools import permutations
import pytest
from sitewise.project1.routing_design_engine import (
    AnswerCondition as C,TransitionQuestion as Q,QuestionTransition as E,TransitionTerminal as T,
    TransitionDesign,ReadySetTransitionDesign,ReadySetPolicy,EvidenceRequirement as R,
    EvidenceMapping as M,ReadyQuestionRule as I,RecordedTransitionAnswer as A,
    TransitionTestAuthority,AuthorizedTerminalPolicy,TransitionRefused,
    execute_test_transitions,validate_transition_design,transition_digest,
    transition_design_from_dict,evidence_catalogue_digest,ready_set_answer_context,
)


def design(count=3,*,required=True):
    ids=tuple(chr(97+i) for i in range(count))
    p=ReadySetPolicy('egd-cs-policy/1','RANK/1','STOP/1','TEST-CATALOGUE','1','pending',
        'UNIT-TEST-ONLY-NOT-SCIENTIFIC-ADOPTION',
        tuple(R('R_'+q,'distinct '+q,'test participants',True) for q in ids),
        tuple(M(q,'R_'+q,('YES','NO'),'UNIT-TEST-MAPPING') for q in ids),
        tuple(I(q,'ASK_WHEN_APPLICABLE',None) for q in ids),(), 'DISABLED')
    p=replace(p,catalogue_digest=evidence_catalogue_digest(p))
    return ReadySetTransitionDesign('TECHNICAL-UNIT',1,ids[0],
        tuple(Q(q,('YES','NO','REFUSED','UNSURE'),required,(),('YES','NO')) for q in ids),
        tuple(E(q,ids[i+1] if i+1<count else 'done') for i,q in enumerate(ids)),
        (T('done','NORMAL_COMPLETE','Declared collection scope complete'),),ready_set_policy=p)


def policy(d,**changes):
    p=replace(d.ready_set_policy,**changes)
    p=replace(p,catalogue_digest=evidence_catalogue_digest(p))
    return replace(d,ready_set_policy=p)


def run(d,answers=(),policies=(),blocked=()):
    authority=TransitionTestAuthority(transition_digest(d),d.configuration_id,d.revision,'UNIT-ONLY',policies)
    return execute_test_transitions(d,authority=authority,configuration_id=d.configuration_id,
        revision=d.revision,answers=answers,blocked_questions=blocked)


def answer(q,code='YES',event=None):return A(q,(code,),event or q+'1')


def test_OR01_OR05_distinct_mandatory_and_negative_answer():
    d=design(2)
    assert run(d)['next_question_id']=='a'
    r=run(d,(answer('a','NO'),))
    assert r['next_question_id']=='b' and r['unresolved_mandatory']==['R_b']
    r=run(d,(answer('a','NO'),answer('b')))
    assert r['status']=='NORMAL_COMPLETE' and r['can_submit'] and not r['unresolved_mandatory']


def test_OR02_equivalence_requires_authority_and_no_required_item_override():
    d=design(2,required=False)
    mappings=(M('a','R_a',('YES','NO'),'TEST-MAP'),M('b','R_a',('YES','NO'),'TEST-MAP'))
    d=policy(d,requirements=d.ready_set_policy.requirements[:1],mappings=mappings,
        question_rules=(I('a','EVIDENCE_ONLY',None),I('b','EVIDENCE_ONLY',None)))
    with pytest.raises(TransitionRefused,match='EQUIVALENCE_AUTHORITY_REQUIRED'):run(d)
    d=policy(d,equivalence_approval_refs=(('R_a','TEST-ONLY-EQUIVALENCE'),))
    r=run(d,(answer('a'),))
    assert r['status']=='NORMAL_COMPLETE' and r['eligibility']['b']=='EVIDENCE_ALREADY_RESOLVED'
    d=policy(d,question_rules=(I('a','ASK_WHEN_APPLICABLE',None),I('b','ASK_WHEN_APPLICABLE',None)))
    assert run(d,(answer('a'),))['next_question_id']=='b'


def test_equivalence_does_not_automatically_authorize_another_attempt_after_refusal():
    d=design(2,required=False);p=d.ready_set_policy
    d=policy(d,requirements=p.requirements[:1],
        mappings=(M('a','R_a',('YES','NO'),'TEST-MAP'),M('b','R_a',('YES','NO'),'TEST-MAP')),
        question_rules=(I('a','EVIDENCE_ONLY',None),I('b','EVIDENCE_ONLY',None)),
        equivalence_approval_refs=(('R_a','TEST-EQUIVALENCE'),))
    r=run(d,(answer('a','REFUSED'),))
    assert r['status']=='EVIDENCE_INSUFFICIENT' and r['next_question_id'] is None
    assert r['eligibility']['b']=='ALTERNATIVE_ATTEMPT_NOT_AUTHORIZED'
    d=policy(d,alternative_attempt_policy_refs=(('R_a','TEST-ALTERNATE-ATTEMPT'),))
    assert run(d,(answer('a','REFUSED'),))['next_question_id']=='b'


def test_OR03_OR07_blocked_high_priority_cannot_hide_other_useful_work():
    d=design(2)
    d=policy(d,priority_mode='ORDINAL_ASCENDING',question_rules=(
        I('a','ASK_WHEN_APPLICABLE',0,availability='UNAVAILABLE',unavailable_reason='MISSING_STIMULUS'),
        I('b','ASK_WHEN_APPLICABLE',9)))
    assert run(d)['next_question_id']=='b'
    r=run(d,(answer('b'),))
    assert r['status']=='EVIDENCE_INSUFFICIENT' and not r['can_submit'] and r['unresolved_mandatory']==['R_a']
    d=design(2)
    assert run(d,blocked=('a',))['next_question_id']=='b'
    assert run(d,(answer('b'),),blocked=('a',))['status']=='HOLD_BLOCKED'


def test_OR04_OR14_permutations_stable_tie_and_ordinal_modes():
    d=design()
    for order in permutations(d.questions):
        shuffled=replace(d,questions=order)
        assert run(shuffled)['next_question_id']=='a'
    expected=run(d,(answer('a'),answer('c')))
    assert run(d,(answer('c'),answer('a')))==expected
    d=policy(d,priority_mode='ORDINAL_ASCENDING',question_rules=tuple(
        replace(i,priority={'a':2,'b':1,'c':1}[i.question_id]) for i in d.ready_set_policy.question_rules))
    assert run(d)['next_question_id']=='b'


def test_hard_dependency_precedes_priority_and_inapplicable_skip():
    d=design(3)
    d=replace(d,questions=(d.questions[0],replace(d.questions[1],applicability=(C('a','CONTAINS','YES'),)),d.questions[2]))
    d=policy(d,priority_mode='ORDINAL_ASCENDING',question_rules=tuple(
        replace(i,priority={'a':9,'b':0,'c':5}[i.question_id]) for i in d.ready_set_policy.question_rules),
        requirements=(d.ready_set_policy.requirements[0],replace(d.ready_set_policy.requirements[1],
            applicability=(C('a','CONTAINS','YES'),)),d.ready_set_policy.requirements[2]))
    assert 'b' not in run(d)['ready_set']
    assert run(d,(answer('a'),))['next_question_id']=='b'
    r=run(d,(answer('a','NO'),))
    assert r['next_question_id']=='c' and r['eligibility']['b']=='INAPPLICABLE'
    assert run(d,(answer('a','NO'),answer('c')))['status']=='NORMAL_COMPLETE'


@pytest.mark.parametrize('code',['REFUSED','UNSURE'])
def test_OR06_OR09_nonresponse_ends_attempt_not_evidence(code):
    d=design(2);r=run(d,(answer('a',code),))
    assert r['next_question_id']=='b' and 'R_a' in r['unresolved_mandatory']
    r=run(d,(answer('a',code),answer('b')))
    assert r['status']=='EVIDENCE_INSUFFICIENT' and not r['can_submit']
    d=policy(d,allow_incomplete_submission=True)
    assert run(d,(answer('a',code),answer('b')))['can_submit']


def test_OR08_sufficiency_requires_independent_terminal_authority():
    d=design(2,required=False)
    p=d.ready_set_policy
    d=policy(d,requirements=(p.requirements[0],replace(p.requirements[1],mandatory=False)),
        question_rules=(I('a','ASK_WHEN_APPLICABLE',None),I('b','EVIDENCE_ONLY',None)),
        allow_supplementary_omission=True,evidence_completion_policy_id='EARLY/1')
    d=replace(d,terminals=d.terminals+(T('early','EARLY_COMPLETE','Adopted evidence sufficiency','EARLY/1'),))
    assert run(d,(answer('a'),))['next_question_id']=='b'
    authority=(AuthorizedTerminalPolicy('EARLY/1','EARLY_COMPLETE',()),)
    r=run(d,(answer('a'),),authority)
    assert r['status']=='EARLY_COMPLETE' and r['can_submit']
    assert run(d,(),authority)['status']=='AWAITING_ANSWER'


def test_mandatory_tier_precedes_supplementary_priority_and_unlocks():
    d=design(3);p=d.ready_set_policy
    d=policy(d,requirements=(p.requirements[0],replace(p.requirements[1],mandatory=False),p.requirements[2]),
        priority_mode='ORDINAL_ASCENDING',question_rules=(I('a','ASK_WHEN_APPLICABLE',9),
        I('b','ASK_WHEN_APPLICABLE',0),I('c','ASK_WHEN_APPLICABLE',5)))
    assert run(d)['next_question_id']=='c'
    d=policy(d,hard_dependencies=(('b','c'),))
    assert run(d)['next_question_id']=='b'  # Approved necessary prerequisite tier.


def test_OR16_all_eleven_remain_necessary_under_explicit_unit_policy():
    d=design(11);answers=()
    for q in 'abcdefghijk':
        r=run(d,answers);assert r['next_question_id']==q and not r['can_submit']
        answers+=(answer(q),)
    assert run(d,answers)['status']=='NORMAL_COMPLETE'


def test_OR11_OR12_OR13_dependency_event_context_no_resurrection():
    d=policy(design(),hard_dependencies=(('a','b'),))
    m={'version':'release','policy_version':'policy','questions':[{'id':q.question_id,'version':'1'} for q in d.questions]}
    latest={'a':{'id':'A1'},'b':{'id':'B1'}}
    original_b=ready_set_answer_context(d,m,'b',latest)
    original_c=ready_set_answer_context(d,m,'c',latest)
    latest['a']={'id':'A2'}
    assert ready_set_answer_context(d,m,'b',latest)!=original_b
    assert ready_set_answer_context(d,m,'c',latest)==original_c
    latest['a']={'id':'A3'}  # Original value restored, but event identity differs.
    assert ready_set_answer_context(d,m,'b',latest)!=original_b


@pytest.mark.parametrize('changes',[
    {'priority_mode':'WEIGHTED'}, {'priority_mode':'ORDINAL_ASCENDING'},
    {'group_policy_id':'UNAPPROVED'}, {'burden_policy_id':'UNAPPROVED'},
    {'catalogue_approval_ref':''}, {'mappings':()},
    {'hard_dependencies':(('a','b'),('b','a'))},
])
def test_missing_or_unsupported_configuration_fails_closed(changes):
    with pytest.raises(TransitionRefused):run(policy(design(),**changes))


def test_versioned_roundtrip_and_no_silent_historical_conversion():
    d=design();assert transition_design_from_dict(asdict(d))==d
    old=TransitionDesign('old',1,'a',(Q('a',('YES',),True,(),('YES',)),),(E('a','done'),),
        (T('done','NORMAL_COMPLETE','done'),))
    assert transition_design_from_dict(asdict(old))==old
    assert 'ready_set_policy' not in asdict(old)
    for mode in ('EGD_CS_READY_SET/1','future'):
        with pytest.raises(TransitionRefused):transition_design_from_dict({**asdict(old),'execution_mode':mode})


def test_normal_cq_hook_preserves_independent_and_invalidates_dependent_answers():
    from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService
    from sitewise.services.dynamic_cq_release import seed_route
    from sitewise.services.ports.cq_store_port import CqGrant
    d=policy(design(),hard_dependencies=(('a','b'),))
    m={'contract_version':'cq-dynamic-manifest/1','version':'manifest','policy_version':'policy',
        'questions':[{'id':q.question_id,'version':'1'} for q in d.questions]}
    bundle={'design':asdict(d),'design_digest':transition_digest(d),'adoption_ids':['UNIT-ONLY'],
        'evidence_catalogue_adoption_ids':['UNIT-ONLY']}
    release={'source_class':'ADOPTED','manifest_json':m,'policy_json':{'confirmed_pool_transitions':bundle}}
    grant=CqGrant('PRODUCTION','UNIT-TEST-NOT-A-FIELDING-GRANT',True)
    latest={}
    for q in ('a','b','c'):
        latest[q]={'id':q+'1','context_digest':ready_set_answer_context(d,m,q,latest),
            'value_json':['YES'],'state':'ANSWERED_SUBSTANTIVE'}
    def route():
        rows,effective=seed_route(m)
        return CustomerQuestionnaireService._transition_route(release,m,release['policy_json'],grant,latest,rows,effective)
    rows,effective=route();assert set(effective)=={'a','b','c'}
    latest['a']={**latest['a'],'id':'a2','value_json':['NO']}
    rows,effective=route();assert set(effective)=={'a','c'}
    assert next(r for r in rows if r['question_id']=='b')['state']=='PENDING'
    latest['a']={**latest['a'],'id':'a3','value_json':['YES']}
    rows,effective=route();assert set(effective)=={'a','c'}
    assert rows[0]['egd_execution']['next_question_id']=='b'


def test_ready_set_cannot_execute_as_a_release_without_catalogue_authority():
    from sitewise.project1.routing_design_engine import execute_release_transitions
    from sitewise.services.ports.cq_store_port import CqGrant
    d=design()
    release={'source_class':'ADOPTED','policy_json':{'confirmed_pool_transitions':{
        'design':asdict(d),'design_digest':transition_digest(d),'adoption_ids':['UNIT-ONLY']}}}
    with pytest.raises(TransitionRefused,match='CATALOGUE_AUTHORITY_REQUIRED'):
        execute_release_transitions(d,grant=CqGrant('PRODUCTION','unit-only',True),release=release)


def test_normal_compiler_uses_canonical_measurement_codes():
    from test_ic01_pool_subset import ctx,independent,A as QA,B as QB
    from sitewise.project1.routing_design_contract import validate_design_candidate
    from sitewise.project1.routing_design_engine import compile_confirmed_pool_design
    c=ctx();c.questions=tuple(replace(q,measurement_specification={**q.measurement_specification,
        'rules':{'denominator_codes':['YES','NO'],'non_substantive_codes':[]}}) for q in c.questions)
    p=design(2,required=False).ready_set_policy;ids={'a':QA,'b':QB}
    p=replace(p,mappings=tuple(replace(m,question_id=ids[m.question_id]) for m in p.mappings),
        question_rules=tuple(replace(i,question_id=ids[i.question_id]) for i in p.question_rules))
    p=replace(p,catalogue_digest=evidence_catalogue_digest(p))
    d=compile_confirmed_pool_design(c,[validate_design_candidate(independent(q),c) for q in (QA,QB)],
        revision=1,ready_set_policy=p)
    assert d.execution_mode=='EGD_CS_READY_SET/1'
    assert d.questions[0].resolution_codes==('YES','NO')
    c.questions=tuple(replace(q,measurement_specification={}) for q in c.questions)
    with pytest.raises(TransitionRefused,match='MEASUREMENT_BINDING_REQUIRED'):
        compile_confirmed_pool_design(c,[validate_design_candidate(independent(q),c) for q in (QA,QB)],
            revision=1,ready_set_policy=p)


def test_qualification_requires_an_explicit_adopted_policy_not_negative_interest():
    d=design(2)
    assert run(d,(answer('a','NO'),))['status']=='AWAITING_ANSWER'
    d=replace(d,terminals=d.terminals+(T('screen','SCREEN_OUT','Separate qualification','SCREEN/1'),))
    p=(AuthorizedTerminalPolicy('SCREEN/1','SCREEN_OUT',(C('a','EQ','NO'),)),)
    assert run(d,(answer('a','NO'),))['status']=='AWAITING_ANSWER'
    with pytest.raises(TransitionRefused,match='INDEPENDENT_QUALIFICATION_AUTHORITY_REQUIRED'):
        run(d,(answer('a','NO'),),p)
    d=policy(d,requirements=(replace(d.ready_set_policy.requirements[0],evidence_role='RESPONDENT_QUALIFICATION'),
        d.ready_set_policy.requirements[1]))
    r=run(d,(answer('a','NO'),),p)
    assert r['status']=='SCREEN_OUT' and r['unresolved_mandatory']==['R_b']


def test_invalid_answer_codes_and_future_dependent_evidence_cannot_enter():
    with pytest.raises(TransitionRefused,match='INVALID_ANSWER_CODE'):
        run(design(),(answer('a','INVENTED'),))
    d=policy(design(),hard_dependencies=(('a','b'),))
    with pytest.raises(TransitionRefused,match='ANSWER_CONTEXT_UNVERIFIED'):
        run(d,(answer('b'),))


def test_owner_policy_preparation_does_not_approve_and_exact_adoption_is_separate(monkeypatch):
    from test_ic01_pool_subset import ctx,independent,A as QA,B as QB
    from sitewise.project1.routing_design_contract import validate_design_candidate
    from sitewise.project1.routing_design_engine import compile_confirmed_pool_design
    from sitewise.services import confirmed_routing_policy as service
    from sitewise.project1.contracts import WorkflowHeld
    c=ctx();c.questions=tuple(replace(q,measurement_specification={**q.measurement_specification,
        'rules':{'denominator_codes':['YES','NO'],'non_substantive_codes':[]}}) for q in c.questions)
    candidates=[validate_design_candidate(independent(q),c) for q in (QA,QB)]
    base=compile_confirmed_pool_design(c,candidates,revision=1)
    p=design(2,required=False).ready_set_policy;ids={'a':QA,'b':QB}
    p=replace(p,mappings=tuple(replace(m,question_id=ids[m.question_id]) for m in p.mappings),
        question_rules=tuple(replace(i,question_id=ids[i.question_id]) for i in p.question_rules))
    p=replace(p,catalogue_digest=evidence_catalogue_digest(p))
    events=[]
    monkeypatch.setattr(service,'_pool',lambda *a,**k:(c,{'confirmation_id':'unit'}))
    monkeypatch.setattr(service,'assemble',lambda *a,**k:{'ready':True,'bundle':{'design':asdict(base),'adoption_ids':['UNIT-ROUTING-ADOPTION']}})
    monkeypatch.setattr(service,'_policy_event',lambda *a,**k:(events.append(k['detail']),str(len(events)))[1])
    prepared=service.prepare_execution_policy(None,None,actor_id='unit',assessment_id='unit',expected_revision=1,
        policy=asdict(p),terminal_policies=[],receipt='UNIT-REVIEW-PREPARED')
    assert not prepared['adopted'] and events[-1]['scientific_approval_granted'] is False
    # Preparation and normal assembly must compile exactly the same reviewed design.
    expected=compile_confirmed_pool_design(c,candidates,revision=1,ready_set_policy=p)
    assert prepared['manifest']['compiled_design_digest']==transition_digest(expected)
    monkeypatch.setattr(service,'_execution_policy_draft',lambda *a:prepared)
    monkeypatch.setattr(service,'_adopted_execution_policy',lambda *a,**k:None)
    events.clear()
    with pytest.raises(WorkflowHeld,match='EXPLICIT_CATALOGUE_APPROVAL_REQUIRED'):
        service.adopt_execution_policy(None,None,actor_id='unit',assessment_id='unit',expected_revision=1,
            manifest_sha256=prepared['manifest_sha256'],approve_evidence_catalogue=False,receipt='UNIT-DECLINED')
    assert not events
    with pytest.raises(WorkflowHeld,match='DRAFT_BINDING_INVALID'):
        service.adopt_execution_policy(None,None,actor_id='unit',assessment_id='unit',expected_revision=1,
            manifest_sha256='wrong',approve_evidence_catalogue=True,receipt='UNIT-WRONG-HASH')
    assert not events
    monkeypatch.setattr(service,'assemble',lambda *a,**k:{'ready':True,'bundle':{'design':asdict(base),'adoption_ids':['CHANGED-AUTHORITY']}})
    with pytest.raises(WorkflowHeld,match='DRAFT_BINDING_INVALID'):
        service.adopt_execution_policy(None,None,actor_id='unit',assessment_id='unit',expected_revision=1,
            manifest_sha256=prepared['manifest_sha256'],approve_evidence_catalogue=True,receipt='UNIT-STALE-ROUTING')
    assert not events
    monkeypatch.setattr(service,'assemble',lambda *a,**k:{'ready':True,'bundle':{'design':asdict(base),'adoption_ids':['UNIT-ROUTING-ADOPTION']}})
    result=service.adopt_execution_policy(None,None,actor_id='unit',assessment_id='unit',expected_revision=1,
        manifest_sha256=prepared['manifest_sha256'],approve_evidence_catalogue=True,receipt='UNIT-EXPLICIT-REVIEW')
    assert result['adopted'] and not result['publication_authorized']
    assert [e['event_kind'] for e in events]==[
        'EVIDENCE_CATALOGUE_ADOPTED','EGD_EXECUTION_POLICY_ADOPTED']
    events.clear()
    monkeypatch.setattr(service,'_adopted_execution_policy',lambda *a,**k:{'manifest_sha256':prepared['manifest_sha256'],'event_id':'UNIT-ALREADY'})
    retry=service.adopt_execution_policy(None,None,actor_id='unit',assessment_id='unit',expected_revision=1,
        manifest_sha256=prepared['manifest_sha256'],approve_evidence_catalogue=True,receipt='UNIT-EXPLICIT-REVIEW')
    assert retry['already_adopted'] and not events


def test_terminal_condition_validation_is_shared_with_compilation():
    from sitewise.project1.routing_design_engine import validate_terminal_policies
    d=design()
    for c in (C('invented','EQ','YES'),C('a','EQ','invented'),C('a','IN','YES')):
        with pytest.raises(TransitionRefused,match='POLICY_INVALID'):
            validate_terminal_policies(d,(AuthorizedTerminalPolicy('bad','SCREEN_OUT',(c,)),))


def test_unavailable_ancestor_is_insufficient_not_invented_recoverability():
    d=design();p=d.ready_set_policy
    d=policy(d,hard_dependencies=(('a','b'),('b','c')),
        question_rules=(replace(p.question_rules[0],availability='UNAVAILABLE',unavailable_reason='CONFIRMED_MISSING_STIMULUS'),)
            +p.question_rules[1:])
    assert run(d)['status']=='EVIDENCE_INSUFFICIENT'


def test_declared_supplementary_work_cannot_lose_its_necessary_prerequisite():
    d=design(3,required=False);p=d.ready_set_policy
    # a/c are approved alternatives; c already resolved their requirement.
    # b still has its own ask obligation and specifically depends on a's event.
    d=policy(d,requirements=tuple(replace(r,mandatory=False) for r in p.requirements[:2]),
        mappings=(p.mappings[0],p.mappings[1],M('c','R_a',('YES','NO'),'TEST-MAP')),
        equivalence_approval_refs=(('R_a','TEST-EQUIVALENCE'),),hard_dependencies=(('a','b'),),
        question_rules=(I('a','EVIDENCE_ONLY',None),I('b','ASK_WHEN_APPLICABLE',None),I('c','EVIDENCE_ONLY',None)))
    assert run(d,(answer('c'),))['next_question_id']=='a'
