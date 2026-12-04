"""One explicitly authorized invocation of the existing LIVE service."""
import json,time,uuid
from pathlib import Path
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import legacy_qg_generation as service,qg_v7_execution as consent
from sitewise.project1.prompts import PROMPTS

root=Path('var/legacy_qg_live_20261202_compact4');root.mkdir(exist_ok=True)
def save(name,value):
    (root/name).write_text(json.dumps(value,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
assert PROMPTS[service.PROMPT_KEY].version=='QG-FIXED-OPTION-4-CAND-COMPACT-1'
args=dict(actor_id='32ef694a-69b0-4863-a77f-b9cf6c056b56',assessment_id='1ec3e873-265d-4c45-a4ed-1a121bfd66c5')
scope=dict(objective_ids=['O01','O06','O04'],quantity=4,model='deepseek-v4.1-flash-1017',
    request_purposes={'O01':['VALIDATION','EXPLORATION'],'O06':['EXPLORATION'],'O04':['EXPLORATION']},output_token_limit=8000)
engine=get_m2_engine()
preview=consent.prepare(engine,**args,**scope)
assert preview['manifest_sha256']=='c42bf236fa7831dde2b6b5709dff89853fec102e96ba83dbe9cf8e5a0ad09f07'
assert preview['manifest']['max_calls']==4 and preview['manifest']['maximum_concurrency']==4
assert not preview['manifest']['held']
save('consent_preview.json',preview)
request_id=uuid.uuid4()
with (root/'attempt_started.json').open('x',encoding='utf-8') as f:
    json.dump({'owner_authorized':True,'maximum_cloud_calls':4,'maximum_concurrency':4,
        'request_id':str(request_id),'manifest_sha256':preview['manifest_sha256'],
        'no_retries':True,'authorization_source':'Explicit owner response Authorize these four calls'},f,indent=2)
grant=consent.grant(engine,**args,**scope,manifest_sha256=preview['manifest_sha256'],granted=True,request_id=request_id)
save('consent_grant.json',grant)
call=preview['manifest']['calls'][0];started=time.perf_counter()
try:
    result=service.generate(engine,**args,**scope,confirmation_id=call['confirmation_id'],context_id=call['context_id'])
    save('result.json',result)
    print(json.dumps({'outcome':'COMPLETED','campaign_id':result['campaign_id'],'performance':result['performance'],
        'artifacts_directory':result['artifacts_directory']}),flush=True)
except Exception as exc:
    error={'type':type(exc).__name__,'code':getattr(exc,'code',str(exc))}
    save('failure.json',error);print(json.dumps({'outcome':'FAILED',**error}),flush=True)
finally:
    save('wall_clock.json',{'invocation_seconds':round(time.perf_counter()-started,3)})
