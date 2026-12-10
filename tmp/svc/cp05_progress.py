import json, httpx
from pathlib import Path

tok = Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
h = {'Authorization': f'Bearer {tok}'}
base = f'http://127.0.0.1:8090/api/v1/cq/assessments/{aid}'

for path in ['/collection', '/collection/report-eligibility']:
    r = httpx.get(base + path, headers=h, timeout=120)
    print(f'== GET {path} -> {r.status_code}')
    try:
        print(json.dumps(r.json(), indent=1, default=str))
    except Exception:
        print(r.text[:1200])
    print()
