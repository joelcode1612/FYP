"""Read-only catalog census of QG roles, grants and RLS. No writes."""
import sys
sys.path.insert(0, '.')
from scripts.principal_counts import connect

c = connect('superuser')
cur = c.cursor()

print('=== CURRENT PRINCIPAL ===')
cur.execute("SELECT current_user, current_database(), current_setting('server_version')")
print(cur.fetchone())

print('\n=== ROLES (all non-system roles) ===')
cur.execute("""
SELECT r.rolname, r.rolsuper, r.rolinherit, r.rolcreaterole, r.rolcreatedb,
       r.rolcanlogin, r.rolreplication, r.rolbypassrls, r.rolconnlimit
FROM pg_roles r
WHERE r.rolname NOT LIKE 'pg\_%' AND r.rolname <> 'postgres'
ORDER BY r.rolname
""")
for row in cur.fetchall():
    print(row)

print('\n=== KNOWN RUNTIME ROLES EXACT ATTRS ===')
for role in ['sitewise_e2e','p1_ee01_runtime','p1_m2_runtime','p1ai_engine','p1_cq_publisher','p1ai_runtime']:
    cur.execute("""
    SELECT r.rolname, r.rolcanlogin, r.rolsuper, r.rolbypassrls, r.rolcreaterole, r.rolcreatedb,
           r.rolconfig
    FROM pg_roles r WHERE r.rolname = %s
    """, (role,))
    row = cur.fetchone()
    print(role, '->', row if row else 'ABSENT')

print('\n=== ROLE MEMBERSHIPS (pg_auth_members) ===')
cur.execute("""
SELECT r.rolname AS member, g.rolname AS grants_role, a.rolname AS grantor, m.admin_option, m.inherit_option
FROM pg_auth_members m
JOIN pg_roles r ON r.oid = m.member
JOIN pg_roles g ON g.oid = m.roleid
JOIN pg_roles a ON a.oid = m.grantor
WHERE r.rolname NOT LIKE 'pg\_%' OR g.rolname NOT LIKE 'pg\_%'
ORDER BY r.rolname, g.rolname
""")
for row in cur.fetchall():
    print(row)

print('\n=== QG-RELATED TABLES + RLS ===')
cur.execute("""
SELECT n.nspname, c.relname, c.relkind, c.relrowsecurity, c.relforcerowsecurity,
       (SELECT count(*) FROM pg_policies p WHERE p.schemaname=n.nspname AND p.tablename=c.relname) AS npol
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE c.relkind IN ('r','p','v')
  AND n.nspname IN ('public','project1_ai')
  AND (c.relname ILIKE '%qg%' OR c.relname ILIKE '%objective%' OR c.relname ILIKE '%assessment%'
       OR c.relname ILIKE '%consent%' OR c.relname='runs' OR c.relname='attempts'
       OR c.relname ILIKE '%authorization%' OR c.relname ILIKE '%candidate%')
ORDER BY n.nspname, c.relname
""")
tables = cur.fetchall()
for row in tables:
    print(row)

print('\n=== POLICY DEFINITIONS ON QG TABLES ===')
cur.execute("""
SELECT schemaname, tablename, policyname, permissive, roles, cmd, qual, with_check
FROM pg_policies
WHERE schemaname IN ('public','project1_ai')
  AND (tablename ILIKE '%qg%' OR tablename ILIKE '%objective%' OR tablename ILIKE '%consent%')
ORDER BY schemaname, tablename, policyname
""")
for row in cur.fetchall():
    print(row)

print('\n=== TABLE PRIVILEGES FOR TARGET ROLES ON QG TABLES ===')
roles = ['sitewise_e2e','p1_ee01_runtime','p1_m2_runtime','p1ai_engine','p1_cq_publisher','p1ai_runtime']
for sch, tbl, kind, rls, force, npol in tables:
    if kind not in ('r','p'):
        continue
    qualified = f'{sch}.{tbl}'
    print(f'-- {qualified}  rls={rls} force={force} policies={npol}')
    for role in roles:
        cur.execute("""
        SELECT string_agg(privilege_type, ',' ORDER BY privilege_type)
        FROM information_schema.role_table_grants
        WHERE grantee=%s AND table_schema=%s AND table_name=%s
        """, (role, sch, tbl))
        priv = cur.fetchone()[0]
        print(f'   {role:20s} {priv or "-"}')

print('\n=== TRIGGERS ON QG TABLES ===')
cur.execute("""
SELECT event_object_schema, event_object_table, trigger_name, action_timing,
       event_manipulation, action_statement
FROM information_schema.triggers
WHERE event_object_schema IN ('public','project1_ai')
  AND (event_object_table ILIKE '%qg%' OR event_object_table ILIKE '%objective%'
       OR event_object_table ILIKE '%consent%')
ORDER BY event_object_schema, event_object_table, trigger_name
""")
for row in cur.fetchall():
    print(row)

c.close()
