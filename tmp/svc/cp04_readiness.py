import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
url=f'http://127.0.0.1:8090/api/v1/project1-workflow/assessments/{aid}/stage5/composed-questionnaire'
h={'Authorization':f'Bearer {tok}'}
r=httpx.get(url,params={'expected_revision':19,'confirmation_id':'79f05879-e83f-4f74-9aa2-ec297515410f'},
            headers=h,timeout=180)
print('composed-questionnaire ->',r.status_code)
d=r.json()
Path('tmp/svc/cp04_composed.json').write_text(json.dumps(d,indent=1,default=str),encoding='utf-8')
if r.status_code!=200:
    print(json.dumps(d,indent=1)[:600]); raise SystemExit
pr=d.get('publication_readiness') or {}
print('ready:',pr.get('ready'),'verdict:',pr.get('verdict'),
      'satisfied:',pr.get('satisfied_count'),'/',pr.get('total'))
print('blockers:',json.dumps(pr.get('blockers'))[:300])
for req in pr.get('requirements') or []:
    print(f"  {req.get('id'):12} {req.get('status'):14} {(req.get('detail') or '')[:90]}")
print()
qs=d.get('questions') or []
print('composed questions:',len(qs))
