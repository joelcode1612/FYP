from copy import deepcopy
from dataclasses import replace
import hashlib
import pytest
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.routing_design_contract import (DesignContext,DesignQuestion,FactSpec,
    BoundResponseSchema,confirmed_code_facts,inspect_candidate,validate_design_candidate)
from sitewise.project1.routing_design_context import build_confirmed_pool_context
from sitewise.project1.routing_design_prompt import (build_prompt,pool_instruction,
    HISTORICAL_POOL_PROMPT_VERSION,POOL_PROMPT_VERSION)
from sitewise.project1.routing_design_engine import compile_confirmed_pool_design,TransitionRefused

A='v7:00000000-0000-4000-8000-000000000001'
B='v7:00000000-0000-4000-8000-000000000002'

def ctx():
    items=[]
    for q in (A,B):
        items.append({'candidate_id':q,'accepted_for_questionnaire':True,'selection_confirmed':True,
            'objective_id':'O01','v7_question':{'response_format':'SINGLE_CHOICE','stem':'Independent technical item',
             'options':[{'code':'YES','label':'Yes'},{'code':'NO','label':'No'}],
             'measurement_rules':{'construct':'Technical construct'},'question_purpose':'VALIDATION',
             'obligation':'OPTIONAL','min_selections':1,'max_selections':1}})
    return build_confirmed_pool_context({'contract':'sitewise-confirmed-question-pool/1',
        'questions':items,'assessment_id':'test','confirmation_id':'test','assessment_revision':1,'context_packet_hash':'test'})

def proposal(c):
    fact=next(f for f,s in confirmed_code_facts(c).items() if s.question_id==A)
    return {'candidate_id':'IC01-PROPOSE','design_title':'Conditional technical item','related_objectives':['O01'],
        'related_questions':[B],'research_contribution':'Technical dependency evaluation',
        'research_limitation':'No population finding','cause_conditions':[{'fact':fact,'operator':'IS_TRUE','values':[],
            'source_ref':'GOVERNED:'+fact}],'logical_operator':'ALL','declared_dependencies':[A],
        'routing_effects':[{'question_id':B,'effect':'ADMIT'}],'source_references':['GOVERNED:'+fact],
        'measurement_implications':'Conditional technical measurement','scientific_uncertainties':'Not scientifically adopted'}

def independent(q=A):
    return {'candidate_id':'IC01-INDEPENDENT-'+q[-1], 'abstention_code':'INDEPENDENT_QUESTION',
        'abstention_reason':'No necessary dependency identified.','related_questions':[q],'related_objectives':['O01']}

def test_every_advertised_option_fact_validates_and_compiles():
    c=ctx();schema=BoundResponseSchema(c).model_json_schema();assert len(confirmed_code_facts(c))==4
    conditions=next(d['properties'] for d in schema['$defs'].values() if 'fact' in d.get('properties',{}))
    assert conditions['operator']['const']=='IS_TRUE';assert conditions['values']['maxItems']==0
    assert conditions['fact']['enum']==sorted(confirmed_code_facts(c))
    assert not any('_ANSWERED' in f for f in conditions['fact']['enum'])
    for fid,spec in confirmed_code_facts(c).items():
        parent=spec.question_id;target=B if parent==A else A
        p=proposal(c);p['cause_conditions'][0].update(fact=fid,source_ref='GOVERNED:'+fid)
        p['related_questions']=[target];p['declared_dependencies']=[parent];p['routing_effects'][0]['question_id']=target
        candidates=[validate_design_candidate(independent(parent),c),validate_design_candidate(p,c)]
        design=compile_confirmed_pool_design(c,candidates,revision=1)
        assert len(design.questions)==2

@pytest.mark.parametrize('op',['EQ','NE','IN','NOT_IN','IS_FALSE'])
def test_unsupported_operator_rejected_by_bound_parser_and_validator(op):
    c=ctx();p=proposal(c);p['cause_conditions'][0]['operator']=op
    with pytest.raises(WorkflowHeld,match='AR_CONDITION_NOT_COMPILABLE'):
        BoundResponseSchema(c).model_validate({'proposals':[p],'abstentions':[]})
    assert any(d['code']=='AR_CONDITION_NOT_COMPILABLE' for d in inspect_candidate(p,c)['defects'])

@pytest.mark.parametrize('change',['ANY','WITHHOLD','ANSWERED','FAKE_CODE','VALUES','MULTI_TARGET'])
def test_unsupported_shape_cannot_reach_adoption_validation(change):
    c=ctx();p=proposal(c)
    if change=='ANY':p['logical_operator']='ANY'
    elif change=='WITHHOLD':p['routing_effects'][0]['effect']='WITHHOLD'
    elif change=='ANSWERED':p['cause_conditions'][0]['fact']=next(f for f in c.facts if f.endswith('_ANSWERED'))
    elif change=='FAKE_CODE':p['cause_conditions'][0]['fact']=p['cause_conditions'][0]['fact'][:-1]+'999'
    elif change=='VALUES':p['cause_conditions'][0]['values']=['YES']
    else:p['routing_effects'].append({'question_id':A,'effect':'ADMIT'})
    with pytest.raises(WorkflowHeld,match='AR_CONDITION_NOT_COMPILABLE'):validate_design_candidate(p,c)

def test_prompt_only_advertises_executable_condition_facts():
    c=ctx();p=build_prompt(c)
    assert p['prompt_version']==POOL_PROMPT_VERSION=='AR-LT-PROMPT-4-POOL-2'
    assert set(p['context']['facts'])==set(confirmed_code_facts(c))
    assert p['context']['condition_fact_ids']==sorted(confirmed_code_facts(c))
    assert 'values []' in p['messages'][1]['content']

def test_historical_prompt_instruction_and_registration_remain_exact():
    from sitewise.project1.prompts import PROMPTS
    old=pool_instruction(HISTORICAL_POOL_PROMPT_VERSION)
    # Runtime prompt hashes use LF text; the saved PowerShell snapshot has CRLF.
    assert hashlib.sha256(old.encode()).hexdigest()=='96155b612a214868fd40a024fc05c30b78984908f9fe7e43e872254372c6418e'
    assert PROMPTS['ROUTING_DESIGN_POOL_V1'].version==HISTORICAL_POOL_PROMPT_VERSION
    c=ctx();p=build_prompt(c,pool_prompt_version=HISTORICAL_POOL_PROMPT_VERSION)
    assert 'condition_fact_ids' not in p['context']
    assert any(f.endswith('_ANSWERED') for f in p['context']['facts'])

def test_independent_dispositions_and_no_option_facts_remain_supported():
    c=ctx();c=replace(c,facts={})
    bound=BoundResponseSchema(c);assert bound.model_json_schema()['properties']['proposals']['maxItems']==0
    result=bound.model_validate({'proposals':[],'abstentions':[independent(A),independent(B)]})
    candidates=[validate_design_candidate(a.model_dump(),c) for a in result.abstentions]
    design=compile_confirmed_pool_design(c,candidates,revision=1)
    assert len(design.questions)==2 and all(not q.applicability for q in design.questions)

def test_compiler_still_refuses_unsupported_manually_constructed_candidate():
    from sitewise.project1.routing_design_contract import ProposeCandidate
    c=ctx();p=proposal(c);p['cause_conditions'][0]['operator']='IS_FALSE'
    with pytest.raises(TransitionRefused,match='AR_CONDITION_NOT_COMPILABLE'):
        compile_confirmed_pool_design(c,[validate_design_candidate(independent(),c),ProposeCandidate.model_validate(p)],revision=1)
