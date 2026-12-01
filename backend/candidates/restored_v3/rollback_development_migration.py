"""Owner-directed failure rollback. Refuses to remove any persisted receipt."""
import json
from pathlib import Path
from sqlalchemy import create_engine,text
from database_preflight import target

root=Path(__file__).parent
sql=(root/'ROLLBACK_EMPTY_TABLE.sql').read_text().replace('BEGIN;','',1).rsplit('COMMIT;',1)[0]
with create_engine(target(),hide_parameters=True).begin() as c:
    count=c.execute(text('SELECT count(*) FROM public.m2_restored_v3_justification_decisions')).scalar_one()
    assert count==0
    before={n:c.execute(text('SELECT count(*) FROM public.'+n)).scalar_one() for n in ['m2_bdj_objective_proposals','m2_bdj_objective_decisions']}
    c.execute(text("SET LOCAL lock_timeout='3s'"))
    c.exec_driver_sql(sql)
    assert c.execute(text("SELECT to_regclass('public.m2_restored_v3_justification_decisions')")).scalar_one() is None
    assert c.execute(text("SELECT to_regprocedure('public.m2_restored_v3_decisions_immutable()')")).scalar_one() is None
    after={n:c.execute(text('SELECT count(*) FROM public.'+n)).scalar_one() for n in before}
    assert before==after
report={'status':'ROLLED_BACK','reason':'Stage 3 UI regression verification failed; owner instructed stop and rollback.',
 'database':'project1_pg18_migrated_tests','port':5544,'removed_empty_table':'public.m2_restored_v3_justification_decisions',
 'removed_empty_table_rows':0,'removed_function':'public.m2_restored_v3_decisions_immutable()',
 'historical_counts_unchanged':after,'full_database_restore_performed':False,
 'explanation':'Only this empty additive table, its policies/constraints/trigger and its own trigger function were removed. Full restore was unnecessary and could overwrite unrelated work.'}
(root/'ROLLBACK_RESULTS.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
