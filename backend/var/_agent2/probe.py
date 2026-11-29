import os, json, re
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

conn = psycopg2.connect(url)
conn.autocommit = False
cur = conn.cursor()

cur.execute("SELECT user_id FROM public.users WHERE user_id::text LIKE '32ef694a%'")
owners = [str(r[0]) for r in cur.fetchall()]
print('OWNERS', owners)
owner = owners[0]
cur.execute("SELECT set_config('project1.actor_id', %s, false)", (owner,))
cur.execute("SELECT current_user, current_setting('project1.actor_id')")
print('ACTOR', cur.fetchone())

# 1. proposals
cur.execute("""SELECT proposal_id, assessment_id, recommendation_status, problem_type,
  problem, evidence_limitation, reason, source_refs, review_state, execution_mode,
  contract_version, prompt_version
  FROM public.m2_bdj_objective_proposals ORDER BY created_at""")
cols = [d[0] for d in cur.description]
rows = [dict(zip(cols, r)) for r in cur.fetchall()]
print('\nPROPOSAL_COUNT', len(rows))
for r in rows:
    print(json.dumps({
        'pid': str(r['proposal_id'])[:8],
        'aid': str(r['assessment_id'])[:8],
        'status': r['recommendation_status'],
        'ptype': r['problem_type'],
        'review': r['review_state'],
        'mode': r['execution_mode'],
        'contract': r['contract_version'],
        'prompt': r['prompt_version'],
        'lim_eq_reason': (r['evidence_limitation'] or '').strip() == (r['reason'] or '').strip() and bool(r['evidence_limitation']),
        'lim_null': r['evidence_limitation'] is None,
        'lim_text': (r['evidence_limitation'] or '')[:60],
        'refs': r['source_refs'],
    }, default=str))

# 2. measurement specs
cur.execute("SELECT count(*) FROM public.m2_measurement_specs")
print('\nMEASUREMENT_SPECS_COUNT', cur.fetchone()[0])

# 3. check constraints
cur.execute("""SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
  WHERE conrelid = 'public.m2_measurement_specs'::regclass""")
print('\nMEASUREMENT_SPECS_CONSTRAINTS')
for n, d in cur.fetchall():
    print(n, '=>', d)

# 4. item versions for intention items
cur.execute("""SELECT item_key, option_values FROM public.m2_item_versions
  WHERE item_key = ANY(%s) ORDER BY item_key""", (['M2V2-09','M2V2-10','M2V2-11','M2V2-18','M2V2-19'],))
print('\nITEM_VERSIONS')
for k, ov in cur.fetchall():
    print(k, json.dumps(ov)[:300] if ov else None)

conn.rollback()
conn.close()
