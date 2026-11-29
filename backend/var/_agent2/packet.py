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
    for aid in ('1ec3e873-265d-4c45-a4ed-1a121bfd66c5',):
        r = conn.execute(text("SELECT packet_json FROM public.m2_business_contexts WHERE assessment_id=:a ORDER BY created_at DESC LIMIT 1"), {'a': aid}).fetchone()
        p = r[0]
        print('PACKET KEYS', list(p.keys())[:20])
        for ans in p.get('m2_answers', []):
            if ans.get('item_key') in ('M2V2-09','M2V2-10','M2V2-11','M2V2-18','M2V2-19','M2V2-01'):
                print(ans.get('item_key'), ans.get('answer_state'), json.dumps(ans.get('value'))[:160])
    conn.rollback()
