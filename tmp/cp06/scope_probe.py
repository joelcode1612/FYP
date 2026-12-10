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
    cols=[r[0] for r in c.execute(text("""select column_name from information_schema.columns
        where table_schema='public' and table_name='m2_qg_v7_execution_consents'
        order by ordinal_position"""))]
    print('COLUMNS:',cols)
    rows=c.execute(text("""select * from public.m2_qg_v7_execution_consents
         where assessment_id=:a order by granted_at desc nulls last limit 4"""),{'a':aid}).mappings().all()
    for r in rows:
        d=dict(r); blk=d.pop('consent_block',None)
        print(json.dumps({k:(str(v) if v is not None else None) for k,v in d.items()},indent=1))
        if isinstance(blk,dict):
            print('  block keys:',sorted(blk)[:24])
            ra=blk.get('recovery_acknowledgement')
            print('  recovery_acknowledgement:',json.dumps(ra)[:300] if ra else None)
