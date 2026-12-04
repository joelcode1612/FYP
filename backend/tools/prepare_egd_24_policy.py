"""Prepare the owner-approved bounded mapping; no adoption/publication/answers."""
import runpy,json
from pathlib import Path
from dataclasses import asdict,replace
from uuid import UUID
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sqlalchemy.orm import Session
from sitewise.db.session import engine
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import confirmed_routing_policy as service
from sitewise.project1.routing_design_engine import (ReadySetPolicy,EvidenceRequirement,
    EvidenceMapping,ReadyQuestionRule,evidence_catalogue_digest,transition_design_from_dict,
    bind_ready_set_policy,execute_test_transitions,TransitionTestAuthority,RecordedTransitionAnswer,
    transition_digest)
owner=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56');aid=UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119')
out=Path('var/egd_24_pool_20261204')
proposal=json.loads((out/'EGD_EVIDENCE_MAPPING_PROPOSAL.json').read_text(encoding='utf-8'))
approval='OWNER-20261204-EGD24-A-D-BOUNDED-SYNTHETIC'
reqs={};mappings=[];rules=[]
for row in proposal['questions']:
    rid=row['requirement_id']
    if rid not in reqs:
        reqs[rid]=EvidenceRequirement(rid,
            'Single most-preferred planned product category for a hypothetical social visit' if rid=='O02.SOCIAL_CATEGORY_PREFERENCE' else row['construct'],
            'Study respondents; student membership self-reported and not externally verified' if rid=='O02.SOCIAL_CATEGORY_PREFERENCE' else row['population'],
            row['mandatory_proposal'])
    mappings.append(EvidenceMapping(row['question_id'],rid,tuple(row['substantive_codes_proposal']),approval))
    rules.append(ReadyQuestionRule(row['question_id'],
        'ASK_WHEN_APPLICABLE' if row['mandatory_proposal'] else 'EVIDENCE_ONLY',None))
for gap in proposal['unavailable_research_requirements']:
    rid=gap['objective']+'.UNRESOLVED_ORIGINAL_OBLIGATION'
    reqs[rid]=EvidenceRequirement(rid,gap['requirement'],'Study respondents',True,
        unavailable_reason=gap['reason'])
policy=ReadySetPolicy('egd-cs-policy/1','EGD24-MANDATORY-STABLE-ID/1',
    'EGD24-NO-UNAUTHORIZED-EARLY-STOP/1','EGD24-REV51-BOUNDED-EVIDENCE','1','pending',approval,
    tuple(reqs.values()),tuple(mappings),tuple(rules),(),'DISABLED',
    equivalence_approval_refs=(('O02.SOCIAL_CATEGORY_PREFERENCE',approval+'-O02-BOUNDED-ALTERNATIVE'),),
    alternative_attempt_policy_refs=(),allow_incomplete_submission=True)
policy=replace(policy,catalogue_digest=evidence_catalogue_digest(policy))
with Session(engine) as session:
    context,pool=service._pool(get_m2_engine(),owner,aid,51)
    assert len(pool['questions'])==24
    assert {q['candidate_id'] for q in pool['questions']}=={r['question_id'] for r in proposal['questions']}
    base=service.assemble(session,get_m2_engine(),actor_id=owner,assessment_id=aid,expected_revision=51)
    design=bind_ready_set_policy(transition_design_from_dict(base['bundle']['design']),context,policy)
    authority=TransitionTestAuthority(transition_digest(design),design.configuration_id,51,
        'Owner-approved exact-policy preparation verification; no persisted respondent answers')
    def run(answers):return execute_test_transitions(design,authority=authority,
        configuration_id=design.configuration_id,revision=51,answers=tuple(answers))
    pair=sorted(m.question_id for m in mappings if m.requirement_id=='O02.SOCIAL_CATEGORY_PREFERENCE')
    first,alternative=pair
    scenarios={}
    for label,codes in [('substantive',('OTHER_BEVERAGES',)),('no_preference',('NO_PREFERENCE',)),('refusal',())]:
        result=run([RecordedTransitionAnswer(first,codes,'PREPARATION-'+label)])
        scenarios[label]={'codes':codes,'alternative_eligibility':result['eligibility'][alternative],
            'next_question_id':result['next_question_id'],'evidence':[e for e in result['evidence']
                if e['requirement_id']=='O02.SOCIAL_CATEGORY_PREFERENCE']}
    scenarios['unanswered']={'alternative_eligibility':run([])['eligibility'][alternative]}
    assert scenarios['substantive']['alternative_eligibility']=='EVIDENCE_ALREADY_RESOLVED'
    assert scenarios['no_preference']['alternative_eligibility']=='ALTERNATIVE_ATTEMPT_NOT_AUTHORIZED'
    assert scenarios['refusal']['alternative_eligibility']=='ALTERNATIVE_ATTEMPT_NOT_AUTHORIZED'
    answers=[];sequence=[];trace=[]
    while True:
        result=run(answers)
        assert result==run(tuple(reversed(answers)))
        trace.append(result)
        if result['next_question_id'] is None:break
        qid=result['next_question_id'];sequence.append(qid)
        code=next(m.substantive_codes[0] for m in mappings if m.question_id==qid)
        answers.append(RecordedTransitionAnswer(qid,(code,),'PREPARATION-'+str(len(answers))))
        assert len(sequence)<=24
    assert len(sequence)==23 and alternative not in sequence
    assert result['status']=='EVIDENCE_INSUFFICIENT' and result['can_submit'] is True
    revised=run([a for a in answers if a.question_id!=first])
    assert revised['eligibility'][alternative]=='ELIGIBLE'
    prepared=service.prepare_execution_policy(session,get_m2_engine(),actor_id=owner,
        assessment_id=aid,expected_revision=51,policy=asdict(policy),terminal_policies=[],
        receipt='Owner approved A-D bounded synthetic mappings; exact policy awaits adoption and test publication.')
    session.commit()
result_bundle={'scope':'Exact current-policy deterministic preparation checks; no customer sessions or EE-01 evidence created',
    'alternative_questions':pair,'scenarios':scenarios,'sequence':sequence,'trace':trace,
    'final_status':result['status'],'can_submit':result['can_submit'],
    'deterministic_answer_order_replay':True,'proof_removed_alternative_eligible':revised['eligibility'][alternative]}
for name,value in [('EXACT_EGD_POLICY.json',asdict(policy)),('EXACT_EGD_ADOPTION_MANIFEST.json',prepared),
                   ('EXACT_POLICY_PREPARATION_CHECKS.json',result_bundle)]:
    (out/name).write_text(json.dumps(value,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
print(json.dumps({'prepared_event_id':prepared['draft_event_id'],'manifest_sha256':prepared['manifest_sha256'],
    'question_count':len(rules),'requirements':len(reqs),'sequence_count':len(sequence),
    'final_status':result['status'],'scenarios':scenarios,'adopted':False,'published':False},default=str))
