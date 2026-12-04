"""Read-only catalogue evidence. No consent, migrations or provider calls."""
import json
from pathlib import Path
from sqlalchemy import text
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / '.env')
from sitewise.db.m2_session import get_m2_engine
from sitewise.services.qg_v7_generation import _bind

OUT = Path('var/cp_qg_13b')
OUT.mkdir(exist_ok=True)
TABLES = ['m2_qg_v7_execution_consents', 'm2_qg_authorizations',
          'm2_restored_v3_justification_decisions']
engine = get_m2_engine()
with engine.connect() as c:
    c.execute(text('SET TRANSACTION READ ONLY'))
    _bind(c, '32ef694a-69b0-4863-a77f-b9cf6c056b56')
    evidence = {'target': dict(c.execute(text('select current_database() as database, inet_server_port() as port, current_user as role')).mappings().one())}
    for table in TABLES:
        params = {'t': table, 'q': 'public.' + table}
        evidence[table] = {}
        for key, query in {
            'columns': "select column_name,data_type,is_nullable,column_default from information_schema.columns where table_schema='public' and table_name=:t order by ordinal_position",
            'constraints': 'select conname,pg_get_constraintdef(oid) as definition from pg_constraint where conrelid=to_regclass(:q) or confrelid=to_regclass(:q)',
            'policies': "select * from pg_policies where schemaname='public' and tablename=:t",
            'grants': "select grantee,privilege_type from information_schema.role_table_grants where table_schema='public' and table_name=:t",
            'triggers': 'select tgname,pg_get_triggerdef(oid) as definition,pg_get_functiondef(tgfoid) as function from pg_trigger where tgrelid=to_regclass(:q) and not tgisinternal',
            'rls': 'select relrowsecurity,relforcerowsecurity,relacl::text from pg_class where oid=to_regclass(:q)',
        }.items():
            evidence[table][key] = [dict(r) for r in c.execute(text(query), params).mappings()]
    evidence['approvals'] = [dict(r) for r in c.execute(text("select * from public.m2_restored_v3_justification_decisions where assessment_id='15ad0136-6b51-4ce7-aeb8-762f7db41119' order by decided_at")).mappings()]
(OUT / 'deployed_schema.json').write_text(json.dumps(evidence, default=str, indent=2), encoding='utf-8')
print(json.dumps(evidence, default=str, indent=2))
