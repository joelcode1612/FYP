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
    rows=c.execute(text("""select question_row_id,objective_id,state,assessment_revision,
             confirmation_id,question_sha256,question_json,decision_note,created_at
             from public.m2_qg_v7_questions where assessment_id=:a
             order by objective_id"""),{'a':aid}).mappings().all()
    out=[]
    for r in rows:
        q=r['question_json']
        if isinstance(q,str): q=json.loads(q)
        codes=[o.get('code') for o in (q.get('options') or [])]
        out.append({'id':str(r['question_row_id']),'objective':r['objective_id'],
                    'state':r['state'],'revision':r['assessment_revision'],
                    'confirmation':str(r['confirmation_id']),
                    'sha':r['question_sha256'][:12],
                    'text':(q.get('text') or '')[:90],
                    'option_codes':codes,'n_options':len(codes)})
    Path('tmp/cp06/ar01_pool.json').write_text(json.dumps(out,indent=1),encoding='utf-8')
    print('questions:',len(out))
    for o in out:
        print(f"{o['objective']} {o['id'][:8]} rev{o['revision']} {o['state']:9} opts={o['n_options']} {o['option_codes']}")
        print('    ',o['text'])
    print('revisions:',sorted({o['revision'] for o in out}))
    print('confirmations:',sorted({o['confirmation'] for o in out}))
