"""Actual persisted CQ journeys for the registered separate technical fixture."""
import json
from uuid import UUID, uuid4
from adaptive_delivery_preflight import OWNER
from prepare_adaptive_technical_demo import OUT, IDS
from sitewise.api.v1.synthetic_execution import get_execution


def execute():
    plan=json.loads((OUT/'PERSISTED_DEMO_REGISTRATION.json').read_text())
    run=UUID(plan['run_id']);service=get_execution();results=[]
    traces=OUT/'journeys';traces.mkdir(exist_ok=True)
    for case in plan['cases']:
        if case['profile']=='DEVELOPER_MANUAL_RESERVED':continue
        path=traces/(case['case_key']+'.json')
        if path.exists():
            results.append(json.loads(path.read_text()));continue
        sid=UUID(case['session_id']);trace=[];sequence=[];edits=[]
        def op(name,view=None,**extra):
            body={} if name in ('read','history') else {'revision':view['revision'],'manifest_hash':plan['manifest_hash'],**extra}
            result=service.execute(OWNER,run,sid,name,**body)
            trace.append({'operation':name,'result':result})
            return result
        def answer(view,key,code,edit=False):
            qid=IDS[key]
            if not edit:assert view['next_slot_id']==qid,(key,view['next_slot_id'])
            v=op('present',view,**({'edit_slot_id':qid} if edit else {}))
            sequence.append(qid)
            v=op('rendered',v,display_id=UUID(str(v['presentation']['display_id'])))
            return op('answer',v,request_id=uuid4(),display_id=UUID(str(v['presentation']['display_id'])),slot_id=qid,value=code)
        try:
            view=op('read')
            assert view['revision']==0,'NO_AUTOMATIC_RESTART_OF_PARTIAL_CASE; inspect preserved failure trace'
            view=op('consent',view,request_id=uuid4(),consented=True,version=view['manifest']['consent_version'])
            profile=case['profile']
            view=answer(view,'qualification','NO' if profile=='SCREEN' else 'YES')
            if profile!='SCREEN':
                channel='OTHER' if profile in ('SKIP_FULL','NONRESPONSE') else 'COUNTER' if profile=='NORMAL' else 'APP'
                view=answer(view,'channel',channel)
                if channel=='APP':view=answer(view,'app','EASY')
                elif channel=='COUNTER':view=answer(view,'counter','DIFFICULT')
                if profile=='REVISION':
                    before=view
                    view=answer(view,'channel','COUNTER',edit=True)
                    old=next(r for r in view['routing'] if r['question_id']==IDS['app'])
                    assert old['event_id'] is None and old['verdict']=='NOT_SHOWN'
                    assert view['next_slot_id']==IDS['counter']
                    edits.append({'changed_question':IDS['channel'],'old_value':'APP','new_value':'COUNTER',
                                  'old_app_event':next(r['event_id'] for r in before['routing'] if r['question_id']==IDS['app']),
                                  'old_app_answer_no_longer_effective':True,'revision':view['revision']})
                    view=answer(view,'counter','NEUTRAL')
                scope='SHORT' if profile=='EARLY' else 'REFUSED' if profile=='NONRESPONSE' else 'FULL'
                view=answer(view,'scope',scope)
                if profile!='EARLY':view=answer(view,'detail','NONE' if profile=='NONRESPONSE' else 'WAIT')
            adaptive=view['adaptive_execution']
            expected='SCREEN_OUT' if profile=='SCREEN' else 'EARLY_COMPLETE' if profile=='EARLY' else 'EVIDENCE_INSUFFICIENT' if profile=='NONRESPONSE' else 'NORMAL_COMPLETE'
            assert adaptive['status']==expected,(expected,adaptive)
            if profile=='NONRESPONSE':assert not view['can_submit']
            else:
                assert view['can_submit']
                view=op('submit',view,request_id=uuid4())
                assert view['status']=='SUBMITTED' and view['receipt']
            restored=op('read');history=op('history')
            assert restored['revision']==view['revision'] and restored['status']==view['status']
            result={'case':case,'release_id':plan['release_id'],'manifest_hash':plan['manifest_hash'],
                    'question_sequence':sequence,'presentations':len(sequence),'distinct_questions':len(set(sequence)),
                    'answer_revision_events':len(history['answers']),'edits':edits,'termination':expected,
                    'final_view':restored,'history':history,'trace':trace,
                    'persistence_readback_passed':True,'classification':'SYNTHETIC_TECHNICAL_NOT_CUSTOMER_FINDINGS'}
            path.write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
            results.append(result)
            print(profile+' '+expected+' presented='+str(len(sequence)),flush=True)
        except Exception as exc:
            (traces/(case['case_key']+'.failure.json')).write_text(json.dumps({'error':str(exc),'type':type(exc).__name__,'trace':trace},indent=2,default=str),encoding='utf-8')
            raise
    (OUT/'PERSISTED_JOURNEY_RESULTS.json').write_text(json.dumps(results,indent=2,default=str),encoding='utf-8')
    return results


if __name__=='__main__':execute()
