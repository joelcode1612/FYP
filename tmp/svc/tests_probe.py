import httpx,json
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
h={'Authorization':f'Bearer {tok}'}
b='http://127.0.0.1:8090/api/v1/routing-design/assessments'
cases=[
 ('T05 pool without AR (696d4b6c, rev19, pool confirmed)', f'{b}/696d4b6c-f035-4c95-a2b4-d41aecdf5d40/confirmed-pool-policy',{'expected_revision':19}),
 ('T06 d50d75ee empty pool (rev15)', f'{b}/d50d75ee-b906-4a7b-affd-811d4b378ca3/confirmed-pool-policy',{'expected_revision':15}),
 ('T08 outdated revision (d50d75ee rev14)', f'{b}/d50d75ee-b906-4a7b-affd-811d4b378ca3/confirmed-pool-policy',{'expected_revision':14}),
 ('T08b outdated revision (696d4b6c rev18)', f'{b}/696d4b6c-f035-4c95-a2b4-d41aecdf5d40/confirmed-pool-policy',{'expected_revision':18}),
 ('T09 execution-contract (696d4b6c)', f'{b}/696d4b6c-f035-4c95-a2b4-d41aecdf5d40/execution-contract',{'expected_revision':19}),
 ('T09b execution-contract (d50d75ee)', f'{b}/d50d75ee-b906-4a7b-affd-811d4b378ca3/execution-contract',{'expected_revision':15}),
]
for label,url,q in cases:
    r=httpx.get(url,params=q,headers=h,timeout=120)
    body=r.text
    print(f'{label}\n  -> {r.status_code}  {body[:320]}\n')
