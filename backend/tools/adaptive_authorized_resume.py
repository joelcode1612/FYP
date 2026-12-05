"""One owner-authorized resume using existing consent/generator; never auto-rerun."""
import json
from pathlib import Path
from uuid import UUID,uuid4
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT,COUNTS
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import qg_v7_execution as consent, qg_generation_status as status
from sitewise.services import legacy_qg_generation as generator

OUT=ROOT/'backend/reports/cp_report05_20261205/AUTHORIZED_RESUME_EXECUTION.json'

def save(value):OUT.write_text(json.dumps(value,indent=2,default=str),encoding='utf-8')

if __name__=='__main__':
    if OUT.exists():raise RuntimeError('RESUME_ALREADY_RECORDED_RECONCILE_DO_NOT_REDISPATCH')
    engine=get_m2_engine()
    binding=dict(actor_id=OWNER,assessment_id=ASSESSMENT,
        confirmation_id=UUID('233b6055-9713-4ba2-b39c-4103fe4a9776'),
        context_id=UUID('e734416b-728f-565b-a487-4012a1303bfc'))
    before=status.read(engine,**binding)
    assert before['dispatch_accounting']['reserved_dispatches']==10
    ids=sorted(x['authorization_id'] for x in before['attempts'] if x.get('reason')=='E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN')
    assert len(ids)==7
    ack={'decision':'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
        'owner_user_id':str(OWNER),'assessment_id':str(ASSESSMENT),
        'confirmation_id':str(binding['confirmation_id']),'context_id':str(binding['context_id']),
        'revision':14,'authorization_ids':ids,'cumulative_dispatch_ceiling':33,
        'authority_source':'OWNER_EXPLICIT_CHAT_DIRECTIVE_2026_12_05',
        'historical_attempts_remain_consumed':True,'unknown_costs_remain_unknown':True}
    plan=dict(actor_id=OWNER,assessment_id=ASSESSMENT,objective_ids=list(COUNTS),
        quantity=11,question_counts=COUNTS,output_token_limit=4000,recovery_acknowledgement=ack)
    preview=consent.prepare(engine,**plan)
    assert preview['ready_for_consent'] and not preview['manifest']['held']
    assert preview['manifest']['max_calls']==23
    assert len([c for c in preview['manifest']['calls'] if c['round']==0])==11
    record={'phase':'PREVIEW_VERIFIED','before':before,'preview':preview,'new_dispatches_requested':False}
    save(record)
    record['consent']=consent.grant(engine,**plan,model=preview['manifest']['calls'][0]['model'],
        manifest_sha256=preview['manifest_sha256'],granted=True,request_id=uuid4())
    record['after_acknowledgement']=status.read(engine,**binding)
    save(record)
    assert not record['after_acknowledgement']['unresolved']
    assert record['after_acknowledgement']['unknown_provider_outcomes']==7
    assert record['after_acknowledgement']['dispatch_accounting']['consumed_reservations']==10
    record.update(phase='DISPATCH_REQUESTED',new_dispatches_requested=True)
    save(record)
    generator.MAX_CONCURRENCY=2
    try:
        record['generation']=generator.generate(engine,**binding,objective_ids=list(COUNTS),
            quantity=11,question_counts=COUNTS,output_token_limit=4000,
            model=preview['manifest']['calls'][0]['model'])
        record['phase']='GENERATION_RETURNED'
    except Exception as error:
        record['phase']='GENERATION_EXCEPTION_DO_NOT_RETRY'
        record['error_type']=type(error).__name__
        record['error_code']=str(error)
    record['status_after']=status.read(engine,**binding)
    save(record)
    print(json.dumps({'phase':record['phase'],'status':record['status_after']['status'],
        'saved_questions':record['status_after']['persisted_questions'],
        'accounting':record['status_after']['dispatch_accounting']},default=str))
