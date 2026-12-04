"""Existing interpreter + symbolic approved-unit fixtures; no DB or respondent writes."""
import runpy,json
from pathlib import Path
from dataclasses import replace
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
helpers=runpy.run_path('tests/project1/test_egd_ready_set.py',run_name='definitions_only')
design,policy,run,answer=(helpers[k] for k in ('design','policy','run','answer'))
R,M,I,C=(helpers[k] for k in ('R','M','I','C'))
out=Path('var/egd_24_pool_20261204/evidence_completeness');out.mkdir(exist_ok=True)
scenarios=[]
def collect(name,d,codes,expected):
    answers=[];trace=[]
    while True:
        state=run(d,tuple(answers));qid=state['next_question_id']
        trace.append(state)
        if not qid:break
        answers.append(answer(qid,codes.get(qid,'YES')))
        assert len(answers)<=len(d.questions)
    assert state['status']==expected
    scenarios.append({'scenario':name,'provenance':'SYMBOLIC_UNIT_FIXTURE_EXISTING_TRANSITION_INTERPRETER_NOT_ACTUAL_RELEASE',
        'answers':[{'question_id':a.question_id,'codes':a.codes} for a in answers],'decisions':trace,'outcome':state['status']})
collect('Substantive answers resolve every mandatory evidence target',design(2),{},'NORMAL_COMPLETE')
collect('Negative substantive preference is evidence, not screen-out',design(2),{'a':'NO'},'NORMAL_COMPLETE')
collect('Uncertainty resolves item attempt but not evidence',design(2),{'a':'UNSURE'},'EVIDENCE_INSUFFICIENT')
collect('Refusal is not substantive and does not create screen-out',design(2),{'a':'REFUSED'},'EVIDENCE_INSUFFICIENT')
d=design(2);p=d.ready_set_policy
d=policy(d,requirements=(*p.requirements,R('EXACT_OFFER','Exact-offer acceptability','test population',True,(), 'Required offer not supplied')))
collect('Unavailable mandatory stimulus, all actionable work exhausted',d,{},'EVIDENCE_INSUFFICIENT')
d=design(2,required=False);p=d.ready_set_policy
d=policy(d,requirements=p.requirements[:1],mappings=(M('a','R_a',('YES','NO'),'TEST-ONLY'),M('b','R_a',('YES','NO'),'TEST-ONLY')),
    question_rules=(I('a','EVIDENCE_ONLY',None),I('b','EVIDENCE_ONLY',None)),equivalence_approval_refs=(('R_a','TEST-ONLY-APPROVAL'),))
collect('Approved fixture alternative omitted after substantive evidence',d,{},'NORMAL_COMPLETE')
collect('Alternative not retried after refusal without extra authority',d,{'a':'REFUSED'},'EVIDENCE_INSUFFICIENT')
before=run(d,(answer('a','YES','old-event'),));after=run(d,(answer('a','UNSURE','new-event'),))
assert before['status']=='NORMAL_COMPLETE' and after['status']=='EVIDENCE_INSUFFICIENT'
assert after['eligibility']['b']=='ALTERNATIVE_ATTEMPT_NOT_AUTHORIZED'
scenarios.append({'scenario':'Answer revision reevaluates evidence; old proof cannot reappear',
    'provenance':'SYMBOLIC_UNIT_FIXTURE_NOT_PERSISTED','before':before,'after':after})
d=design(3);p=d.ready_set_policy
d=replace(d,questions=(d.questions[0],replace(d.questions[1],applicability=(C('a','CONTAINS','YES'),)),d.questions[2]))
d=policy(d,requirements=(p.requirements[0],replace(p.requirements[1],applicability=(C('a','CONTAINS','YES'),)),p.requirements[2]))
collect('Existing governed dependency fixture YES path a-b-c',d,{'a':'YES'},'NORMAL_COMPLETE')
collect('Same governed dependency fixture NO path a-c; b inapplicable',d,{'a':'NO'},'NORMAL_COMPLETE')
(out/'DETERMINISTIC_FIXTURE_DEMONSTRATIONS.json').write_text(json.dumps(scenarios,indent=2,default=str),encoding='utf-8')
print(json.dumps([{'scenario':r['scenario'],'outcome':r.get('outcome','REVISION_REEVALUATED'),
    'sequence':[a['question_id'] for a in r.get('answers',[])]} for r in scenarios]))
