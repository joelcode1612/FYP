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
from sqlalchemy import create_engine
from sitewise.project1 import objective_adapter as oa
eng = create_engine(env['M2_DATABASE_URL'])
raw = env['DATABASE_URL'].replace('postgresql+psycopg2://', 'postgresql://')
c = psycopg2.connect(raw); cur = c.cursor()
cur.execute("SELECT user_id FROM public.users WHERE user_id::text LIKE '32ef694a%'")
uid = cur.fetchone()[0]
cur.execute("SELECT set_config('project1.actor_id', %s, false)", (str(uid),))
cur.execute("""SELECT proposal_id, source_fingerprint FROM public.m2_bdj_objective_proposals
                WHERE proposal_id::text LIKE ANY(ARRAY['3bb74170%','ac827eef%','c6083655%','495044db%'])""")
fps = {str(r[0]): r[1] for r in cur.fetchall()}
c.close()
for pid, fp in fps.items():
    try:
        out = oa.admission_status(eng, pid, source_fingerprint=fp, actor_id=uid)
        print(f'{pid[:8]}:')
        for k in ('admission_state', 'admission_reason', 'pending_requirement'):
            print(f'   {k:22s} = {out.get(k)!r}')
    except Exception as exc:
        print(f'{pid[:8]}: ERROR {type(exc).__name__}: {str(exc)[:110]}')
