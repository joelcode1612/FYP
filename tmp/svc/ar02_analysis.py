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
    dec=c.execute(text("""select question_row_id,action,expected_option_codes,recorded_at
        from public.m2_qg_v7_pool_decisions where assessment_id=:a order by recorded_at"""),{'a':aid}).mappings().all()
    print(f'pool decisions: {len(dec)}')
    filled=0
    for d in dec:
        codes=d['expected_option_codes']
        if isinstance(codes,str): codes=json.loads(codes)
        n=len(codes or [])
        if n: filled+=1
        print(f"  {str(d['question_row_id'])[:8]} {d['action']} codes={n}")
    print('decisions with expected codes:',filled)
    qs=c.execute(text("""select question_row_id,objective_id,question_json
        from public.m2_qg_v7_questions where assessment_id=:a order by objective_id,created_at"""),{'a':aid}).mappings().all()
    out=[]
    for r in qs:
        q=json.loads(r['question_json']) if isinstance(r['question_json'],str) else r['question_json']
        out.append({'id':str(r['question_row_id']),'objective':r['objective_id'],
            'stem':(q.get('stem') or '').strip(),
            'purpose':q.get('question_purpose'),'format':q.get('response_format'),
            'codes':[o.get('code') for o in (q.get('options') or [])],
            'applicability':q.get('applicability') or [],
            'limitations':q.get('limitations') or [],
            'obligation':q.get('obligation'),
            'measurement_purpose':q.get('measurement_purpose'),
            'source_refs':[s for s in (q.get('source_refs') or []) if s.startswith('objective:')],
        })
    Path('tmp/svc/ar02_questions.json').write_text(json.dumps(out,indent=1),encoding='utf-8')
    print('\nquestions extracted:',len(out))
    for o in out:
        print(f"\n{o['objective']} {o['id'][:8]} {o['purpose']} {o['format']} obligation={o['obligation']}")
        print('  applicability:',json.dumps(o['applicability'])[:120])
        print('  limitations  :',json.dumps(o['limitations'])[:200])
