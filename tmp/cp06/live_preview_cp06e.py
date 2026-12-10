import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/m2/assessments/{aid}/qg-v7'
h={'Authorization':f'Bearer {tok}'}
body={'objective_ids':['O06'],'quantity':1,
      'request_purposes':{'O06':['VALIDATION']},
      'recovery_of_campaign_id':'7d9608f5-e9c8-44f4-ab37-2bcfb09f5acc',
      'output_token_limit':4000}
r=httpx.post(base+'/execution-preview',json=body,headers=h,timeout=120)
print('execution-preview HTTP',r.status_code)
d=r.json()
if r.status_code!=200:
    print(json.dumps(d,indent=1)[:900]); raise SystemExit(1)
Path('tmp/cp06/preview_cp06e.json').write_text(json.dumps(d,indent=1,default=str),encoding='utf-8')
for k in ('campaign_id','scope_id','recovery_of_campaign_id','requested_count',
          'maximum_recovery_rounds','held','recovery_round','manifest_sha256'):
    print(f'  {k:26}',d.get(k))
print('  requests                 ',len(d.get('requests') or []))
for q in (d.get('requests') or []):
    print('    ',{x:q.get(x) for x in ('request_number','objective_id','purpose','slot','round')})
env=d.get('envelope') or d.get('execution_envelope') or {}
print('  envelope keys:',sorted(env) if isinstance(env,dict) else type(env))
