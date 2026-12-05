"""Offline compatibility only: hypothetical approvals never enter the database."""
from contextlib import contextmanager
from types import SimpleNamespace
import json
import pytest
from sitewise.services import legacy_qg_generation as legacy
from sitewise.services import qg_v7_generation
from sitewise.project1 import qg_v7_input as inputs,qg_v7_store
from sitewise.project1.objective_identity import permanent_definitions,additional_definitions
from sitewise.project1.qg_v7 import Offer
from sitewise.project1.prompts import PROMPTS
from sitewise.project1.qg_fixed_options import CompactFixedOptionCandidate,validate_fixed_candidate
from test_legacy_qg_individual import raw
from test_qg_contract_v2 import facts

CATALOGUE={**permanent_definitions(),**additional_definitions()}

@pytest.fixture
def assembly(monkeypatch):
    details={'exact':True,'product':'Bread','portion':'1 piece','price':'RM5',
        'fulfil':'Takeaway','charges':'All charges included',
        'products':['Bread and pastries'],'services':['Delivery','Takeaway'],
        'features':['Advance ordering','Quick collection'],'occasion':'Social visit'}
    p={'assessment_id':'OFFLINE-ONLY','context_version':'BCB-RESTORED-V3/1',
        'restored_v3':{'fixed':{'F2':'Café','F3':'Students','F4':'Below RM10'},
            'adaptive':{'A5':'Public transport'},'details':details,
            'property':{'id':'OFFLINE-SITE','address':'Alma','state':'Penang'}},
        'source_references':{'answer_revisions':[{'item_key':'V3_DETAILS',
            'answer_revision_id':'OFFLINE-DETAILS','value':details}]},
        'measurement_readiness':[{'id':oid,'ready':True,'relevant':True} for oid in CATALOGUE]}
    # Match the frozen input envelope emitted by restored_v3_context.build,
    # rather than testing only its display projection.
    p['restored_v3_inputs']={'details':details,
        'property':p['restored_v3']['property']}
    context={'packet':p,'assessment_id':'OFFLINE-ONLY','confirmation_id':'OFFLINE-CONFIRMATION',
        'revision':1,'context_id':'OFFLINE-CONTEXT','context_packet_hash':'0'*64,
        'instrument':{'id':'OFFLINE-INSTRUMENT','version_tag':'OFFLINE-VERSION'}}
    fixed,_=inputs.objectives_for(packet=p,offer=inputs.offer_from_packet(p)[0],admissions={},decisions=[])
    additions,_=inputs._append_restored_additional([],packet=p,justifications={
        oid:{'decision_id':'OFFLINE-NOT-PERSISTED-'+oid,'finding_key':'OFFLINE',
             'objective_catalogue_version':'OFFLINE'} for oid in additional_definitions()})
    # Hypothetical future authorizations solely exercise existing generic code.
    # This does not release AO04–AO07 backlog policies in the real application.
    additions=[o.model_copy(update={'separately_authorized':True}) for o in additions]
    @contextmanager
    def connection():yield object()
    engine=SimpleNamespace(connect=connection)
    monkeypatch.setattr(legacy,'load_confirmed_context',lambda *a,**kw:context)
    monkeypatch.setattr(qg_v7_generation,'_bind',lambda *a:None)
    monkeypatch.setattr(qg_v7_generation,'_authority',lambda *a,**kw:{
        'registry_authority_id':'1'*64,'decision_id':'OFFLINE-NOT-PERSISTED',
        'objective_kind':'ADDITIONAL_ASSESSMENT_OBJECTIVE'})
    monkeypatch.setattr(inputs,'_restored_justifications',lambda *a,**kw:{})
    monkeypatch.setattr(inputs,'build_input',lambda *a,**kw:(SimpleNamespace(objectives=fixed+additions),{}))
    monkeypatch.setattr(qg_v7_store,'read',lambda *a,**kw:{'runs':[],'questions':[]})
    return engine,p

@pytest.mark.parametrize('oid',list(CATALOGUE))
def test_all_13_use_actual_individual_assembly_planner_and_prompt(assembly,oid):
    engine,p=assembly
    requests,held=legacy.prepare_requests(engine,actor_id='OFFLINE-OWNER',
        assessment_id='OFFLINE-ONLY',objective_ids=[oid],quantity=3,
        request_purposes={oid:['VALIDATION']*3})
    assert len(requests)==3 and not held
    for source,provenance,info in requests:
        assert source.policy.selected_objective_ids==[oid]
        assert source.facts.objective_id==oid
        assert info['objective_id']==oid
        if oid.startswith('AO'):
            assert source.payload['objective_definition']['registry']['catalogue']['id']==oid
            assert source.payload['objective_definition']['registry']['construct']==CATALOGUE[oid]['definition']
        messages=PROMPTS[legacy.PROMPT_KEY].messages(source.payload,CompactFixedOptionCandidate.model_json_schema())
        serialized=json.dumps(messages,ensure_ascii=False)
        assert oid in serialized and 'objective_coverage' not in source.payload
        assert source.payload['individual_request']['maximum_questions']==1

