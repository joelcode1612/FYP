import json,time,uuid,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
prev=json.loads(Path('tmp/svc/ar03_preview.json').read_text(encoding='utf-8'))
mh=prev['manifest_sha256']
req_id=str(uuid.uuid4())
body={'expected_revision':19,'manifest_sha256':mh,'granted':True,'request_id':req_id}
print('consent request_id',req_id)
r=httpx.post(base+'/confirmed-pool-execution/consent',json=body,headers=h,timeout=120)
print('consent ->',r.status_code,r.text[:300])
if r.status_code!=200: raise SystemExit(1)
auth=r.json(); aid_auth=auth['authorization_id']
print('authorization_id',aid_auth,'already_recorded',auth.get('already_recorded'))
Path('tmp/svc/ar03_authorization.json').write_text(json.dumps(auth,indent=1),encoding='utf-8')
t0=time.time()
r=httpx.post(f'{base}/confirmed-pool-execution/{aid_auth}',headers=h,timeout=600)
print(f'execute -> {r.status_code}  ({time.time()-t0:.1f}s)')
Path('tmp/svc/ar03_execute.json').write_text(json.dumps(r.json(),indent=1,default=str),encoding='utf-8')
print(r.text[:900])
