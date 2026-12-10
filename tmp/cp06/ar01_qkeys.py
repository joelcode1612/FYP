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
with e.connect() as c:
    r=c.execute(text("select question_json from public.m2_qg_v7_questions where assessment_id=:a limit 1"),{'a':'696d4b6c-f035-4c95-a2b4-d41aecdf5d40'}).scalar()
    q=json.loads(r) if isinstance(r,str) else r
    print('KEYS:',sorted(q))
    for k,v in q.items():
        if k!='options': print(f'  {k}: {str(v)[:120]}')
