"""One authorized current-pool routing execution; never retry this record."""
import json
from uuid import uuid4
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import routing_pool_integration as service

if __name__=='__main__':
    path=ROOT/'backend/reports/cp_report05_20261205/CURRENT_CP13_EXECUTION.json'
    if path.exists():raise RuntimeError('READ_EXISTING_CP13_RECORD_DO_NOT_REDISPATCH')
    engine=get_m2_engine()
    preview=service.execution_preview(engine,actor_id=OWNER,assessment_id=ASSESSMENT,expected_revision=14)
    assert preview['ready_for_consent'] and preview['manifest']['question_count']==11
    assert preview['manifest']['maximum_calls']==1
    record={'phase':'PREVIEW_VERIFIED','preview':preview}
    def save():path.write_text(json.dumps(record,indent=2,default=str),encoding='utf-8')
    save()
    record['consent']=service.grant_execution(engine,actor_id=OWNER,assessment_id=ASSESSMENT,
        expected_revision=14,manifest_sha256=preview['manifest_sha256'],granted=True,request_id=uuid4())
    record['phase']='DISPATCH_REQUESTED';save()
    try:
        record['result']=service.execute(engine,actor_id=OWNER,assessment_id=ASSESSMENT,
            authorization_id=record['consent']['authorization_id'])
        record['phase']='RETURNED_REVIEW_REQUIRED'
    except Exception as exc:
        record.update(phase='EXCEPTION_DO_NOT_RETRY',error_type=type(exc).__name__,error=str(exc))
    save()
    print(json.dumps({'phase':record['phase'],'authorization':record['consent']['authorization_id'],
        'error':record.get('error'),'result_keys':list(record.get('result',{}))},default=str))
