"""Five behaviours through the real customer service routing hook.

Hermetic synthetic policies only. This does not claim live release/persistence
acceptance; adaptive_integrated_journeys.py supplies the persisted-case driver.
"""
from dataclasses import asdict, replace
from test_egd_ready_set import design, policy, C, T, I
from sitewise.project1.routing_design_engine import ready_set_answer_context, transition_digest
from sitewise.services.customer_questionnaire_service import CustomerQuestionnaireService
from sitewise.services.dynamic_cq_release import seed_route
from sitewise.services.ports.cq_store_port import CqGrant


def service_route(d, answers, terminal_policies=()):
    manifest={'contract_version':'cq-dynamic-manifest/1','version':'UNIT-ONLY',
        'policy_version':'UNIT-ONLY','synthetic_test':{'run_id':'UNIT-RUN'},
        'questions':[{'id':q.question_id,'version':'1'} for q in d.questions]}
    bundle={'design':asdict(d),'design_digest':transition_digest(d),
        'adoption_ids':['UNIT-ONLY'],'evidence_catalogue_adoption_ids':['UNIT-ONLY'],
        'terminal_policies':list(terminal_policies)}
    release={'source_class':'SYNTHETIC_FIXTURE','manifest_json':manifest,
        'policy_json':{'confirmed_pool_transitions':bundle}}
    grant=CqGrant('ISOLATED_TEST','UNIT-ONLY',False,{'synthetic_execution_run_id':'UNIT-RUN'})
    latest={}
    for qid,code in answers:
        latest[qid]={'id':qid+'1','context_digest':ready_set_answer_context(d,manifest,qid,latest),
            'value_json':[code],'state':'ANSWERED_SUBSTANTIVE'}
    rows,effective=seed_route(manifest)
    rows,effective=CustomerQuestionnaireService._transition_route(
        release,manifest,release['policy_json'],grant,latest,rows,effective)
    execution=next(r['egd_execution'] for r in rows if 'egd_execution' in r)
    return execution,rows,effective


def conditional_design():
    d=design(2)
    condition=(C('a','EQ','YES'),)
    d=replace(d,questions=(d.questions[0],replace(d.questions[1],applicability=condition)))
    return policy(d,requirements=(d.ready_set_policy.requirements[0],
        replace(d.ready_set_policy.requirements[1],applicability=condition)))


def test_customer_service_conditional_branch_shows_followup():
    execution,rows,_=service_route(conditional_design(),[('a','YES')])
    assert execution['next_question_id']=='b'
    assert next(r for r in rows if r['question_id']=='b')['verdict']=='SHOWN'


def test_customer_service_question_skip_does_not_record_negative_answer():
    execution,rows,effective=service_route(conditional_design(),[('a','NO')])
    assert execution['status']=='NORMAL_COMPLETE'
    assert execution['eligibility']['b']=='INAPPLICABLE'
    assert 'b' not in effective
    assert next(r for r in rows if r['question_id']=='b')['event_id'] is None


def test_customer_service_screenout_requires_qualification_authority():
    d=design(2)
    d=policy(d,requirements=(replace(d.ready_set_policy.requirements[0],
        evidence_role='RESPONDENT_QUALIFICATION'),d.ready_set_policy.requirements[1]))
    d=replace(d,terminals=d.terminals+(T('screen','SCREEN_OUT','UNIT qualification','SCREEN/1'),))
    terminals=[{'policy_id':'SCREEN/1','kind':'SCREEN_OUT',
                'conditions':[asdict(C('a','EQ','NO'))]}]
    execution,_,_=service_route(d,[('a','NO')],terminals)
    assert execution['status']=='SCREEN_OUT'
    assert execution['next_question_id'] is None


def test_customer_service_early_completion_requires_explicit_optional_omission():
    d=design(2,required=False)
    d=policy(d,requirements=(d.ready_set_policy.requirements[0],
        replace(d.ready_set_policy.requirements[1],mandatory=False)),
        question_rules=(I('a','ASK_WHEN_APPLICABLE',None),I('b','EVIDENCE_ONLY',None)),
        allow_supplementary_omission=True,evidence_completion_policy_id='EARLY/1')
    d=replace(d,terminals=d.terminals+(T('early','EARLY_COMPLETE','UNIT evidence sufficient','EARLY/1'),))
    execution,_,_=service_route(d,[('a','YES')],[{
        'policy_id':'EARLY/1','kind':'EARLY_COMPLETE','conditions':[]}])
    assert execution['status']=='EARLY_COMPLETE' and execution['can_submit']


def test_customer_service_normal_completion_and_repeatable_effective_answers():
    d=design(2)
    first=service_route(d,[('a','YES'),('b','NO')])
    second=service_route(d,[('a','YES'),('b','NO')])
    assert first==second
    assert first[0]['status']=='NORMAL_COMPLETE' and first[0]['can_submit']
    assert set(first[2])=={'a','b'}
