import json,uuid,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/cq/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
r=httpx.put(base+'/publication/target',
    json={'respondent_target':60,'request_id':str(uuid.uuid4())},headers=h,timeout=60)
print('PUT target ->',r.status_code,r.text[:400])
r=httpx.get(base+'/publication/target',headers=h,timeout=60)
print('GET target ->',r.status_code,r.text[:400])
