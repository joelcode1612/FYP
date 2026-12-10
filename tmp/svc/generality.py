import httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
h={'Authorization':f'Bearer {tok}'}
b='http://127.0.0.1:8090/api/v1/routing-design/assessments'
for aid,rev in [('40adf56e-2f3c-4326-bfb3-3349e5c8f595',7),
                ('4b275bd3-1bab-49b7-97af-9eddb4e22581',14),
                ('02626af9-584a-45eb-abb7-cc1450a00734',12),
                ('991bcf9c-eae5-46d6-aa78-91f3a41188e6',14)]:
    r=httpx.get(f'{b}/{aid}/confirmed-pool-policy',params={'expected_revision':rev},headers=h,timeout=60)
    print(f'{aid[:8]} rev{rev} -> {r.status_code} {r.text[:150]}')
