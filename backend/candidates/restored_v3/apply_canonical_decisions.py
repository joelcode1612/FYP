"""Apply reviewed additive storage with latest CP04 canonical bindings."""
import hashlib,json
from pathlib import Path
from sqlalchemy import create_engine,text
from database_preflight import target
root=Path(__file__).parent
backup=Path(r'C:\Users\HP\Documents\SiteWise_Design_Deliverables\database_backups\20261201T073215Z')
receipt=json.loads((backup/'BACKUP_VERIFICATION.json').read_text())
assert hashlib.sha256(Path(receipt['archive']).read_bytes()).hexdigest()==receipt['sha256']
assert receipt['full_archive_decode']=='PASS'
sql=(root/'STAGE3_CANONICAL_DECISIONS.sql').read_text().replace('BEGIN;','',1).rsplit('ROLLBACK;',1)[0]
with create_engine(target(),hide_parameters=True).begin() as c:
    assert c.execute(text("SELECT to_regclass('public.m2_restored_v3_justification_decisions')")).scalar_one() is None
    old={t:c.execute(text('SELECT count(*) FROM public.'+t)).scalar_one() for t in ['m2_bdj_objective_proposals','m2_bdj_objective_decisions']}
    c.execute(text("SET LOCAL lock_timeout='3s'"))
    c.exec_driver_sql(sql)
    constraints=[dict(r) for r in c.execute(text("SELECT contype,pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid='public.m2_restored_v3_justification_decisions'::regclass")).mappings()]
    assert sum(r['contype']=='p' for r in constraints)==1
    assert sum(r['contype']=='f' for r in constraints)==4
    rls=c.execute(text("SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid='public.m2_restored_v3_justification_decisions'::regclass")).one()
    assert rls==(True,True)
    assert old=={t:c.execute(text('SELECT count(*) FROM public.'+t)).scalar_one() for t in old}
result={'status':'APPLIED_CANONICAL_CP04','database':'project1_pg18_migrated_tests','port':5544,
    'table':'public.m2_restored_v3_justification_decisions','constraints':constraints,'forced_rls':True,
    'legacy_counts_unchanged':old,'backup':receipt['archive'],'positive_decision_persistence':'PENDING_ACTUAL_CONFIRMED_V3_ASSESSMENT'}
(root/'CANONICAL_MIGRATION_RESULTS.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result,indent=2))
