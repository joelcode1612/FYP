import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
cid='79f05879-e83f-4f74-9aa2-ec297515410f'
ctx='26e12ebd-acc9-5447-87d5-43c069477680'
url=f'http://127.0.0.1:8090/api/v1/m2/assessments/{aid}/qg-v7/generation-status'
r=httpx.get(url,params={'confirmation_id':cid,'context_id':ctx},
            headers={'Authorization':f'Bearer {tok}'},timeout=60)
print('HTTP',r.status_code)
if r.status_code!=200:
    print(r.text[:600]); raise SystemExit(1)
d=r.json()
Path('tmp/cp06/status_696.json').write_text(json.dumps(d,indent=1,default=str),encoding='utf-8')
scope=d.get('generation_scope') or d.get('scope') or {}
print('top-level keys:',sorted(d))
print('--- SCOPE ---')
for k in ('scope_id','original_requested','persisted_unique','outstanding','eligible',
          'unknown','blocked','terminal','total_provider_dispatches','unattributed',
          'percent','active_campaign_id','initial_campaign_id','campaign_kind'):
    print(f'  {k:28} {scope.get(k)}')
print('--- QUESTION ACCOUNTING ---')
for k in ('active_question_count','historical_question_count','question_count_basis',
          'persisted_questions','pending_authorization_ids','blocking_unknown_authorization_ids'):
    v=d.get(k)
    print(f'  {k:36} {v if not isinstance(v,list) else (len(v), v[:3])}')
