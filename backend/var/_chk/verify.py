import sys
sys.path.insert(0, 'src')
from pathlib import Path
env = {}
for line in Path('var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if line and not line.startswith('#') and '=' in line:
        k, v = line.split('=', 1)
        env[k.strip()] = v.strip().strip('"').strip("'")
import psycopg2
dsn = env['DATABASE_URL'].replace('postgresql+psycopg2://', 'postgresql://')
c = psycopg2.connect(dsn); cur = c.cursor()
cur.execute("SELECT user_id FROM public.users WHERE user_id::text LIKE '32ef694a%'")
uid = cur.fetchone()[0]
print('--- measurement_specs WITHOUT actor binding (my earlier query) ---')
cur.execute("SELECT count(*) FROM public.m2_measurement_specs")
print('  count =', cur.fetchone()[0])
print('--- WITH actor binding ---')
cur.execute("SELECT set_config('project1.actor_id', %s, false)", (str(uid),))
cur.execute("SELECT count(*) FROM public.m2_measurement_specs")
print('  count =', cur.fetchone()[0])
cur.execute("""SELECT measurement_id, measurement_version, objective_id, construct,
                      status, owner_user_id
                 FROM public.m2_measurement_specs""")
for r in cur.fetchall():
    print('  ', r[0], '|', r[1], '|', r[2], '|', r[3][:34], '|', r[4], '|', str(r[5])[:8])
c.close()
