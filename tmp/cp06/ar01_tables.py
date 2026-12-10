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
    t=[r[0] for r in c.execute(text("""select table_name from information_schema.tables
        where table_schema='public' and (table_name like '%adaptive%' or table_name like '%routing%'
        or table_name like '%ar_%' or table_name like '%egd%') order by 1"""))]
    for x in t: print(x)
