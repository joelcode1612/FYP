"""Record only the owner's named O05 abandonment; never dispatch."""
import json
from uuid import UUID, uuid4
from adaptive_delivery_preflight import ROOT, OWNER, ASSESSMENT
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import qg_generation_status as status, qg_v7_execution as consent

if __name__ == '__main__':
    engine = get_m2_engine()
    binding = dict(actor_id=OWNER, assessment_id=ASSESSMENT,
        confirmation_id=UUID('233b6055-9713-4ba2-b39c-4103fe4a9776'),
        context_id=UUID('e734416b-728f-565b-a487-4012a1303bfc'))
    before = status.read(engine, **binding)
    target = '0b69ca58-9976-40f3-aae1-485d7b7d664d'
    attempt = next(a for a in before['attempts'] if a['authorization_id'] == target)
    assert attempt['objective_id'] == 'O05'
    assert attempt['reason'] == 'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN'
    assert before['dispatch_accounting']['consumed_reservations'] == 43
    ack = dict(before['active_recovery_acknowledgement'])
    assert ack['cumulative_dispatch_ceiling'] == 45
    if target not in ack['authorization_ids']:
        ack['authorization_ids'] = sorted(ack['authorization_ids'] + [target])
        ack['authority_source'] = 'OWNER_EXPLICIT_NAMED_O05_ABANDONMENT_KEEP_43_CONSUMED'
        plan = dict(actor_id=OWNER, assessment_id=ASSESSMENT, objective_ids=['O05'],
            quantity=1, question_counts={'O05': 1}, request_purposes={'O05':['VALIDATION']},
            recovery_acknowledgement=ack)
        preview = consent.prepare(engine, **plan)
        consent.grant(engine, **plan, model=preview['manifest']['calls'][0]['model'],
            manifest_sha256=preview['manifest_sha256'], granted=True, request_id=uuid4())
    after = status.read(engine, **binding)
    assert after['dispatch_accounting']['consumed_reservations'] == 43
    assert target in after['active_recovery_acknowledgement']['authorization_ids']
    (ROOT/'backend/reports/cp_report05_20261205/O05_NAMED_ACKNOWLEDGEMENT.json').write_text(
        json.dumps(dict(before=before,after=after,dispatched=False),indent=2,default=str),encoding='utf-8')
    print('O05 acknowledgement persisted; consumed=43; ceiling=45; dispatched=False')
