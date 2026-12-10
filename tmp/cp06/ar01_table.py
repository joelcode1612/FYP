import json,sys
from pathlib import Path
sys.path.insert(0,str(Path('backend/src').resolve()))
from sqlalchemy import create_engine,text
env={}
for line in Path('backend/.env').read_text(encoding='utf-8').splitlines():
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,_,v=line.partition('='); env[k.strip()]=v.strip().strip('"').strip("'")
e=create_engine(env.get('DATABASE_URL') or env.get('M2_DATABASE_URL'))
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
with e.connect() as c:
    rows=c.execute(text("""select question_row_id,objective_id,state,question_sha256,question_json
             from public.m2_qg_v7_questions where assessment_id=:a order by objective_id,created_at"""),
             {'a':aid}).mappings().all()
out=[]
for r in rows:
    q=json.loads(r['question_json']) if isinstance(r['question_json'],str) else r['question_json']
    legacy=(q.get('legacy_candidate') or {}).get('routing') or {}
    out.append({'id':str(r['question_row_id'])[:8],'objective':r['objective_id'],
        'state':r['state'],'sha':r['question_sha256'],
        'stem':(q.get('stem') or '').strip(),
        'format':q.get('response_format'),'purpose':q.get('question_purpose'),
        'min':q.get('min_selections'),'max':q.get('max_selections'),
        'codes':[o.get('code') for o in (q.get('options') or [])],
        'legacy_routing':legacy})
Path('tmp/cp06/ar01_pool_full.json').write_text(json.dumps(out,indent=1),encoding='utf-8')
for o in out:
    print(f"\n{o['objective']}  {o['id']}  {o['state']}  {o['format']}  sel {o['min']}-{o['max']}  {o['purpose']}")
    print('  stem :',o['stem'][:150])
    print('  codes:',','.join(o['codes']))
    print('  legacy routing:',json.dumps(o['legacy_routing']))
