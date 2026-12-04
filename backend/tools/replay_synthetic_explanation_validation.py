"""Service-owned validation replay of an unchanged real response; no cloud call."""
import runpy,json,hashlib
from pathlib import Path
from uuid import UUID
from sqlalchemy.orm import Session
from sqlalchemy import text
m=runpy.run_path('tools/execute_synthetic_explanations.py',run_name='prepare_replay')
from sitewise.project1.explanation_contracts import ExplanationOutput
from sitewise.project1.explanation_live import ExplanationPromptBinding
from sitewise.project1.provider import ModelRunner,MODEL
from sitewise.project1.contracts import digest
from sitewise.project1.ledger import PostgresAttemptLedger
from sitewise.services.ee01_explanation_service import Ee01ExplanationService
from sitewise.api.v1.ee01_explanation import _explanation_store
from sitewise.services.explanation_read_service import ExplanationReadService
from sqlalchemy import create_engine
plan=json.loads(m['PLAN'].read_text(encoding='utf-8-sig'));actor,who,ee,_=m['components'](plan);out=m['PLAN'].parent/'explanation_live_technical'
qid='4ce6bf30-c414-562c-a23c-46ca329515f3'
i=json.loads((out/(qid+'.input.json')).read_text(encoding='utf-8'));receipt=json.loads((out/(qid+'.receipt.json')).read_text());raw=(out/(qid+'.provider-response.json')).read_bytes();ledger=receipt['runner']
assert hashlib.sha256(raw).hexdigest()==ledger['response_sha256']
envelope=json.loads(raw);candidate=json.loads(envelope['choices'][0]['message']['content'])
assert candidate==receipt['candidate'] and envelope['model']==MODEL
assert envelope['choices'][0]['finish_reason']=='stop'
request_hash=digest({'messages':i['messages'],'model':MODEL,'schema':i['schema'],'mode':'json_schema'})
assert request_hash==ledger['request_sha256']
engine=create_engine(m['settings'].project1_runtime_database_url.get_secret_value(),hide_parameters=True)
with Session(engine) as s:
 PostgresAttemptLedger(engine,actor,UUID(ledger['run_id']))._scope(s)
 row=s.execute(text('SELECT a.request_hash,a.prompt_hash,a.prompt_version,r.source_fingerprint FROM project1_ai.attempts a JOIN project1_ai.runs r ON r.id=a.run_id JOIN project1_ai.attempt_receipts rc ON rc.run_id=a.run_id AND rc.attempt_no=a.attempt_no WHERE a.run_id=:r AND a.attempt_no=:n AND a.owner_user_id=:u'),{'r':UUID(ledger['run_id']),'n':ledger['attempt_no'],'u':actor}).mappings().one()
 assert row['request_hash']==request_hash and row['prompt_hash']==ledger['prompt_sha256'] and row['source_fingerprint']==i['packet']['source_fingerprint']
class Replay:
 last_execution=ledger
 def __call__(self,packet):
  assert packet==i['packet']
  return candidate
service=Ee01ExplanationService(ee,store=_explanation_store(who),dispatch=Replay(),execution_authorized=True,authorized_prompt_version='EE01-EXPLANATION-SYNTHETIC-TECHNICAL-1',technical_interpretation=True,report_sections=('R12',))
result=service.explain(actor,UUID(plan['assessment_id']),UUID(plan['campaign_id']),UUID(i['snapshot_id']),task_mode='CLAIM_EXPLANATION',claim_ids=[],context_hash=i['context_hash'],question_id='v7:'+qid)
result['database_readback']=ExplanationReadService(ee,_explanation_store(who)).read(actor,UUID(plan['assessment_id']),UUID(plan['campaign_id']),UUID(i['snapshot_id']),'v7:'+qid,expected_context_hash=i['context_hash'])
result['validation_replayed']=True;result['new_provider_calls']=0
(out/(qid+'.validated-replay.json')).write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
print('Original real response persisted after correcting EE-01 identifier false positive:',result['result_id'],'new cloud calls: 0')
