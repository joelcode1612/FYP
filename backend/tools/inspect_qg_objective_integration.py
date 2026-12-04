"""Read-only current database/API-handler evidence; never dispatch a provider."""
import runpy, json
from pathlib import Path
from uuid import UUID
from types import SimpleNamespace
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_environment_only')
from sqlalchemy import text
from fastapi import Response
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.qg_v7_input import build_input,load_confirmed_context,offer_from_packet,_current_justification_hashes
from sitewise.project1.qg_v7_store import _bind
from sitewise.api.v1.qg_v7_generation import objectives
from sitewise.services import legacy_qg_generation as legacy
from sitewise.db.m2_session import m2_session_for
owner=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
aid=UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119')
engine=get_m2_engine()
out=Path('var/cp_qg_objective_20261204');out.mkdir(exist_ok=True)
with engine.connect() as c:
    _bind(c,owner)
    target=dict(c.execute(text('select current_database() as database, inet_server_port() as port')).mappings().one())
    constraints=[dict(r) for r in c.execute(text("select conname,pg_get_constraintdef(oid) as definition from pg_constraint where conrelid='public.m2_qg_v7_questions'::regclass and contype='c'")).mappings()]
    authority_constraints=[dict(r) for r in c.execute(text("""
        select conrelid::regclass::text as table_name,conname,pg_get_constraintdef(oid) as definition
        from pg_constraint where conrelid in ('public.m2_qg_v7_execution_consents'::regclass,
        'public.m2_qg_authorizations'::regclass,'public.m2_bdj_objective_admissions'::regclass)
        and contype='c'
    """)).mappings()]
    consent_columns=[dict(r) for r in c.execute(text("""select column_name,is_nullable,data_type
        from information_schema.columns where table_schema='public'
        and table_name='m2_qg_v7_execution_consents'
        and column_name in ('objective_id','registry_authority_id')""")).mappings()]
    records={}
    for table in ('m2_bdj_objective_proposals','m2_bdj_objective_admissions','m2_restored_v3_justification_decisions'):
        records[table]=[dict(r) for r in c.execute(text('select * from public.'+table+' where assessment_id=:a'),{'a':str(aid)}).mappings()]
    counts={table:c.execute(text('select count(*) from public.'+table+' where assessment_id=:a'),{'a':str(aid)}).scalar() for table in ('m2_qg_v7_questions','m2_qg_v7_runs')}
    from sitewise.services.objective_resolution import resolve
    stage3=resolve(c.connection.cursor(),assessment_id=aid,actor_id=owner)
ctx=load_confirmed_context(engine,actor_id=owner,assessment_id=aid)
source,provenance=build_input(engine,actor_id=owner,assessment_id=aid,bank='customer')
api=objectives(aid,UUID(ctx['confirmation_id']),UUID(ctx['context_id']),SimpleNamespace(user_id=owner),engine,Response())
requests,held=legacy.prepare_requests(engine,actor_id=owner,assessment_id=aid,objective_ids=['O01','O02'],quantity=11)
offer,refs,_=offer_from_packet(ctx['packet'])
result={'verification_scope':'Owner-bound database read and actual route-handler evaluation; not browser/authenticated HTTP acceptance',
    'target':target,'revision':ctx['revision'],'counts':counts,'records':records,'storage_constraints':constraints,
    'authority_constraints':authority_constraints,
    'consent_identity_columns':consent_columns,
    'canonical_objectives_response':api,'stage3_resolution':stage3,
    'current_justification_hashes':_current_justification_hashes(ctx['packet']),
    'plan':{'requested':11,'prepared':len(requests),'held':held,'requests':[i for _,_,i in requests]},
    'o03':{'registry':next(o.model_dump(by_alias=True) for o in source.objectives if o.objective_id=='O03'),
        'details':ctx['packet'].get('restored_v3',{}).get('details'),
        'offer':offer.model_dump(),'source_refs':refs,'missing':offer.missing()}}
from sitewise.services.restored_v3_review import RestoredV3Review
with m2_session_for(owner) as session:
    review=RestoredV3Review(session).read(aid,owner)
    result['stage3_ao03_readback']=[r for r in review['findings'] if r.get('map')=='AO03']
(out/'DATABASE_AND_API_READBACK.json').write_text(json.dumps(result,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
from sitewise.services.qg_v7_execution import prepare
preview=prepare(engine,actor_id=owner,assessment_id=aid,objective_ids=['O01','O02'],quantity=11)
(out/'READ_ONLY_EXECUTION_PREVIEW.json').write_text(json.dumps(preview,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
print(json.dumps({'target':target,'revision':ctx['revision'],'counts':counts,'objectives':[{k:o[k] for k in ('objective_id','name','approved','authorized','eligible','validation_ready','exploration_ready')} for o in api['objectives']],
    'plan_count':len(requests),'held':held,'o03_missing':offer.missing(),'storage_constraints':constraints},default=str))
