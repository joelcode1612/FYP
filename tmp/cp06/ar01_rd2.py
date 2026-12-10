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
with e.connect() as c:
    for tbl in ('routing_design_rules','routing_design_events'):
        cols=[r[0] for r in c.execute(text(f"""select column_name from information_schema.columns
            where table_schema='project1' and table_name='{tbl}' order by ordinal_position"""))]
        n=c.execute(text(f"select count(*) from project1.{tbl}")).scalar()
        print(f'project1.{tbl:26} total_rows={n}  cols={cols[:8]}')
