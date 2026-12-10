import sys,json
from pathlib import Path
sys.path.insert(0,str(Path('backend/src').resolve()))
from sqlalchemy import create_engine,text
env={}
for line in Path('backend/.env').read_text(encoding='utf-8').splitlines():
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,_,v=line.partition('='); env[k.strip()]=v.strip().strip('"').strip("'")
e=create_engine(env.get('DATABASE_URL') or env.get('M2_DATABASE_URL'))
aid='d50d75ee-b906-4a7b-affd-811d4b378ca3'
with e.connect() as c:
    r=c.execute(text("select * from public.m2_assessments where id=:a"),{'a':aid}).mappings().first()
    print('assessment:',{k:str(v) for k,v in dict(r).items()} if r else 'NOT FOUND')
    for tbl in ('public.m2_qg_v7_questions','public.m2_qg_v7_pool_decisions',
                'public.m2_qg_v7_execution_consents','public.m2_qg_v7_runs'):
        n=c.execute(text(f"select count(*) from {tbl} where assessment_id=:a"),{'a':aid}).scalar()
        print(f'{tbl:44} {n}')
    for tbl in ('project1.routing_design_candidates','project1.routing_design_rules'):
        n=c.execute(text(f"select count(*) from {tbl} where assessment_id=:a"),{'a':aid}).scalar()
        print(f'{tbl:44} {n}')
