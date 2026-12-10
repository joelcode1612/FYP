import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
h={'Authorization':f'Bearer {tok}'}
r=httpx.get(f'http://127.0.0.1:8090/api/v1/cq/publication/{aid}',headers=h,timeout=120)
print('publication preview ->',r.status_code)
d=r.json()
Path('tmp/svc/cp04_publication_preview.json').write_text(json.dumps(d,indent=1,default=str),encoding='utf-8')
if r.status_code!=200:
    print(json.dumps(d,indent=1)[:600]); raise SystemExit
for k,v in d.items():
    if isinstance(v,(str,int,bool,type(None))): print(f'  {k:32}',str(v)[:140])
    elif isinstance(v,dict): print(f'  {k:32} dict{sorted(v)[:10]}')
    elif isinstance(v,list): print(f'  {k:32} list[{len(v)}]')
