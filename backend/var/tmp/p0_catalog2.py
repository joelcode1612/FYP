import psycopg2, psycopg2.extras
env={}
for line in open('var/e2e/pg18/app_pg18.env',encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); env[k.strip()]=v.strip()
dsn=env['DATABASE_URL'].replace('postgresql+psycopg2://','postgresql://')
c=psycopg2.connect(dsn); cur=c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

PATS=['candidate','qg','publication','readback','category_cell','source_unit','manifest','compose','item']
where=' OR '.join([f"c.relname ILIKE '%{p}%'" for p in PATS])
cur.execute(f"""
 select n.nspname schema, c.relname name, c.relkind,
        c.relrowsecurity rls, c.relforcerowsecurity force_rls,
        (select count(*) from pg_attribute a where a.attrelid=c.oid and a.attnum>0 and not a.attisdropped) ncols
 from pg_class c join pg_namespace n on n.oid=c.relnamespace
 where c.relkind in ('r','v','m','p') and n.nspname in ('public','project1_ai','fyp','project1','sitewise_app')
   and ({where}) order by 1,2""")
print('=== CANDIDATE / PUBLICATION / ITEM RELATIONS ===')
for r in cur.fetchall():
    f=('RLS ' if r['rls'] else '')+('FORCE' if r['force_rls'] else '')
    print(f"  {r['schema']:13} {r['name']:46} cols={r['ncols']:3} {f}")

print('\n=== PHYSICAL ROW COUNTS (pg_stat_user_tables, RLS-independent) ===')
names=[('public','m2_business_contexts'),('public','m2_business_context_builds'),
       ('project1_ai','bdj_results'),('project1_ai','bdj_result_findings'),
       ('public','m2_bdj_objective_admissions'),('public','m2_bdj_objective_decisions'),
       ('public','m2_bdj_objective_proposals'),('public','cq_manifest_releases'),
       ('public','cq_question_assignments'),('public','cq_campaigns'),
       ('public','ee01_measurement_snapshots'),('public','ee01_report_readbacks'),
       ('project1_ai','explanation_results'),('project1_ai','explanation_result_validations'),
       ('public','m2_qg_active_question'),('public','m2_measurement_specs'),
       ('public','m2_confirmation_snapshots'),('fyp','ai_explanations'),('public','ai_explanation'),
       ('public','verification_audit')]
for s,t in names:
    cur.execute("""select n_live_tup from pg_stat_user_tables
                   where schemaname=%s and relname=%s""",(s,t))
    row=cur.fetchone()
    print(f"  {s}.{t:40} n_live_tup={row['n_live_tup'] if row else 'NO STATS'}")

print('\n=== project1 schema contents ===')
cur.execute("""select c.relname, c.relkind from pg_class c join pg_namespace n on n.oid=c.relnamespace
               where n.nspname='project1' and c.relkind in ('r','v','m') order by 1""")
for r in cur.fetchall(): print('  ', r['relname'], r['relkind'])
c.rollback(); c.close()
