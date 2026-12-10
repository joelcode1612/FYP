import httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
base='http://127.0.0.1:8090'
h={'Authorization':f'Bearer {tok}'}
targets=[
 ('/api/v1/cq/invitations',None),
 ('/api/v1/cq/developer-imports',None),
 ('/api/v1/routing-design/assessments/d50d75ee-b906-4a7b-affd-811d4b378ca3/confirmed-pool-policy',{'expected_revision':15}),
]
for p,q in targets:
    try:
        r=httpx.get(base+p,params=q,headers=h,timeout=120)
        print('='*72); print(f'GET {p}  ->  {r.status_code}')
        print('  www-authenticate:',r.headers.get('www-authenticate'))
        print('  body:',r.text[:600])
    except Exception as e:
        print(f'GET {p} -> TRANSPORT ERROR {e}')
print('\n--- unauthenticated control ---')
for p,q in targets:
    try:
        r=httpx.get(base+p,params=q,timeout=60)
        print(f'  {p} -> {r.status_code} {r.text[:140]}')
    except Exception as e:
        print(f'  {p} -> TRANSPORT ERROR {e}')
