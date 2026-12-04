"""One explicitly authorized whole-pool call; durable recovery, never retry."""
import runpy,json
from pathlib import Path
from uuid import UUID
from datetime import datetime,timezone
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_environment_only')
from sitewise.db.m2_session import get_m2_engine
from sitewise.db.session import engine as app_engine
from sqlalchemy.orm import Session
from sitewise.services import routing_pool_integration as routing
from sitewise.project1 import routing_design_store
OWNER=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
ASSESSMENT=UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119')
MANIFEST='2729ef65e8e4477d27cf06ea8d31d7405785a39215e74fafe0f79aa265bcdcaa'
REQUEST=UUID('436ca0f2-9f60-46b3-a862-956c52abf617')
out=Path('var/egd_24_pool_20261204');out.mkdir(exist_ok=True)
def save(name,value):
    (out/name).write_text(json.dumps(value,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
if (out/'DISPATCH_STARTED.json').exists():
    raise SystemExit('Execution already started; use saved authorization readback. No retry permitted.')
engine=get_m2_engine()
preview=routing.execution_preview(engine,actor_id=OWNER,assessment_id=ASSESSMENT,expected_revision=51)
if preview['manifest_sha256']!=MANIFEST or not preview['ready_for_consent']:
    save('BINDING_REFUSAL.json',preview)
    raise SystemExit('Exact authorized manifest changed; no consent or dispatch performed.')
grant=routing.grant_execution(engine,actor_id=OWNER,assessment_id=ASSESSMENT,
    expected_revision=51,manifest_sha256=MANIFEST,granted=True,request_id=REQUEST)
save('OWNER_EXECUTION_CONSENT.json',grant)
save('DISPATCH_STARTED.json',{'manifest':MANIFEST,'authorization_id':grant['authorization_id'],
    'started_at':datetime.now(timezone.utc).isoformat(),'maximum_calls':1,'retries':False})
print('Exact manifest verified; owner single-use consent recorded. Dispatching once.',flush=True)
try:
    result=routing.execute(engine,actor_id=OWNER,assessment_id=ASSESSMENT,
        authorization_id=UUID(grant['authorization_id']))
    save('ACTUAL_ROUTING_RESULT.json',result)
    print('Provider result saved; persisting admitted candidates.',flush=True)
    with Session(app_engine) as session:
        ids=routing_design_store.record_admitted(session,result)
        session.commit()
    save('PERSISTENCE_RECEIPT.json',{'persisted_candidate_ids':ids,'count':len(ids),
        'adopted':False,'published':False})
    print(json.dumps({'authorization_id':grant['authorization_id'],'persisted_candidates':len(ids),
        'transition_design':result.get('transition_design',{}).get('validation'),
        'result_keys':list(result)},default=str),flush=True)
except Exception as exc:
    save('EXECUTION_FAILURE.json',{'exception':type(exc).__name__,'reason':str(exc),
        'automatic_retry':False,'authorization_id':grant['authorization_id']})
    raise
