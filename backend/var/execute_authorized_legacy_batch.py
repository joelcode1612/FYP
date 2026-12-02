import json,sys,time,uuid
from pathlib import Path
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import legacy_qg_generation as legacy, qg_v7_execution as consent
from sitewise.project1 import provider
from sitewise.project1.prompts import PROMPTS
from sitewise.core import config
root=Path('var/legacy_qg_live_20261202_authorized_batch');root.mkdir(exist_ok=True)
def save(name,value): (root/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
if (root/'attempt_started.json').exists(): raise SystemExit('Attempt already started: no automatic replay')
a=dict(actor_id='32ef694a-69b0-4863-a77f-b9cf6c056b56',assessment_id='1ec3e873-265d-4c45-a4ed-1a121bfd66c5')
ids=['O01','O02','O04','O05','O06'];model='deepseek-v4.1-flash-1017';engine=get_m2_engine()
assert PROMPTS[legacy.PROMPT_KEY].version=='QG-FIXED-OPTION-4-REGISTRY-BATCH-1'
assert config.provider_timeout_seconds()==90 and config.provider_max_tokens()==12000
assert provider.MAX_INPUT_BYTES==64000
source,p=legacy.build_input(engine,**a,objective_ids=ids,requested_count=15)
messages=PROMPTS[legacy.PROMPT_KEY].messages(source.payload,legacy.LegacyBatch.model_json_schema())
save('dispatched_messages.json',messages);save('bcb_input.json',source.payload);save('binding.json',p)
for m in messages: (root/(m['role']+'_prompt.txt')).write_text(m['content'],encoding='utf-8')
preview=consent.prepare(engine,**a,objective_ids=ids,quantity=15,model=model);save('consent_preview.json',preview)
save('attempt_started.json',{'owner_authorized':True,'max_cloud_calls':1,'request_id':str(uuid.uuid4()),'model':model,'quantity':15,'automatic_retries':False})
grant=consent.grant(engine,**a,objective_ids=ids,quantity=15,model=model,manifest_sha256=preview['manifest_sha256'],granted=True,request_id=uuid.uuid4());save('consent_grant.json',grant)
# Observe only allow-listed local evidence from the actual production adapter;
# no transport replacement, credentials, headers or altered response handling.
def trace(frame,event,arg):
 if frame.f_code.co_filename==provider.__file__ and frame.f_code.co_name=='complete':
  if event in ('return','exception'):
   v=frame.f_locals
   if 'payload' in v: save('actual_request_payload.json',v['payload'])
   if 'body' in v: (root/'raw_provider_response.txt').write_bytes(bytes(v['body']))
   if 'response' in v:
    r=v['response'];save('provider_http.json',{'status':r.status_code,'request_id':r.headers.get('x-request-id') or r.headers.get('request-id')})
   obj=v.get('self')
   if obj is not None: save('provider_execution.json',obj.last_execution)
 return trace
started=time.perf_counter();sys.settrace(trace)
try:
 result=legacy.generate(engine,**a,confirmation_id=p['confirmation_id'],context_id=p['context_id'],objective_ids=ids,quantity=15,model=model)
 save('result.json',result)
 print(json.dumps({'outcome':'RETURNED','run_id':result.get('run_id'),'validated':result.get('generated_count'),'rejected':len(result.get('rejected_candidates',[]))}))
except Exception as e:
 save('failure.json',{'type':type(e).__name__,'code':getattr(e,'code',str(e))})
 print(json.dumps({'outcome':'FAILED','type':type(e).__name__,'code':getattr(e,'code',str(e))}))
finally:
 sys.settrace(None);save('duration.json',{'total_seconds':round(time.perf_counter()-started,3)});print('Evidence: '+str(root.resolve()))
