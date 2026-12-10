import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
camp='befd78af-04e9-4a90-a345-15cbf9e56b34'
h={'Authorization':f'Bearer {tok}'}
r=httpx.get(f'http://127.0.0.1:8090/api/v1/cq/assessments/{aid}/campaigns/{camp}/distribution',headers=h,timeout=120)
print('distribution ->',r.status_code)
print(json.dumps(r.json(),indent=1,default=str)[:900])
