import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
d=json.loads(Path('tmp/svc/ar05_draft.json').read_text(encoding='utf-8'))
body={'expected_revision':19,'policy':d['policy'],
      'terminal_policies':d['terminal_policies'],
      'receipt':'Owner prepared the deterministic EGD-CS policy derived from the confirmed nine-question pool.'}
r=httpx.post(base+'/execution-policy/prepare',json=body,headers=h,timeout=180)
print('prepare ->',r.status_code)
print(r.text[:400])
if r.status_code!=200: raise SystemExit(1)
prep=r.json()
Path('tmp/svc/ar05_prepare.json').write_text(json.dumps(prep,indent=1,default=str),encoding='utf-8')
mh=prep.get('manifest_sha256') or prep.get('manifest_digest')
print('manifest_sha256',mh)
body={'expected_revision':19,'manifest_sha256':mh,'approve_evidence_catalogue':True,
      'receipt':'Owner approved the exact EGD-CS evidence catalogue and adopted the release execution policy.'}
r=httpx.post(base+'/execution-policy/adopt',json=body,headers=h,timeout=180)
print('adopt ->',r.status_code)
print(r.text[:500])
Path('tmp/svc/ar05_adopt.json').write_text(json.dumps(r.json(),indent=1,default=str),encoding='utf-8')
