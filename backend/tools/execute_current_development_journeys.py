"""Current-release synthetic execution via the existing CQ service/driver pattern."""
import json
from uuid import UUID,uuid4
from concurrent.futures import ThreadPoolExecutor
from adaptive_delivery_preflight import ROOT,OWNER
from sitewise.api.v1.synthetic_execution import get_execution

OUT=ROOT/'backend/reports/cp_report05_20261205'
plan=json.loads((OUT/'CURRENT_DEVELOPMENT_SESSION_PLAN.json').read_text())
service=get_execution();run=UUID(plan['run_id'])
traces=OUT/'current_respondent_traces';traces.mkdir(exist_ok=True)

def drive(case):
    sid=UUID(case['session_id']);trace=[]
    def op(name,view=None,**extra):
        body={} if name in ('read','history') else {'revision':view['revision'],'manifest_hash':plan['manifest_hash'],**extra}
        result=service.execute(OWNER,run,sid,name,**body)
        trace.append({'operation':name,'result':result})
        return result
    view=op('read')
    if view['status']=='SUBMITTED':return {'case':case['case_key'],'already_submitted':True}
    try:
        if not view['consented']:
            view=op('consent',view,request_id=uuid4(),consented=True,version=view['manifest']['consent_version'])
        sequence=[]
        for _ in range(15):
            if view.get('can_submit'):break
            if view.get('next_stimulus_kind'):
                view=op('expose',view,kind=view['next_stimulus_kind'])
            qid=view.get('next_slot_id')
            if not qid:break
            sequence.append(qid)
            view=op('present',view)
            display=UUID(str(view['presentation']['display_id']))
            view=op('rendered',view,display_id=display)
            view=op('answer',view,request_id=uuid4(),display_id=display,slot_id=qid,value=case['answers'][qid])
            if case['profile']=='NONRESPONSE':break
        if view.get('can_submit'):view=op('submit',view,request_id=uuid4())
        restored=op('read');history=op('history')
        assert restored['revision']==view['revision'] and restored['status']==view['status']
        assert history['answers'] and len(set(sequence))<=11
        if case['profile']=='VARIED_SUBSTANTIVE':assert restored['status']=='SUBMITTED' and restored.get('receipt')
        result={'case_key':case['case_key'],'profile':case['profile'],'session_id':str(sid),
            'question_sequence':sequence,'final_view':restored,'history':history,'trace':trace,
            'response_persistence_verified':True,'session_restoration_verified':True,
            'origin':'SYNTHETIC_TEST','real_reportable':False}
        (traces/(case['case_key']+'.json')).write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
        print(case['case_key']+' '+str(restored['status'])+' questions='+str(len(sequence)),flush=True)
        return {k:result[k] for k in ['case_key','profile','session_id','question_sequence','response_persistence_verified','session_restoration_verified']}
    except Exception as exc:
        (traces/(case['case_key']+'.failure.json')).write_text(json.dumps({'error':str(exc),'type':type(exc).__name__,'trace':trace},indent=2,default=str),encoding='utf-8')
        raise

if __name__=='__main__':
    # First session is deliberately reserved for owner interaction.
    # Existing shared write barriers can deadlock across concurrent cases.
    # Serialize the development demonstration; do not relax those protections.
    with ThreadPoolExecutor(max_workers=1) as workers:results=list(workers.map(drive,plan['cases'][1:]))
    (OUT/'CURRENT_INTEGRATED_RESPONDENT_RESULTS.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
