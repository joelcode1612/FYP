import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
h={'Authorization':f'Bearer {tok}'}
prev=json.loads(Path('tmp/svc/cp04_publication_preview.json').read_text(encoding='utf-8'))
body={'expected_revision':19,'expected_manifest_hash':prev['manifest_hash']}
r=httpx.post(f'http://127.0.0.1:8090/api/v1/cq/publication/{aid}',json=body,headers=h,timeout=300)
print('publish ->',r.status_code)
print(r.text[:1200])
Path('tmp/svc/cp04_publish.json').write_text(json.dumps(r.json(),indent=1,default=str),encoding='utf-8')
