import sys
from collections import Counter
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
    cols=[r[0] for r in c.execute(text("""select column_name from information_schema.columns
        where table_schema='public' and table_name='m2_qg_v7_questions' order by ordinal_position"""))]
    print('COLS:',cols)
    rows=c.execute(text("select * from public.m2_qg_v7_questions where assessment_id=:a"),{'a':aid}).mappings().all()
    print('rows',len(rows))
    if rows: print('states',dict(Counter(r.get('state') for r in rows)))
