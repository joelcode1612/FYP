import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
def get(path,**params):
    r=httpx.get(base+path,params=params,headers=h,timeout=120)
    print(f'GET {path:34} -> {r.status_code}')
    if r.status_code!=200:
        print('   ',r.text[:300]); return None
    d=r.json()
    Path('tmp/cp06/ar01_'+path.strip('/').replace('/','_')+'.json').write_text(
        json.dumps(d,indent=1,default=str),encoding='utf-8')
    return d

d=get('/confirmed-pool-input',expected_revision=19)
if d:
    print('   keys:',sorted(d))
    for k in ('assessment_revision','confirmation_id','question_count','pool_fingerprint',
              'adaptive_qg_enabled','prompt_version','questions'):
        v=d.get(k)
        print(f'   {k:24}', (f'<{len(v)} items>' if isinstance(v,list) else v))
d=get('/designs')
if d:
    print('   keys:',sorted(d) if isinstance(d,dict) else type(d))
    items=d.get('designs') if isinstance(d,dict) else d
    print('   designs:',len(items or []))
    for x in (items or [])[:5]:
        print('    ',{k:x.get(k) for k in ('candidate_id','status','prompt_version','created_at','model')})
d=get('/candidates')
if d:
    items=d.get('candidates') if isinstance(d,dict) else d
    print('   candidates:',len(items or []))
    for x in (items or [])[:12]:
        print('    ',{k:x.get(k) for k in ('candidate_id','question_row_id','status','decision','independent','adopted')})
d=get('/rules')
if d:
    items=d.get('rules') if isinstance(d,dict) else d
    print('   rules:',len(items or []))
