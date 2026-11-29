import json, sys
from pathlib import Path
sys.path.insert(0, 'src')
env = {}
for line in Path('var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k, v = line.split('=', 1); env[k.strip()] = v.strip()
from sqlalchemy import create_engine, text
engine = create_engine(env['DATABASE_URL'])
owner = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
with engine.connect() as conn:
    conn.execute(text("SELECT set_config('project1.actor_id', :o, false)"), {'o': owner})
    for aid in ('1ec3e873-265d-4c45-a4ed-1a121bfd66c5','df15adf3-be2c-4751-86aa-78fda663cf93','c3082df0-c748-424d-be3b-7ce0261b1566'):
        r = conn.execute(text("SELECT packet_json FROM public.m2_business_contexts WHERE assessment_id=:a ORDER BY created_at DESC LIMIT 1"), {'a': aid}).fetchone()
        p = r[0] if r else None
        print('=== AID', aid[:8], 'packet', bool(p))
        if not p: continue
        for ans in p.get('m2_answers', []):
            if ans.get('item_key') == 'M2V2-18':
                print('  M2V2-18 state=', ans.get('answer_state'), 'value=', json.dumps(ans.get('value')))
    conn.rollback()
