"""Reviewed current-pool catalogue using existing EGD preparation/adoption."""
import json
from dataclasses import asdict,replace
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT
from sitewise.db.m2_session import get_m2_engine
from sitewise.db.routing_session import routing_session_for
from sitewise.services import confirmed_routing_policy as service
from sitewise.project1.routing_design_engine import (
    ReadySetPolicy,EvidenceRequirement,EvidenceMapping,ReadyQuestionRule,
    evidence_catalogue_digest,transition_design_from_dict,bind_ready_set_policy,
    AuthorizedTerminalPolicy,AnswerCondition,TransitionTestAuthority,
    execute_test_transitions,RecordedTransitionAnswer,transition_digest)

if __name__=='__main__':
    output=ROOT/'backend/reports/cp_report05_20261205/CURRENT_EGD_POLICY_ADOPTION.json'
    if output.exists():raise RuntimeError('READ_EXISTING_POLICY_RECORD_FIRST')
    engine=get_m2_engine();context,pool=service._pool(engine,OWNER,ASSESSMENT,14)
    assert len(pool['questions'])==11
    byid={q['candidate_id']:q for q in pool['questions']}
    membership=next(q for q in context.questions if q.objective_ids[0]=='O06'
        and byid[q.question_id]['question_purpose']=='EXPLORATION').question_id
    approval='OWNER-AUTHORIZED-KOTA14-EXACT11-DEVELOPMENT-MAPPING'
    requirements=[];mappings=[];rules=[]
    ordered=[membership]+sorted(q.question_id for q in context.questions if q.question_id!=membership)
    for q in context.questions:
        body=byid[q.question_id]['v7_question'];m=body['measurement_rules']
        rid=body['objective_id']+'.'+body['question_purpose']
        requirements.append(EvidenceRequirement(rid,m['construct'],m['population'],True,
            evidence_role='RESPONDENT_QUALIFICATION' if q.question_id==membership else 'RESEARCH'))
        mappings.append(EvidenceMapping(q.question_id,rid,tuple(m['denominator_codes']),approval))
        rules.append(ReadyQuestionRule(q.question_id,'ASK_WHEN_APPLICABLE',ordered.index(q.question_id)))
    policy=ReadySetPolicy('egd-cs-policy/1','KOTA14-QUALIFICATION-THEN-ORDINAL/1',
        'KOTA14-ALL-APPLICABLE-EVIDENCE/1','KOTA14-EXACT11-EVIDENCE','1','pending',approval,
        tuple(requirements),tuple(mappings),tuple(rules),
        tuple((membership,q) for q in ordered if q!=membership),'ORDINAL_ASCENDING')
    policy=replace(policy,catalogue_digest=evidence_catalogue_digest(policy))
    terminals=(AuthorizedTerminalPolicy('KOTA14-SELFREPORTED-TARGET-QUALIFICATION/1','SCREEN_OUT',
        (AnswerCondition(membership,'CONTAINS','NOT_OFFICE_WORKER'),)),)
    with routing_session_for(OWNER,write=True) as session:
        base=service.assemble(session,engine,actor_id=OWNER,assessment_id=ASSESSMENT,expected_revision=14)
        design=bind_ready_set_policy(transition_design_from_dict(base['bundle']['design']),context,policy,terminals)
        authority=TransitionTestAuthority(transition_digest(design),design.configuration_id,14,
            'Exact-policy preparation checks, not persisted respondent evidence',terminals)
        def run(answers):return execute_test_transitions(design,authority=authority,
            configuration_id=design.configuration_id,revision=14,answers=tuple(answers))
        first=run([]);assert first['next_question_id']==membership
        screened=run([RecordedTransitionAnswer(membership,('NOT_OFFICE_WORKER',),'PREP-SCREEN')])
        assert screened['status']=='SCREEN_OUT'
        refusal=run([RecordedTransitionAnswer(membership,('PREFER_NOT_TO_SAY',),'PREP-NONRESPONSE')])
        assert refusal['status']!='SCREEN_OUT'
        answers=[];sequence=[]
        while True:
            step=run(answers)
            if step['next_question_id'] is None:break
            qid=step['next_question_id'];sequence.append(qid)
            code='OFFICE_WORKER' if qid==membership else next(m.substantive_codes[0] for m in mappings if m.question_id==qid)
            answers.append(RecordedTransitionAnswer(qid,(code,),'PREP-'+str(len(answers))))
            assert len(sequence)<=11
        assert len(sequence)==11 and step['can_submit']
        prepared=service.prepare_execution_policy(session,engine,actor_id=OWNER,assessment_id=ASSESSMENT,
            expected_revision=14,policy=asdict(policy),terminal_policies=[asdict(t) for t in terminals],
            receipt='Reviewed exact11 current codebooks; self-reported eligibility only; all applicable research evidence required; nonresponse cannot prove sufficiency.')
        adopted=service.adopt_execution_policy(session,engine,actor_id=OWNER,assessment_id=ASSESSMENT,
            expected_revision=14,manifest_sha256=prepared['manifest_sha256'],approve_evidence_catalogue=True,
            receipt='Owner-authorized development catalogue/policy adoption: exact11 versions; no fabricated branches, no production fielding or customer-evidence claim.')
        assembled=service.assemble(session,engine,actor_id=OWNER,assessment_id=ASSESSMENT,expected_revision=14)
        session.commit()
    output.write_text(json.dumps({'policy':asdict(policy),'terminals':[asdict(t) for t in terminals],
        'preparation_checks':{'screen_out':screened,'refusal':refusal,'normal_sequence':sequence,'normal':step},
        'prepared':prepared,'adopted':adopted,'assembled':assembled},indent=2,default=str),encoding='utf-8')
    print(json.dumps({'adopted':adopted,'ready':assembled['ready'],'question_count':11},default=str))
