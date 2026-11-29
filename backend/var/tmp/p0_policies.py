import psycopg2, psycopg2.extras
env={}
for line in open('var/e2e/pg18/app_pg18.env',encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); env[k.strip()]=v.strip()
c=psycopg2.connect(env['DATABASE_URL'].replace('postgresql+psycopg2://','postgresql://'))
cur=c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("""
 select schemaname, tablename, policyname, permissive, roles::text, cmd, qual
 from pg_policies
 where schemaname in ('public','project1_ai')
   and tablename in ('cq_manifest_releases','cq_question_assignments','m2_business_contexts',
                     'm2_bdj_objective_admissions','m2_qg_active_question','ee01_measurement_snapshots',
                     'explanation_results','bdj_results')
 order by schemaname, tablename, policyname""")
print('=== RLS POLICIES ===')
last=None
for r in cur.fetchall():
    k=(r['schemaname'],r['tablename'])
    if k!=last: last=k; print(f"\n  {k[0]}.{k[1]}")
    print(f"    {r['policyname']:34} {r['cmd']:6} roles={r['roles'][:40]}")
    print(f"      USING: {str(r['qual'])[:150]}")
c.rollback(); c.close()
