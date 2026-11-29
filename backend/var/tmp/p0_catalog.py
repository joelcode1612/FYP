"""Discover reporting sources from PostgreSQL catalogs. Read-only."""
import psycopg2, psycopg2.extras

env = {}
for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); env[k.strip()]=v.strip()

dsn = env['DATABASE_URL'].replace('postgresql+psycopg2://','postgresql://')
c = psycopg2.connect(dsn); cur = c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

cur.execute("select nspname from pg_namespace where nspname not like 'pg_%' and nspname<>'information_schema' order by 1")
print('=== SCHEMAS ===')
print('  ', [r['nspname'] for r in cur.fetchall()])

PATTERNS = ['bcb','business_context','business_description','bdj','objective','question',
            'composition','manifest','release','campaign','snapshot','measurement',
            'explanation','report','audit','consent','respondent','session','answer']
where = ' OR '.join([f"c.relname ILIKE '%{p}%'" for p in PATTERNS])
cur.execute(f"""
  select n.nspname as schema, c.relname as name,
         case c.relkind when 'r' then 'table' when 'v' then 'view'
                        when 'm' then 'matview' when 'p' then 'partitioned' else c.relkind::text end as kind,
         c.relrowsecurity as rls, c.relforcerowsecurity as force_rls,
         pg_get_userbyid(c.relowner) as owner,
         (select count(*) from pg_attribute a where a.attrelid=c.oid and a.attnum>0 and not a.attisdropped) as ncols
  from pg_class c join pg_namespace n on n.oid=c.relnamespace
  where c.relkind in ('r','v','m','p') and n.nspname in ('public','project1_ai','fyp','project1')
    and ({where})
  order by n.nspname, c.relname
""")
rows = cur.fetchall()
print(f'\n=== MATCHING RELATIONS ({len(rows)}) ===')
cur_schema = None
for r in rows:
    if r['schema'] != cur_schema:
        cur_schema = r['schema']; print(f'\n  [{cur_schema}]')
    flags = []
    if r['rls']: flags.append('RLS')
    if r['force_rls']: flags.append('FORCE')
    print(f"    {r['name']:44} {r['kind']:9} cols={r['ncols']:3} {' '.join(flags):12} owner={r['owner']}")
c.rollback(); c.close()
