"""Apply only the owner's authorized additive DDL after verified backup.

All SQL checks, including temporary decision inserts, are in the DDL transaction.
Any failure rolls the entire transaction back. No historical row is changed.
"""
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from database_preflight import target

ROOT=Path(__file__).parent
BACKUP=Path(r'C:\Users\HP\Documents\SiteWise_Design_Deliverables\database_backups\20261201T053240Z')
backup=json.loads((BACKUP/'BACKUP_VERIFICATION.json').read_text())
assert hashlib.sha256(Path(backup['archive']).read_bytes()).hexdigest()==backup['sha256']
assert backup['full_archive_decode']=='PASS'
ddl=(ROOT/'DECISIONS_MIGRATION_REVIEW.sql').read_text()
assert ddl.count('BEGIN;')==1 and ddl.rstrip().endswith('ROLLBACK;')
ddl=ddl.replace('BEGIN;','',1).rsplit('ROLLBACK;',1)[0]
engine=create_engine(target(),hide_parameters=True)
checks=[]
with engine.begin() as c:
    assert c.execute(text('SELECT inet_server_port()')).scalar_one()==5544
    assert c.execute(text("SELECT to_regclass('public.m2_restored_v3_justification_decisions')")).scalar_one() is None
    old={n:c.execute(text('SELECT count(*) FROM public.'+n)).scalar_one() for n in ['m2_bdj_objective_proposals','m2_bdj_objective_decisions']}
    c.execute(text("SET LOCAL lock_timeout='3s'"));c.execute(text("SET LOCAL statement_timeout='30s'"))
    c.exec_driver_sql(ddl)
    constraints=c.execute(text("SELECT contype,pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid='public.m2_restored_v3_justification_decisions'::regclass")).mappings().all()
    assert sum(r['contype']=='p' for r in constraints)==1
    assert sum(r['contype']=='f' for r in constraints)==3
    assert sum(r['contype']=='u' for r in constraints)==1
    checks.append('Primary, owner-confirmation composite foreign key and unique decision constraints PASS')
    fixture=c.execute(text('SELECT a.id,a.owner_user_id,a.revision,c.id AS confirmation_id FROM public.m2_assessments a JOIN public.m2_confirmation_snapshots c ON c.assessment_id=a.id AND c.assessment_revision=a.revision WHERE a.confirmed_revision=a.revision LIMIT 1')).mappings().one()
    test=c.begin_nested()
    c.execute(text('SET LOCAL ROLE p1_m2_runtime'))
    c.execute(text("SELECT set_config('project1.actor_id',:actor,true)"),{'actor':str(fixture['owner_user_id'])})
    params={'id':uuid4(),'aid':fixture['id'],'cid':fixture['confirmation_id'],'rev':fixture['revision'],'actor':fixture['owner_user_id']}
    insert=text("INSERT INTO public.m2_restored_v3_justification_decisions(decision_id,assessment_id,confirmation_id,assessment_revision,finding_key,rules_source_sha256,justification_sha256,context_packet_hash,decision,decided_by) VALUES(:id,:aid,:cid,:rev,'SYNTHETIC_SQL',repeat('a',64),repeat('b',64),repeat('c',64),'APPROVED',:actor)")
    c.execute(insert,params)
    for label,sql,values in [
      ('duplicate/refused',insert,dict(params,id=uuid4())),
      ('stale revision/refused',insert,dict(params,id=uuid4(),rev=params['rev']+1)),
      ('cross-owner/refused',insert,dict(params,id=uuid4(),actor=uuid4()))]:
        sp=c.begin_nested()
        try:
            c.execute(sql,values)
        except DBAPIError:
            sp.rollback();checks.append(label+' PASS')
        else:
            sp.rollback();raise AssertionError(label)
    c.execute(text("SELECT set_config('project1.actor_id',:actor,true)"),{'actor':str(uuid4())})
    assert c.execute(text('SELECT count(*) FROM public.m2_restored_v3_justification_decisions')).scalar_one()==0
    checks.append('Cross-owner read hidden by runtime RLS PASS')
    test.rollback()  # Removes synthetic row and restores role; no historical modification.
    assert c.execute(text('SELECT count(*) FROM public.m2_restored_v3_justification_decisions')).scalar_one()==0
    assert old=={n:c.execute(text('SELECT count(*) FROM public.'+n)).scalar_one() for n in old}
    policies=[dict(r) for r in c.execute(text("SELECT policyname,qual,with_check FROM pg_policies WHERE tablename='m2_restored_v3_justification_decisions' AND schemaname='public'")).mappings()]
report={'status':'APPLIED_AND_DATABASE_CHECKED','database':'project1_pg18_migrated_tests','port':5544,'table':'public.m2_restored_v3_justification_decisions','backup':backup['archive'],'checks':checks,'constraints':[dict(r) for r in constraints],'policies':policies,'historical_counts_unchanged':old,'persisted_test_rows':0,'application_integration':'NOT_YET_VERIFIED'}
(ROOT/'MIGRATION_RESULTS.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
