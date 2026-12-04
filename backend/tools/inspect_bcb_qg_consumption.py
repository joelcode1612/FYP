"""Read-only BCB to actual legacy prompt consumption evidence."""
import runpy,json
from pathlib import Path
from uuid import UUID
runpy.run_path('tools/execute_synthetic_explanations.py',run_name='load_only')
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import legacy_qg_generation as legacy
from sitewise.project1.prompts import PROMPTS
out=Path('var/bcb_qg_consumption_20261203');owner=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56');aid=UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119')
rows=[]
for oid in ['O01','O02','O03','O04','O05','O06']:
 source,provenance=legacy.build_input(get_m2_engine(),actor_id=owner,assessment_id=aid,objective_ids=[oid])
 hold=legacy.request_hold(source,oid,'VALIDATION')
 legacy.scope_request_input(source,oid,'VALIDATION')
 payload=source.payload
 payload['individual_request']={'question_purpose':'VALIDATION','measurement_intent':legacy.INTENTS[oid][0][1],'maximum_questions':1}
 prompt=PROMPTS[legacy.PROMPT_KEY]
 from sitewise.project1.qg_fixed_options import CompactFixedOptionCandidate
 messages=prompt.messages(payload,CompactFixedOptionCandidate.model_json_schema())
 (out/(oid+'_AFTER_INPUT.json')).write_text(json.dumps({'status':'PREPARED_NOT_DISPATCHED','hold':hold,'provenance':provenance,'input':payload,'messages':messages},indent=2,default=str,ensure_ascii=False),encoding='utf-8')
 rows.append({'objective_id':oid,'hold':hold,'ready':payload['measurement_readiness'].get('ready'),
     'fact_count':len(payload['confirmed_facts']['facts']),'prompt_version':prompt.version,
     'serialized_bytes':len(json.dumps(messages,ensure_ascii=False).encode())})
 print(rows[-1])
(out/'AFTER_READINESS.json').write_text(json.dumps(rows,indent=2))

# Use the actual planning entry point too; it reads authority but issues no
# generation permissions, consent, execution attempts or provider requests.
requests,held=legacy.prepare_requests(get_m2_engine(),actor_id=owner,assessment_id=aid,
    objective_ids=['O01','O02','O03','O04','O05','O06'],quantity=12,
    question_counts={o:2 for o in ['O01','O02','O03','O04','O05','O06']})
actual=[]
for source,provenance,info in requests:
    prompt=PROMPTS[legacy.PROMPT_KEY]
    value={'status':'PREPARED_NOT_DISPATCHED','provenance':provenance,'request':info,
        'input':source.model_dump(),'messages':prompt.messages(source.model_dump(),CompactFixedOptionCandidate.model_json_schema())}
    (out/(info['objective_id']+'_'+info['purpose']+'_AFTER_REQUEST.json')).write_text(json.dumps(value,indent=2,default=str,ensure_ascii=False),encoding='utf-8')
    actual.append(info)
(out/'ACTUAL_PLANNER_READINESS.json').write_text(json.dumps({'requests':actual,'held':held},indent=2))
print('Actual planner (not dispatched):',len(requests),'prepared;',held)

