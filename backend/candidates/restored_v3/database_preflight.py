"""Read-only target verification. Never prints connection secrets."""
import json
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sitewise.core.config import settings

def target():
    url=make_url(settings.database_url)
    if url.database!='project1_pg18_migrated_tests' or url.port!=5544:
        raise RuntimeError('Configured database does not match owner-authorized target.')
    return url

if __name__=='__main__':
    with create_engine(target(),hide_parameters=True).connect() as conn:
        identity=dict(conn.execute(text('SELECT current_database() AS database, inet_server_port() AS port, current_user AS principal, version() AS version, pg_database_size(current_database()) AS bytes')).mappings().one())
        assert identity['database']=='project1_pg18_migrated_tests' and identity['port']==5544
        relations=conn.execute(text("SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,r.rolname AS owner FROM pg_class c JOIN pg_roles r ON r.oid=c.relowner JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relname IN ('m2_assessments','m2_confirmation_snapshots','m2_business_contexts','m2_bdj_objective_decisions','m2_restored_v3_justification_decisions')")).mappings().all()
        constraints=conn.execute(text("SELECT conrelid::regclass::text AS table_name,conname,pg_get_constraintdef(oid) AS definition FROM pg_constraint WHERE conrelid IN ('public.m2_assessments'::regclass,'public.m2_confirmation_snapshots'::regclass) AND contype IN ('p','u','f')")).mappings().all()
        counts={name:conn.execute(text('SELECT count(*) FROM public.'+name)).scalar_one() for name in ['m2_bdj_objective_proposals','m2_bdj_objective_decisions']}
        print(json.dumps({'identity':identity,'relations':[dict(r) for r in relations],'constraints':[dict(r) for r in constraints],'historical_counts':counts},indent=2))
