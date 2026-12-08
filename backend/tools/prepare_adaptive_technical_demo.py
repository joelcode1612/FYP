"""Owner-authorized deterministic technical fixture. No cloud or Kota edits.

Uses the existing operator fixture-registration pattern, release builder and
synthetic runtime. Never marks deterministic content LIVE QG or fieldable.
"""
import json
from copy import deepcopy
from dataclasses import asdict, replace
from uuid import UUID, uuid5, NAMESPACE_URL
from adaptive_delivery_preflight import ROOT, OWNER, ASSESSMENT
from sitewise.domain.customer_questionnaire import digest
from sitewise.project1.routing_design_engine import (
    AnswerCondition as C, TransitionQuestion as Q, QuestionTransition as E,
    TransitionTerminal as T, ReadySetTransitionDesign, ReadySetPolicy,
    EvidenceRequirement as R, EvidenceMapping as M, ReadyQuestionRule as I,
    AuthorizedTerminalPolicy, TransitionTestAuthority, RecordedTransitionAnswer,
    evidence_catalogue_digest, transition_digest, validate_transition_design,
    execute_test_transitions,
)

OUT = ROOT / 'backend/reports/adaptive_technical_demo_20261206/v2'
RUN = uuid5(NAMESPACE_URL, 'sitewise:adaptive-technical-demo:20261206:v2')
AID = uuid5(RUN, 'separate-technical-assessment')
CID = uuid5(RUN, 'campaign')
RECEIPT = 'Owner 2026-12-06: separate deterministic technical demo; reviewed wording/mappings; nonhuman synthetic execution only; no cloud or Kota changes.'
IDS = {k: 'v7:' + str(uuid5(RUN, k)) for k in ('qualification', 'channel', 'app', 'counter', 'scope', 'detail')}
DEFINITIONS = [
    ('qualification', 'In the past 30 days, have you personally collected a food or drink order for takeaway?',
     [('YES','Yes'), ('NO','No'), ('REFUSED','Prefer not to answer')], ('YES','NO'),
     'Self-reported recent takeaway-collection experience; qualification only.'),
    ('channel', 'Thinking only about your most recent takeaway collection in the past 30 days, how did you place that order?',
     [('APP','Through an app or website before collection'), ('COUNTER','In person at the counter'), ('OTHER','Another way'), ('REFUSED','Prefer not to answer')], ('APP','COUNTER','OTHER'),
     'Ordering channel for one recalled collection; OTHER is substantive, not missing.'),
    ('app', 'For that most recent order placed through an app or website, how easy or difficult was placing the order?',
     [('EASY','Easy'), ('NEUTRAL','Neither easy nor difficult'), ('DIFFICULT','Difficult'), ('REFUSED','Prefer not to answer')], ('EASY','NEUTRAL','DIFFICULT'),
     'Perceived online ordering ease for the recalled event; applies only to APP.'),
    ('counter', 'For that most recent order placed in person, how easy or difficult was placing the order at the counter?',
     [('EASY','Easy'), ('NEUTRAL','Neither easy nor difficult'), ('DIFFICULT','Difficult'), ('REFUSED','Prefer not to answer')], ('EASY','NEUTRAL','DIFFICULT'),
     'Perceived in-person ordering ease for the recalled event; applies only to COUNTER. Not pooled with app ease.'),
    ('scope', 'The core questions are complete. Would you like to answer one optional question about improving takeaway collection?',
     [('SHORT','Finish after the core questions'), ('FULL','Answer the optional question'), ('REFUSED','Prefer not to answer')], ('SHORT','FULL'),
     'Choice of optional feedback scope; no demand or preference inference.'),
    ('detail', 'For that most recent takeaway collection, which one change would have helped you most?',
     [('WAIT','A shorter wait at collection'), ('STATUS','Clearer order-ready information'), ('LOCATION','A clearer collection point'), ('NONE','No change needed'), ('OTHER','Another change'), ('REFUSED','Prefer not to answer')], ('WAIT','STATUS','LOCATION','NONE','OTHER'),
     'Optional exploratory collection improvement; NONE and OTHER are substantive. May be omitted only by explicit short-route policy.'),
]