@pytest.mark.parametrize('oid',list(CATALOGUE))
def test_all_13_legacy_validator_and_question_projection_preserve_identity(oid):
    # Structural validator probe, not scientific validation of this generic item.
    f=facts().model_copy(update={'objective_id':oid,'objective_text':CATALOGUE[oid]['definition']})
    candidate=validate_fixed_candidate(raw(),f,supported_formats=frozenset({
        'SINGLE_CHOICE','BINARY_CHOICE','ORDERED_SCALE','NUMERIC_RANGE_OPTIONS','MULTIPLE_CHOICE'}),
        approved_population=None,period_required=False,population_basis='PROPOSED_NOT_CONFIRMED')
    source=SimpleNamespace(facts=f,policy=SimpleNamespace(selected_objective_ids=[oid]),
        question_purpose='VALIDATION',payload={'individual_request':{}},objectives=[])
    question=legacy.project_candidate(candidate,source,key='TMP_OFFLINE_'+oid)
    assert question.objective_id==oid
    assert question.measurement_rules.denominator_codes==['ACCEPTABLE','NOT_ACCEPTABLE']
    assert question.question_purpose=='VALIDATION'
    from sitewise.project1.routing_design_context import build_confirmed_pool_context
    context=build_confirmed_pool_context({'contract':'sitewise-confirmed-question-pool/1',
        'assessment_id':'OFFLINE-ONLY','assessment_revision':1,'confirmation_id':'OFFLINE-CONFIRMATION',
        'context_packet_hash':'0'*64,'questions':[{'candidate_id':'v7:11111111-1111-4111-8111-111111111111',
            'accepted_for_questionnaire':True,'selection_confirmed':True,
            'objective_id':oid,'v7_question':question.model_dump(by_alias=True)}]})
    assert context.questions[0].objective_ids==(oid,)
    if oid.startswith('AO'):
        assert context.additional_objectives[0].objective_id==oid
    assert context.has_objective(oid)

def test_mixed_13_objective_plan_stays_within_explicit_call_ceiling(assembly):
    engine,_=assembly
    requests,held=legacy.prepare_requests(engine,actor_id='OFFLINE-OWNER',assessment_id='OFFLINE-ONLY',
        objective_ids=list(CATALOGUE),quantity=20)
    assert len(requests)==20 and not held
    assert {i['objective_id'] for _,_,i in requests}==set(CATALOGUE)

def test_optional_exact_offer_absence_holds_validation_only(assembly):
    engine,p=assembly;p['restored_v3']['details']['exact']=False
    requests,held=legacy.prepare_requests(engine,actor_id='OFFLINE-OWNER',assessment_id='OFFLINE-ONLY',
        objective_ids=['O03'],quantity=2,request_purposes={'O03':['VALIDATION','EXPLORATION']})
    assert len(requests)==1 and requests[0][2]['purpose']=='EXPLORATION'
    assert held[0]['reason']=='MISSING_EXACT_OFFER_TERMS'

@pytest.mark.parametrize('oid',['AO04','AO05','AO06','AO07'])
def test_additional_identity_and_readiness_require_owner_approval(oid):
    packet={'measurement_readiness':[{'id':oid,'ready':True,'relevant':True}]}
    additions,_=inputs._append_restored_additional([],packet=packet,justifications={})
    assert additions==[]
    # Current catalogue approvals admit an objective; execution consent/schema
    # authority remains a separate check exercised below.
    additions,_=inputs._append_restored_additional([],packet=packet,
        justifications={oid:{'decision_id':'OFFLINE-ONLY','finding_key':'OFFLINE'}})
    assert additions[0].eligible()
    assert additions[0].decision_ref=='decision:OFFLINE-ONLY'

@pytest.mark.parametrize('oid',list(additional_definitions()))
def test_current_consent_schema_failure_is_reported_for_each_additional_id(oid):
    from sitewise.services.qg_v7_execution import objective_execution_blockers
    class Result:
        def mappings(self):return self
        def all(self):return [
            {'conname':'m2_qg_v7_execution_consents_objective_id_check',
             'definition':"CHECK(objective_id IN ('O01','O02','O03','O04','O05','O06'))"},
            {'conname':'m2_qg_authorizations_authority_present',
             'definition':"CHECK(objective_kind='MANDATORY_REGISTRY_OBJECTIVE')"}]
        def scalar(self):return 'NO'
    class Connection:
        def execute(self,*args,**kw):return Result()
    assert objective_execution_blockers(Connection(),oid)==[
        'QG_ADDITIONAL_EXECUTION_CONSENT_SCHEMA_UNSUPPORTED',
        'QG_ADDITIONAL_EXECUTION_AUTHORITY_SCHEMA_UNSUPPORTED']
