import httpx
from pathlib import Path
base='http://127.0.0.1:8090/api/v1/cq/invitations'
fresh=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
cases=[('T01 freshly issued (post-refresh equivalent) token',fresh),
       ('T02b syntactically invalid token','not-a-jwt'),
       ('T02c structurally valid but unverifiable token','eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.bad'),
       ('T03 no Authorization header',None)]
for label,tok in cases:
    h={'Authorization':f'Bearer {tok}'} if tok else {}
    r=httpx.get(base,headers=h,timeout=60)
    print(f'{label}\n  -> {r.status_code}  {r.text[:160]}')
