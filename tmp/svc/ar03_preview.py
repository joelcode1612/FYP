import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
r=httpx.get(base+'/confirmed-pool-execution',params={'expected_revision':19},headers=h,timeout=120)
print('confirmed-pool-execution preview ->',r.status_code)
d=r.json()
Path('tmp/svc/ar03_preview.json').write_text(json.dumps(d,indent=1,default=str),encoding='utf-8')
if r.status_code!=200:
    print(json.dumps(d,indent=1)[:800]); raise SystemExit
print('keys:',sorted(d))
for k,v in d.items():
    if isinstance(v,(str,int,bool,type(None))):
        print(f'  {k:34}',str(v)[:150])
