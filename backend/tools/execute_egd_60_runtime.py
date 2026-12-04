"""Existing normal CQ service through explicit synthetic grants; no direct answers."""
import runpy,json,time,argparse
from pathlib import Path
from uuid import UUID,uuid4
from concurrent.futures import ThreadPoolExecutor
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.repositories.cq_repository import get_cq_engine
from sitewise.services.synthetic_execution_service import SyntheticExecutionService
out=Path('var/egd_24_pool_20261204');plan=json.loads((out/'PREPARED_60_RUNTIME.json').read_text(encoding='utf-8'))
owner=UUID(plan['owner_user_id']);run=UUID(plan['run_id']);service=SyntheticExecutionService(get_cq_engine())
results=out/'runtime_results';results.mkdir(exist_ok=True)
def drive(case):
    sid=UUID(case['session_id']);log=[];start=time.perf_counter()
    def op(name,view=None,**extra):
        begin=time.perf_counter();body={} if name=='read' else {
            'revision':view['revision'],'manifest_hash':plan['manifest_hash'],**extra}
        response=service.execute(owner,run,sid,name,**body)
        log.append({'operation':name,'milliseconds':(time.perf_counter()-begin)*1000,
            'revision':response.get('revision'),'next_slot_id':response.get('next_slot_id'),
            'status':response.get('status'),'can_submit':response.get('can_submit'),
            'routing':response.get('routing') if name in ('read','answer') else None})
        assert str(response.get('release_id',plan['release_id']))==plan['release_id']
        return response
    try:
        view=op('read')
        saved=results/(case['case_key']+'.json')
        if view['status']=='SUBMITTED' and saved.exists():
            return json.loads(saved.read_text(encoding='utf-8'))
        if view['status']!='SUBMITTED':
            if not view['consented']:
                view=op('consent',view,request_id=uuid4(),consented=True,version=view['manifest']['consent_version'])
            for _ in range(26):
                if view['can_submit']:break
                qid=view.get('next_slot_id')
                if not qid:raise RuntimeError('Runtime has no next question and cannot submit: '+str(view))
                view=op('present',view)
                display=UUID(str(view['presentation']['display_id']))
                view=op('rendered',view,display_id=display)
                view=op('answer',view,request_id=uuid4(),display_id=display,slot_id=qid,value=case['answers'][qid])
            assert view['can_submit']
            if case['case_key']=='egd-cohort-01':
                target=next(q for q in case['answers'] if q.startswith('v7:e0e50f4d'))
                before={r['slot_id']:r['event_id'] for r in view['routing'] if r.get('event_id')}
                view=op('present',view,edit_slot_id=target)
                display=UUID(str(view['presentation']['display_id']))
                view=op('rendered',view,display_id=display)
                view=op('answer',view,request_id=uuid4(),display_id=display,slot_id=target,
                    value='BREAD_AND_PASTRIES')
                after={r['slot_id']:r['event_id'] for r in view['routing'] if r.get('event_id')}
                assert before[target]!=after[target]
                assert all(after.get(q)==event for q,event in before.items() if q!=target)
                log.append({'operation':'answer_revision_integrity_verified',
                    'changed_question':target,'independent_answers_preserved':len(before)-1})
            view=op('submit',view,request_id=uuid4())
        assert view['status']=='SUBMITTED' and view.get('receipt')
        record={'case_key':case['case_key'],'session_id':str(sid),'profile':case['profile'],
            'seconds':time.perf_counter()-start,'operations':log,'final_view':view,'submitted':True}
        (results/(case['case_key']+'.json')).write_text(json.dumps(record,indent=2,default=str),encoding='utf-8')
        print(case['case_key']+' SUBMITTED',flush=True)
        return record
    except Exception as exc:
        (results/(case['case_key']+'.failure.json')).write_text(json.dumps({'error':str(exc),'type':type(exc).__name__,
            'operations':log},indent=2,default=str),encoding='utf-8')
        raise
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--target',type=int,default=1);args=parser.parse_args()
    assert 1<=args.target<=60
    granted={x['session_id'] for x in service.cases(owner,run)['cases']}
    assert len(granted)==60 and all(c['session_id'] in granted for c in plan['cases'])
    with ThreadPoolExecutor(max_workers=5) as workers:
        list(workers.map(drive,plan['cases'][:args.target]))
