import psycopg2, psycopg2.extras
env={}
for line in open('var/e2e/pg18/app_pg18.env',encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); env[k.strip()]=v.strip()
def conn(key):
    return psycopg2.connect(env[key].replace('postgresql+psycopg2://','postgresql://'))

TARGETS=[('public','m2_business_contexts','DATABASE_URL'),
         ('public','m2_business_context_builds','DATABASE_URL'),
         ('project1_ai','bdj_results','PROJECT1_RUNTIME_DATABASE_URL'),
         ('public','m2_bdj_objective_admissions','DATABASE_URL'),
         ('public','m2_bdj_objective_proposals','DATABASE_URL'),
         ('public','cq_manifest_releases','DATABASE_URL'),
         ('public','cq_question_assignments','DATABASE_URL'),
         ('public','m2_qg_active_question','DATABASE_URL'),
         ('public','ee01_measurement_snapshots','EE01_DATABASE_URL'),
         ('public','ee01_report_readbacks','EE01_DATABASE_URL'),
         ('project1_ai','explanation_results','PROJECT1_RUNTIME_DATABASE_URL')]

for schema, table, key in TARGETS:
    c=conn(key); cur=c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute("""select column_name, data_type, is_nullable from information_schema.columns
                   where table_schema=%s and table_name=%s order by ordinal_position""",(schema,table))
    cols=cur.fetchall()
    print(f'\n=== {schema}.{table}  ({len(cols)} cols) via {key} ===')
    print('   ', ', '.join(f"{x['column_name']}:{x['data_type'].replace('character varying','varchar').replace('timestamp with time zone','timestamptz')}" for x in cols))
    # accurate count
    try:
        cur.execute("select set_config('project1.actor_id','32ef694a-69b0-4863-a77f-b9cf6c056b56', true)")
        cur.execute(f'select count(*) as n from {schema}.{table}')
        print('    count (actor-scoped):', cur.fetchone()['n'])
    except Exception as e:
        print('    count failed:', type(e).__name__, str(e)[:80])
        c.rollback()
        try:
            cur.execute(f'select count(*) as n from {schema}.{table}')
            print('    count (raw):', cur.fetchone()['n'])
        except Exception as e2:
            print('    raw count failed:', type(e2).__name__, str(e2)[:80])
    c.rollback(); c.close()
