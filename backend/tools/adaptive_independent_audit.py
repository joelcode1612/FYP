"""Read-only delivery evidence while provider reconciliation is pending."""
import json
import sys
from pathlib import Path
from uuid import UUID
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/src'))
sys.path.insert(0,str(ROOT/'backend/tools'))
from adaptive_delivery_preflight import OWNER, ASSESSMENT
from sitewise.db.m2_session import get_m2_engine
from sitewise.services.qg_generation_status import read, runtime_implementation
from sitewise.services.legacy_qg_generation import prepare_requests
from sitewise.services.confirmed_question_pool import baseline_questions

OUT=ROOT/'backend/reports/cp_report05_20261205'
CAMPAIGN='74918940-b4c5-4b67-968b-ce0f94d7b06a'

def main():
    engine=get_m2_engine()
    requests,held=prepare_requests(engine,actor_id=OWNER,assessment_id=ASSESSMENT,
                                  objective_ids=['O01'],quantity=1)
    if held or len(requests)!=1:raise RuntimeError('READ_ONLY_PLAN_HELD')
    source,provenance,_=requests[0]
    if provenance['revision']!=14:raise RuntimeError('REVISION_CHANGED')
    status=read(engine,actor_id=OWNER,assessment_id=ASSESSMENT,
        confirmation_id=UUID(provenance['confirmation_id']),context_id=UUID(provenance['context_id']))
    catalogue=json.loads((ROOT/'backend/src/sitewise/cq_successor/data/governed_q01_q13_preview.json').read_text())
    from sitewise.project1.qg_v7_input import customer_bank_questions
    bank,bank_metadata=customer_bank_questions()
    sealed_matches=all(any(q.question_id==p['question_id'] and q.stem==p['stem']
        and [o.code for o in q.options]==p['codes'] for q in bank) for p in catalogue['questions'])
    folder=ROOT/'backend/var/legacy_qg_individual'/str(ASSESSMENT)/CAMPAIGN
    responses=[]
    for slot in ('1','3','4'):
        envelope=json.loads((folder/slot/'provider_response.json').read_text())
        choice=envelope['choices'][0];message=choice['message']
        responses.append({'slot':slot,'provider_id':envelope['id'],
            'finish_reason':choice['finish_reason'],'usage':envelope.get('usage'),
            'answer_characters':len(message.get('content') or ''),
            'reasoning_characters':len(message.get('reasoning_content') or '')})
    request=json.loads((folder/'1/request.json').read_text())
    candidate=json.loads((folder/'1/candidate.json').read_text())
    schema=request['payload']['response_format']['json_schema']['schema']
    result={'at_utc':datetime.now(timezone.utc).isoformat(),'cloud_calls_this_audit':0,
        'database_mutations':False,'binding':provenance,
        'semantic_attributes':source.payload['semantic_attributes'],'status':status,
        'runtime_source':runtime_implementation(),
        'historical_output_evidence':responses,
        'citation_failure':{'actual_candidate_fields':list(candidate),
            'used_confirmed_facts_present':'used_confirmed_facts' in candidate,
            'historical_schema_required':schema['required'],
            'actual_rejected_candidate':candidate},
        'fixed_catalogue':catalogue,'fixed_projection':baseline_questions(),
        'sealed_bank_metadata':bank_metadata,'sealed_bank_matches_preview':sealed_matches}
    (OUT/'INDEPENDENT_IMPLEMENTATION_AUDIT.json').write_text(json.dumps(result,indent=2,default=str),encoding='utf-8')
    print(json.dumps({'revision':provenance['revision'],'status':status['status'],
        'accounting':status['dispatch_accounting'],'fixed_count':len(catalogue['questions']),
        'fixed_authorized_count':sum(q['authorized'] for q in result['fixed_projection']),
        'semantic_attributes':result['semantic_attributes']},indent=2))

if __name__=='__main__':main()
