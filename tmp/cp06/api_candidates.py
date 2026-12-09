import sys
from pathlib import Path
sys.path.insert(0, 'src')
import httpx
A = sys.argv[1]
token = Path('../tmp/cp06/token.txt').read_text(encoding='utf-8').strip()
r = httpx.get(f'http://127.0.0.1:8090/api/v1/m2/assessments/{A}/qg-v7/selection',
              headers={'Authorization': f'Bearer {token}'}, timeout=30)
print('HTTP', r.status_code)
d = r.json()
if isinstance(d, dict):
    for k in ('questions','candidates','rows','selection'):
        if k in d and isinstance(d[k], list):
            print(f'{k}: {len(d[k])}'); break
    else:
        print('keys:', sorted(d.keys())[:15])
else:
    print('list len:', len(d))