def prepare():
    OUT.mkdir(parents=True, exist_ok=True)
    original = json.loads((ROOT/'backend/reports/cp_report05_20261205/CURRENT_DEVELOPMENT_PUBLICATION_RECEIPT.json').read_text())
    template = original['manifest']['questions'][0]
    conditions = {
        'qualification': (), 'channel': (C(IDS['qualification'],'EQ','YES'),),
        'app': (C(IDS['channel'],'EQ','APP'),), 'counter': (C(IDS['channel'],'EQ','COUNTER'),),
        'scope': (C(IDS['qualification'],'EQ','YES'),), 'detail': (C(IDS['qualification'],'EQ','YES'),),
    }
    questions=[]; nodes=[]; reqs=[]; mappings=[]; rules=[]
    for index,(key,stem,options,substantive,construct) in enumerate(DEFINITIONS):
        qid=IDS[key];codes=[c for c,_ in options];optional=key=='detail'
        spec={'contract_version':'P1-QG-FIXED-OPTION-1.0','response_format':'SINGLE_CHOICE',
              'min_selections':1,'max_selections':1,'exclusive_codes':[], 'construct':construct,
              'population':'Technical synthetic respondents; recent collectors for research items',
              'interpretation':construct,'limitations':'Technical demonstration only; synthetic data are not customer findings.',
              'reference_period':'Most recent takeaway collection in the past 30 days',
              'options':[{'code':c,'label':label,'order':i,'value':None,'lower':None,'upper':None,
                          'lower_inclusive':True,'upper_inclusive':True} for i,(c,label) in enumerate(options)]}
        ruleset={'construct':construct,'population':spec['population'],'interpretation':construct,
                 'reference_period':spec['reference_period'],'denominator_codes':list(substantive),
                 'non_substantive_codes':['REFUSED']}
        validation={'id':qid,'type':'nominal_single','codes':codes,'measurement_rules':ruleset,
                    'measurement_specification':spec,'question_purpose':'EXPLORATION',
                    'question_obligation':'OPTIONAL' if optional else 'REQUIRED',
                    'exclusive_codes':[], 'substantive_codes':list(substantive),
                    'min_selections':1,'max_selections':1,
                    'option_to_state_map':{c:'REFUSED' if c=='REFUSED' else 'ANSWERED_SUBSTANTIVE' for c in codes}}
        from sitewise.domain.customer_questionnaire import classify_answer
        for code in codes:
            assert classify_answer(validation,code,{})[0]==('REFUSED' if code=='REFUSED' else 'ANSWERED_SUBSTANTIVE')
        item=deepcopy(template)
        for field in ('candidate_id','objective_admission_id','semantic_basis','review_decision','measurement_version'):
            item.pop(field,None)
        item.update(id=qid,source='DETERMINISTIC_TECHNICAL_FIXTURE',type='nominal_single',codes=codes,
                    validation=validation,measurement_specification=spec,wording={'EN':stem},
                    labels={'EN':dict(options)},required_for_answer=not optional,
                    required_for_presentation=True,dependencies=[],stimulus_dependencies=[],feature_ids=[],
                    gate_token='ADOPTED_TRANSITION_DESIGN',objective_id='TECH.'+key.upper(),
                    measurement_id='TECH.'+key.upper(),question_purpose='EXPLORATION')
        item['version']=digest(item);questions.append(item)
        nodes.append(Q(qid,tuple(codes),not optional,conditions[key],tuple(substantive)))
        reqid='TECH.'+key.upper()
        reqs.append(R(reqid,construct,spec['population'],not optional,conditions[key],
                      evidence_role='RESPONDENT_QUALIFICATION' if key=='qualification' else 'RESEARCH'))
        mappings.append(M(qid,reqid,tuple(substantive),RECEIPT))
        rules.append(I(qid,'EVIDENCE_ONLY' if optional else 'ASK_WHEN_APPLICABLE',index))
        assert set(codes)==set(substantive)|{'REFUSED'} and len(codes)==len(set(codes))
    dependencies=[(IDS['qualification'],IDS[k]) for k in IDS if k!='qualification']
    dependencies.extend((IDS['channel'],IDS[k]) for k in ('app','counter'))
    dependencies.extend((IDS[k],IDS['scope']) for k in ('channel','app','counter'))
    dependencies.append((IDS['scope'],IDS['detail']))
    p=ReadySetPolicy('egd-cs-policy/1','TECH-QUALIFY-CHANNEL-CORE/1','TECH-CORE-SUFFICIENCY/1',
                     'TECH-TAKEAWAY-CATALOGUE','1','pending',RECEIPT,tuple(reqs),tuple(mappings),tuple(rules),
                     tuple(dependencies),'ORDINAL_ASCENDING',evidence_completion_policy_id='TECH-SHORT/1',
                     allow_supplementary_omission=True)
    p=replace(p,catalogue_digest=evidence_catalogue_digest(p))
    terminals=(T('normal','NORMAL_COMPLETE','All applicable collection obligations complete'),
               T('screen','SCREEN_OUT','No recalled collection in the qualification window','TECH-SCREEN/1'),
               T('early','EARLY_COMPLETE','Core evidence sufficient; optional detail explicitly declined','TECH-SHORT/1'))
    design=ReadySetTransitionDesign('TECH-TAKEAWAY/1',1,IDS['qualification'],tuple(nodes),
             tuple(E(n.question_id,nodes[i+1].question_id if i+1<len(nodes) else 'normal') for i,n in enumerate(nodes)),
             terminals,ready_set_policy=p)
    policies=(AuthorizedTerminalPolicy('TECH-SCREEN/1','SCREEN_OUT',(C(IDS['qualification'],'EQ','NO'),)),
              AuthorizedTerminalPolicy('TECH-SHORT/1','EARLY_COMPLETE',(C(IDS['scope'],'EQ','SHORT'),)))
    validate_transition_design(design)
    authority=TransitionTestAuthority(transition_digest(design),design.configuration_id,1,RECEIPT,policies)
    def run(values):
        return execute_test_transitions(design,authority=authority,configuration_id=design.configuration_id,revision=1,
            answers=tuple(RecordedTransitionAnswer(IDS[k],(v,),k+'-preparation') for k,v in values))
    checks={
        'start':run([]), 'branch':run([('qualification','YES'),('channel','APP')]),
        'skip':run([('qualification','YES'),('channel','OTHER')]),
        'early':run([('qualification','YES'),('channel','APP'),('app','EASY'),('scope','SHORT')]),
        'normal':run([('qualification','YES'),('channel','COUNTER'),('counter','DIFFICULT'),('scope','FULL'),('detail','WAIT')]),
        'screen':run([('qualification','NO')]),
        'insufficient':run([('qualification','YES'),('channel','OTHER'),('scope','REFUSED'),('detail','NONE')]),
    }
    assert checks['branch']['next_question_id']==IDS['app']
    assert checks['skip']['eligibility'][IDS['app']]=='INAPPLICABLE'
    for name,status in [('early','EARLY_COMPLETE'),('normal','NORMAL_COMPLETE'),('screen','SCREEN_OUT'),('insufficient','EVIDENCE_INSUFFICIENT')]:
        assert checks[name]['status']==status,(name,checks[name])
    result={'run_id':str(RUN),'assessment_id':str(AID),'campaign_id':str(CID),'owner_user_id':str(OWNER),
            'receipt':RECEIPT,'questions':questions,'design':asdict(design),'design_digest':transition_digest(design),
            'terminal_policies':[asdict(x) for x in policies], 'preparation_checks':checks,
            'classification':'TEST_ONLY / NOT_FIELD_DATA','cloud_requests':0,'review_status':'DETERMINISTIC_WORDING_AND_MAPPING_REVIEW_PASSED',
            'adopted':False,'published':False}
    (OUT/'REVIEWED_INSTRUMENT_AND_POLICY.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result


if __name__=='__main__':
    result=prepare()
    print(json.dumps({'questions':len(result['questions']),'review':result['review_status'],
                      'checks':{k:v['status'] for k,v in result['preparation_checks'].items()},
                      'adopted':False,'published':False}))
