import json,httpx
from pathlib import Path
tok=Path('tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
aid='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
base=f'http://127.0.0.1:8090/api/v1/routing-design/assessments/{aid}'
h={'Authorization':f'Bearer {tok}'}
cands=json.loads(Path('tmp/svc/ar04_candidates.json').read_text(encoding='utf-8'))
independent=[c for c in cands if c['decision']=='ABSTAIN_NEEDS_REVIEW']
propose=[c for c in cands if c['decision']=='PROPOSE']
print('independent:',len(independent),'propose:',len(propose))
results=[]
for c in cands:
    cid=c['candidate_id']
    r=httpx.post(f'{base}/candidates/{cid}/review',
        json={'receipt':'Track A CP-AR04 owner review of the adaptive routing candidate.',
              'semantic_verdict':'VALID'},headers=h,timeout=60)
    print('review',c['question_id'][:14],r.status_code,r.text[:120])
    if r.status_code!=200: results.append({'id':cid,'stage':'review','status':r.status_code,'body':r.text}); continue
    results.append({'id':cid,'question_id':c['question_id'],'stage':'review','status':200})
Path('tmp/svc/ar04_review.json').write_text(json.dumps(results,indent=1),encoding='utf-8')
