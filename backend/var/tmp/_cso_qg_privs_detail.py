"""Read-only: role search_path, schema CREATE, granular privileges, true counts."""
import sys
sys.path.insert(0, '.')
from scripts.principal_counts import connect

c = connect('superuser')
cur = c.cursor()
roles = ['sitewise_e2e','p1_ee01_runtime','p1_m2_runtime','p1ai_engine','p1_cq_publisher','p1ai_runtime']

print('=== SEARCH_PATH PER ROLE (SET ROLE from superuser, read-only) ===')
for r in roles:
    cur.execute('SET ROLE ' + r)
    cur.execute("SELECT current_user, current_setting('search_path')")
    print(r, '->', cur.fetchone())
    cur.execute('RESET ROLE')

print('\n=== SCHEMA PRIVILEGES ===')
cur.execute("""
SELECT n.nspname,
       has_schema_privilege('sitewise_e2e', n.oid,'USAGE'), has_schema_privilege('sitewise_e2e', n.oid,'CREATE'),
       has_schema_privilege('p1_m2_runtime', n.oid,'USAGE'), has_schema_privilege('p1_m2_runtime', n.oid,'CREATE'),
       has_schema_privilege('p1ai_engine', n.oid,'USAGE'), has_schema_privilege('p1ai_engine', n.oid,'CREATE'),
       has_schema_privilege('p1ai_runtime', n.oid,'USAGE'), has_schema_privilege('p1ai_runtime', n.oid,'CREATE'),
       has_schema_privilege('p1_ee01_runtime', n.oid,'USAGE'), has_schema_privilege('p1_ee01_runtime', n.oid,'CREATE'),
       has_schema_privilege('p1_cq_publisher', n.oid,'USAGE'), has_schema_privilege('p1_cq_publisher', n.oid,'CREATE')
FROM pg_namespace n WHERE n.nspname IN ('public','project1_ai','cp12','project1') ORDER BY n.nspname
""")
for row in cur.fetchall():
    print(row)

print('\n=== GRANULAR TABLE PRIVILEGES (key tables) ===')
tables = ['public.m2_qg_candidates','public.m2_qg_authorizations','public.m2_qg_consent_grants',
          'public.m2_qg_consent_consumptions','public.m2_bdj_objective_proposals',
          'public.m2_bdj_objective_decisions','public.m2_assessments',
          'project1_ai.runs','project1_ai.attempts','project1_ai.qg_dispatch_outcomes',
          'project1_ai.qg_explanation_audit','project1_ai.qg_explanation_audit_events']
for t in tables:
    print('--', t)
    for r in roles:
        cur.execute("""
        SELECT has_table_privilege(%s,%s,'SELECT'), has_table_privilege(%s,%s,'INSERT'),
               has_table_privilege(%s,%s,'UPDATE'), has_table_privilege(%s,%s,'DELETE')
        """, (r,t,r,t,r,t,r,t))
        row = cur.fetchone()
        flags = ''.join(k if v else '-' for k,v in zip('SIUD', row))
        if flags != '----':
            print(f'   {r:20s} {flags}')

print('\n=== TRUE COUNTS AS SUPERUSER (postgres, bypassrls) ===')
for t in tables:
    cur.execute('SELECT count(*) FROM ' + t)
    print(f'{t:50s} {cur.fetchone()[0]}')

c.close()
