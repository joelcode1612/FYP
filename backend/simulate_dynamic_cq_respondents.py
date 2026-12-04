"""Owner-authenticated HTTP execution of the prepared synthetic CQ cohort."""
import argparse,json,os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from uuid import uuid4
import httpx

ROOT=Path(__file__).resolve().parent
from dotenv import load_dotenv
load_dotenv(ROOT/'.env',override=False)
PLAN=ROOT/'var/stage5_ar_20261203/synthetic_sixty_eleven/PREPARED_RUNTIME.json'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('run-id','campaign-id','release-id','manifest-hash'):p.add_argument('--'+k,required=True)
    p.add_argument('--execute',action='store_true');p.add_argument('--target',type=int,default=60)
    p.add_argument('--workers',type=int,choices=range(1,6),default=5);p.add_argument('--token-file',type=Path)
    args=p.parse_args();plan=json.loads(PLAN.read_text(encoding='utf-8'))
    for k in ('run_id','campaign_id','release_id','manifest_hash'):
        if getattr(args,k)!=plan[k]:p.error('Prepared synthetic binding mismatch: '+k)
    cases=plan['cases']
    if args.target!=60 or len(cases)!=60 or len({x['respondent_user_id'] for x in cases})!=60:p.error('Exactly 60 distinct prepared accounts required.')
    if plan.get('origin')!='SYNTHETIC_TEST' or plan.get('real_reportable') is not False:p.error('Synthetic scope required.')
    if not args.execute:print('PREPARED: 60 synthetic accounts; 11 questions; no API writes.');return
    token = token.strip()

if token.lower().startswith("bearer "):
    token = token[7:].strip()

if token.count(".") != 2:
    raise RuntimeError(
        "Invalid JWT format. Provide a valid Supabase access token."
    )

headers = {
    "Authorization": f"Bearer {token}"
}
    if not token:p.error('Set SITEWISE_ACCESS_TOKEN to your signed-in owner access_token, or supply --token-file. Never use a service-role key.')
    out=PLAN.parent/'http_execution';out.mkdir(exist_ok=True)
    client=httpx.Client(base_url='http://127.0.0.1:8090',headers={'Authorization':'Bearer '+token},timeout=120,follow_redirects=False)
    base='/api/v1/cq/developer-imports/'+args.run_id
    def request(path,body=None):
        r=client.get(path) if body is None else client.post(path,json=body)
        if r.status_code!=200:raise RuntimeError(f'API refused {r.status_code}: {r.text[:250]}')
        return r.json()
    granted={x['session_id'] for x in request(base+'/cases')['cases']}
    if any(x['session_id'] not in granted for x in cases):raise RuntimeError('Exact synthetic case grant missing.')
    def checkpoint(count):
        cutoff=datetime.now(timezone.utc).isoformat();results=[]
        for q in plan['manifest']['questions']:
            s=request(base+'/measurements',{'campaign_id':args.campaign_id,'assessment_id':plan['assessment_id'],'question_id':q['id'],'cutoff':cutoff})
            chart=request('/api/v1/cq/assessments/'+plan['assessment_id']+'/campaigns/'+args.campaign_id+'/measurements/'+s['id']+'/chart')
            results.append({'snapshot':s,'chart':chart})
        (out/f'checkpoint_{count:02}.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
        print(f'Checkpoint {count}: {len(results)} measurements/charts persisted.',flush=True)
    def drive(case):
        path=base+'/sessions/'+case['session_id'];view=request(path)
        if (view['campaign_id'],view['release_id'],view['manifest_hash'])!=(args.campaign_id,args.release_id,args.manifest_hash):raise RuntimeError('Session binding mismatch.')
        if view.get('origin')!='SYNTHETIC_TEST' or view.get('production_fielding_authorized') is not False:raise RuntimeError('Synthetic scope mismatch.')
        def op(name,**extra):
            nonlocal view
            view=request(path+'/'+name,{'expected_revision':view['revision'],'manifest_hash':args.manifest_hash,**extra})
        if view['status']!='SUBMITTED':
            if not view['consented']:op('consent',request_id=str(uuid4()),consented=True,consent_version=view['manifest']['consent_version'])
            for _ in range(12):
                if view['can_submit']:break
                slot=view.get('next_slot_id')
                if not slot:raise RuntimeError('Unexpected routing stall.')
                op('presentations');display=view['presentation']['display_id'];op('rendered',display_id=display)
                op('answers',request_id=str(uuid4()),display_id=display,slot_id=slot,value=case['answers'][slot])
            if not view['can_submit']:raise RuntimeError('Questionnaire did not terminate.')
            op('submit',request_id=str(uuid4()))
        if view['status']!='SUBMITTED' or not view.get('receipt'):raise RuntimeError('Submission receipt missing.')
        (out/(case['case_key']+'.json')).write_text(json.dumps(view,indent=2),encoding='utf-8')
        print(case['case_key']+' SUBMITTED',flush=True)
    completed=sum(request(base+'/sessions/'+x['session_id'])['status']=='SUBMITTED' for x in cases)
    if completed==0:checkpoint(0)
    elif completed not in (20,40,60):raise RuntimeError('Partial previous batch requires review; historical sessions will not be reset.')
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for start in range(completed,60,20):
            list(pool.map(drive,cases[start:start+20]));checkpoint(start+20)
    client.close();print('60 synthetic submissions completed. Production report admission remains held.')

if __name__=='__main__':main()
