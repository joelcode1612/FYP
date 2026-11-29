import re
from pathlib import Path
from sqlalchemy import create_engine, text
BACKEND = Path(__file__).resolve().parents[2]
env = (BACKEND/'.env').read_text(encoding='utf-8', errors='replace')
m = re.search(r'^DATABASE_URL=(.*)$', env, re.M)
pw = re.match(r'^[^:]+://[^:]+:([^@]+)@', m.group(1).strip()).group(1)
eng = create_engine(f'postgresql+psycopg2://postgres:{pw}@127.0.0.1:5433/project1_workflow_tests',
                    hide_parameters=True)
out=[]
with eng.connect() as c:
    out.append('superuser=%s' % c.execute(text(
        "select rolsuper, rolbypassrls from pg_roles where rolname=current_user")).fetchone())
    for r in c.execute(text("""
        select relname, relrowsecurity, relforcerowsecurity
        from pg_class c join pg_namespace n on n.oid=c.relnamespace
        where n.nspname='public' and c.relname in
        ('m2_instrument_versions','m2_qg_consent_grants','m2_assessments','m2_bdj_evaluations')
        order by 1""")):
        out.append(f'{r[0]:28} rls={r[1]} force={r[2]}')
(BACKEND/'var/qg/rlscheck.out').write_text('\n'.join(out), encoding='utf-8')
