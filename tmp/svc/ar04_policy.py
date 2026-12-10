import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
for path,q in (('/confirmed-pool-policy',{'expected_revision':19}),
               ('/execution-contract',{'expected_revision':19})):
    r=httpx.get(base+path,params=q,headers=h,timeout=120)
    print(path,'->',r.status_code)
    d=r.json()
    Path('tmp/svc/ar04'+path.replace('/','_')+'.json').write_text(json.dumps(d,indent=1,default=str),encoding='utf-8')
    if path=='/confirmed-pool-policy':
        print('  ready:',d.get('ready'),'blockers:',json.dumps(d.get('blockers'))[:300])
        b=d.get('bundle') or {}
        print('  bundle keys:',sorted(b))
        print('  question_versions:',len(b.get('question_versions') or {}))
        print('  adoption_ids:',len(b.get('adoption_ids') or []))
        dsn=b.get('design') or {}
        print('  design questions:',len(dsn.get('questions') or []))
        print('  design_digest:',b.get('design_digest'))
    else:
        for k in ('ready_set_policy_adopted','blockers','confirmed_question_count','supported_patterns','execution_policy_adoption_id'):
            print(f'  {k:32}',json.dumps(d.get(k))[:220])
