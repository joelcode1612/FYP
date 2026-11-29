import psycopg2, psycopg2.extras, json
env = {}
for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); env[k.strip()]=v.strip()
dsn = env['DATABASE_URL'].replace('postgresql+psycopg2://','postgresql://')
c=psycopg2.connect(dsn); cur=c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("""select column_name,data_type from information_schema.columns
               where table_schema='public' and table_name='assessments' order by ordinal_position""")
print('assessments columns:', [r['column_name'] for r in cur.fetchall()])
cur.execute("select id, payload from public.assessments")
for r in cur.fetchall():
    p = r['payload'] if isinstance(r['payload'], dict) else json.loads(r['payload'] or '{}')
    m2 = (p.get('m2_confirmation') or {}).get('m2_assessment_id')
    if m2:
        print('marketplace', r['id'], '-> m2', m2)
c.rollback(); c.close()
