import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
cands=json.loads(Path('tmp/svc/ar04_candidates.json').read_text(encoding='utf-8'))
log=[]
for c in cands:
    cid=c['candidate_id']
    if c['decision']=='ABSTAIN_NEEDS_REVIEW':
        r=httpx.post(f'{base}/candidates/{cid}/confirm-independent',
            json={'expected_revision':19,
                  'receipt':'Owner confirmed this question independent after CP-AR02 dependency review.'},
            headers=h,timeout=60)
        print('confirm-independent',c['question_id'][:14],r.status_code,r.text[:150])
    else:
        r=httpx.post(f'{base}/candidates/{cid}/adopt',
            json={'expected_revision':19,
                  'receipt':'Owner adopted the conditional O05 rule: admit when service format is DINE_IN or TAKEAWAY.'},
            headers=h,timeout=60)
        print('adopt',c['question_id'][:14],r.status_code,r.text[:250])
    log.append({'question_id':c['question_id'],'decision':c['decision'],
                'status':r.status_code,'body':r.json() if r.status_code==200 else r.text})
Path('tmp/svc/ar04_adoption.json').write_text(json.dumps(log,indent=1),encoding='utf-8')
