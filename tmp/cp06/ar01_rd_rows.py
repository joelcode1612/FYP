import sys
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
    for tbl in ('routing_design_candidates','routing_design_events','routing_design_rules'):
        try:
            n=c.execute(text(f"select count(*) from project1.{tbl} where assessment_id=:a"),{'a':aid}).scalar()
            print(f'project1.{tbl:30} {n}')
        except Exception as ex:
            print(f'project1.{tbl:30} ERR {str(ex)[:90]}')
