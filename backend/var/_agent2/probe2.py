import json
import psycopg2
from pathlib import Path

env = {}
for line in Path('var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    env[k.strip()] = v.strip()
url = env['DATABASE_URL'].replace('postgresql+psycopg2://', 'postgresql://')
conn = psycopg2.connect(url); conn.autocommit = False
cur = conn.cursor()
owner = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
cur.execute("SELECT set_config('project1.actor_id', %s, false)", (owner,))

cur.execute("""SELECT measurement_id, measurement_version, objective_id, owner_user_id,
  status, construct, population, response_format, created_at
  FROM public.m2_measurement_specs ORDER BY created_at""")
print('MEASUREMENT_SPEC_ROWS')
for r in cur.fetchall():
    print(r)

cur.execute("SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname='m2_measurement_specs'")
print('RLS', cur.fetchall())

cur.execute("SELECT count(*) FROM public.m2_measurement_specs WHERE owner_user_id=%s", (owner,))
print('OWNED_SPEC_COUNT', cur.fetchone()[0])

# business contexts / packets
cur.execute("""SELECT assessment_id, count(*), max(created_at) FROM public.m2_business_contexts
  GROUP BY assessment_id ORDER BY assessment_id""")
print('\nBUSINESS_CONTEXTS')
for r in cur.fetchall():
    print(r)

conn.rollback(); conn.close()
