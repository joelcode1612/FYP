import json,time,uuid
from pathlib import Path
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import legacy_qg_generation as service,qg_v7_execution as consent
from sitewise.project1.prompts import PROMPTS
root=Path('var/legacy_qg_live_20261202_corrected6');root.mkdir(exist_ok=True)
def save(name,value): (root/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
if (root/'attempt_started.json').exists(): raise SystemExit('Authorized execution already started; no replay permitted.')
assert service.SERVICE_VERSION=='LEGACY-QG-INDIVIDUAL-CONTEXT-SCOPED/2'
assert PROMPTS[service.PROMPT_KEY].version=='QG-FIXED-OPTION-4-CAND'
limits=consent.execution_limits();assert limits['maximum_concurrency']==6 and limits['maximum_output_tokens']==4000 and limits['maximum_input_bytes']==64000 and limits['timeout_seconds']==90
args=dict(actor_id='32ef694a-69b0-4863-a77f-b9cf6c056b56',assessment_id='1ec3e873-265d-4c45-a4ed-1a121bfd66c5')
ids=['O01','O05','O06'];model='deepseek-v4.1-flash-1017';e=get_m2_engine()
preview=consent.prepare(e,**args,objective_ids=ids,quantity=6,model=model)
assert len(preview['manifest']['calls'])==6 and not preview['manifest']['held']
assert set(preview['manifest']['selected_objective_ids'])==set(ids)
save('consent_preview.json',preview)
request_id=uuid.uuid4();save('attempt_started.json',{'owner_authorized':True,'maximum_cloud_calls':6,'maximum_concurrency':6,'request_id':str(request_id),'model':model,'objectives':ids,'no_retries':True})
grant=consent.grant(e,**args,objective_ids=ids,quantity=6,model=model,manifest_sha256=preview['manifest_sha256'],granted=True,request_id=request_id);save('consent_grant.json',grant)
call=preview['manifest']['calls'][0];started=time.perf_counter()
try:
 result=service.generate(e,**args,confirmation_id=call['confirmation_id'],context_id=call['context_id'],objective_ids=ids,quantity=6,model=model)
 save('result.json',result)
 print(json.dumps({'outcome':'COMPLETED','campaign_id':result['campaign_id'],'performance':result['performance'],'artifacts_directory':result['artifacts_directory']}))
except Exception as exc:
 save('failure.json',{'type':type(exc).__name__,'code':getattr(exc,'code',str(exc))})
 print(json.dumps({'outcome':'FAILED','type':type(exc).__name__,'code':getattr(exc,'code',str(exc))}))
finally:
 save('wall_clock.json',{'invocation_seconds':round(time.perf_counter()-started,3)})
 print('Evidence: '+str(root.resolve()))
