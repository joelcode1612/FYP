"""Owner-authorized bounded continuation through the existing generator."""
import json
from uuid import UUID,uuid4
from adaptive_delivery_preflight import ROOT,OWNER,ASSESSMENT
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import qg_v7_execution as consent,qg_generation_status as status,legacy_qg_generation as generator

OUT=ROOT/'backend/reports/cp_report05_20261205/REVISED_45_EXECUTION.json'
def save(r):OUT.write_text(json.dumps(r,indent=2,default=str),encoding='utf-8')

if __name__=='__main__':
    if OUT.exists():raise RuntimeError('EXISTING_EXECUTION_REQUIRES_READBACK_NOT_REDISPATCH')
    engine=get_m2_engine()
    binding=dict(actor_id=OWNER,assessment_id=ASSESSMENT,
        confirmation_id=UUID('233b6055-9713-4ba2-b39c-4103fe4a9776'),context_id=UUID('e734416b-728f-565b-a487-4012a1303bfc'))
    before=status.read(engine,**binding)
    assert before['dispatch_accounting']['consumed_reservations']==30
    ids=sorted(a['authorization_id'] for a in before['attempts'] if a.get('reason')=='E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN')
    assert len(ids)==8 and '1b70c4f7-22f9-4734-912f-d84e16e1ee0f' in ids
    ack=dict(before['active_recovery_acknowledgement'])
    ack.update(authorization_ids=ids,cumulative_dispatch_ceiling=45,
        authority_source='OWNER_REVISED_EXECUTION_AUTHORIZATION_45_TOTAL_30_CONSUMED',
        historical_consumed_dispatches_at_decision=30,maximum_generation_slots=11)
    counts=dict(O01=1,O03=1,O04=1,O05=1,O06=2,AO01=2,AO03=2)
    purposes={o:['VALIDATION']*n for o,n in counts.items()}
    purposes.update(O03=['EXPLORATION'],O06=['VALIDATION','EXPLORATION'],
        AO01=['EXPLORATION','VALIDATION'],AO03=['VALIDATION','EXPLORATION'])
    plan=dict(actor_id=OWNER,assessment_id=ASSESSMENT,objective_ids=list(counts),quantity=10,
        question_counts=counts,request_purposes=purposes,output_token_limit=4000,
        recovery_acknowledgement=ack)
    preview=consent.prepare(engine,**plan)
    assert preview['ready_for_consent'] and not preview['manifest']['held']
    assert preview['manifest']['max_calls']==15 and preview['manifest']['prior_reserved_dispatches']==30
    assert len([c for c in preview['manifest']['calls'] if c['round']==0])==10
    record={'phase':'PREVIEW_VERIFIED','preview':preview,'before':before}
    save(record)
    record['consent']=consent.grant(engine,**plan,model=preview['manifest']['calls'][0]['model'],
        manifest_sha256=preview['manifest_sha256'],granted=True,request_id=uuid4())
    record['after_acknowledgement']=status.read(engine,**binding)
    assert not record['after_acknowledgement']['unresolved']
    assert record['after_acknowledgement']['acknowledged_unavailable_outputs']==8
    save(record)
    common=('Correct only the previously rejected defect; preserve the admitted construct and facts. '
        'Return used_confirmed_facts and denominator_specification. Use one substantive response base: '
        'write "Codes CODE_A, CODE_B are in the substantive denominator; codes CODE_X, CODE_Y are excluded and reported separately." '
        'List every actual code exactly once in these two groups. Refusal and cannot-judge are non-substantive; '
        'a substantive NONE, neither or equal preference is not nonresponse. Do not confuse a numerator or later subgroup base with this item denominator. '
        'Order ordinal degrees from lowest to highest, then append non-substantive options. Do not claim sampling verified membership.')
    feedback={o:common for o in counts}
    feedback['O03']+=' This is the admitted price-INFORMATION EXPLORATION slot: ask which price/mandatory-charge information is needed before judging value. No exact-offer acceptability, price amounts or willingness-to-pay is authorized; lack of an exact offer is not a missing prerequisite for this exploratory information-preference item.'
    feedback['O06']+=' The VALIDATION item must measure concept interest within the declared office-worker segment, not another product-category preference measure. The EXPLORATION item classifies self-reported membership, including substantive non-members and a separate refusal; use the whole substantive classification base, not a member-only denominator. Link interest to membership later within the same session.'
    feedback['AO01']+=' For VALIDATION explicitly compare this concept to the respondents own usual alternative for the declared social-visit occasion; include no usual alternative, neither and uncertainty without a market-share claim. EXPLORATION identifies the usual alternative only.'
    record['phase']='DISPATCH_REQUESTED';save(record)
    generator.MAX_CONCURRENCY=2
    try:
        record['generation']=generator.generate(engine,**binding,objective_ids=list(counts),quantity=10,
            question_counts=counts,request_purposes=purposes,output_token_limit=4000,
            model=preview['manifest']['calls'][0]['model'],feedback=feedback)
        record['phase']='RETURNED'
    except Exception as error:record.update(phase='EXCEPTION_DO_NOT_RETRY',error_type=type(error).__name__,error=str(error))
    record['status_after']=status.read(engine,**binding);save(record)
    print(json.dumps({'phase':record['phase'],'status':record['status_after']['status'],
        'accounting':record['status_after']['dispatch_accounting']},default=str))
