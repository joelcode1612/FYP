"""Reject incomplete or unbound persisted-case plans before execution."""
import importlib.util
from pathlib import Path
from uuid import uuid4
import pytest

spec=importlib.util.spec_from_file_location('delivery_journeys',
    Path(__file__).resolve().parents[1]/'tools/adaptive_integrated_journeys.py')
journeys=importlib.util.module_from_spec(spec)
spec.loader.exec_module(journeys)

def test_missing_behaviours_are_not_an_integrated_pass():
    with pytest.raises(ValueError,match='ALL_FIVE_BEHAVIOURS_REQUIRED'):
        journeys.validate_plan({'origin':'SYNTHETIC_TEST','real_reportable':False,
            'actor_id':str(uuid4()),'run_id':str(uuid4()),'release_id':str(uuid4()),
            'manifest_hash':'a'*64,'cases':[]})

def test_real_respondent_plan_cannot_enter_synthetic_driver():
    with pytest.raises(ValueError,match='SYNTHETIC_PROVENANCE_REQUIRED'):
        journeys.validate_plan({'origin':'CUSTOMER','real_reportable':True})


def plan_with_all_behaviours():
    return {'origin':'SYNTHETIC_TEST','real_reportable':False,
        'actor_id':str(uuid4()),'run_id':str(uuid4()),'release_id':str(uuid4()),
        'manifest_hash':'a'*64,'cases':[{'behaviour':name,'session_id':str(uuid4()),
            'steps':[{'operation':'read','expect':{'status':'ACTIVE'}}],
            'expected_final':{'status':'ACTIVE'},'expected_history_min':1}
            for name in sorted(journeys.BEHAVIOURS)]}


def test_duplicate_behaviour_cannot_masquerade_as_additional_independent_coverage():
    plan=plan_with_all_behaviours()
    case=dict(plan['cases'][0],session_id=str(uuid4()))
    plan['cases'].append(case)
    with pytest.raises(ValueError,match='ONE_INDEPENDENT_CASE_PER_BEHAVIOUR_REQUIRED'):
        journeys.validate_plan(plan)


def test_manifest_binding_requires_an_actual_hex_digest():
    plan=plan_with_all_behaviours();plan['manifest_hash']='x'*64
    with pytest.raises(ValueError,match='EXACT_MANIFEST_HASH_REQUIRED'):
        journeys.validate_plan(plan)


class DriverContractService:
    """Driver-only fake; never evidence of actual questionnaire acceptance."""
    def __init__(self,plan):self.plan=plan;self.question=0;self.bodies=[]
    def cases(self,*args):return {'cases':self.plan['cases']}
    def execute(self,actor,run,sid,operation,**body):
        self.bodies.append((operation,body))
        if operation=='history':return {'answers':[{'slot_id':'S1'}]}
        result={'contract_version':'cq-session/1','release_id':self.plan['release_id'],
            'manifest_hash':self.plan['manifest_hash'],'revision':1,'status':'ACTIVE',
            'next_slot_id':'S1','can_submit':False}
        if operation in ('present','rendered'):
            if operation=='present':self.question+=1
            result['presentation']={'display_id':'display-1','question_id':f'Q{self.question}'}
        return result


def test_actual_trace_counter_refuses_a_sixteenth_distinct_presentation():
    plan=plan_with_all_behaviours();plan['cases']=plan['cases'][:1]
    plan['cases'][0]['steps']=[{'operation':'present','expect':{'status':'ACTIVE'}}]*16
    with pytest.raises(AssertionError,match='MAXIMUM_15_DISTINCT_QUESTIONS_EXCEEDED'):
        journeys.execute(plan,DriverContractService(plan))


def test_render_ack_uses_the_current_display_and_keeps_owner_acceptance_separate():
    plan=plan_with_all_behaviours();plan['cases']=plan['cases'][:1]
    plan['cases'][0]['steps']=[{'operation':op,'expect':{'status':'ACTIVE'}}
        for op in ('present','rendered','pause','resume')]
    service=DriverContractService(plan)
    result=journeys.execute(plan,service)
    body=next(body for op,body in service.bodies if op=='rendered')
    assert body['display_id']=='display-1'
    assert body['manifest_hash']==plan['manifest_hash']
    assert result['owner_accepted'] is False
    assert result['cases'][0]['distinct_presented_questions']==1
