import sys, json
sys.path.insert(0, 'src')
from sitewise.core.config import settings
from sqlalchemy import create_engine, text
from sitewise.services import qg_generation_status as status
from sitewise.services import qg_v7_execution

ASSESSMENT = '42b28e18-f1da-4699-9e0b-03f7cdc9041a'
OBJ = ['O01', 'O04', 'O05', 'O06']
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text("SELECT owner_user_id FROM m2_assessments WHERE id=:a"), {'a': ASSESSMENT}).one()
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': ASSESSMENT}).one()

before = status.read(e, actor_id=owner, assessment_id=ASSESSMENT, confirmation_id=conf, context_id=ctx)
ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
       'authorization_ids': before['blocking_unknown_authorization_ids']}
preview = qg_v7_execution.prepare(e, actor_id=owner, assessment_id=ASSESSMENT,
                                  objective_ids=OBJ, quantity=8, recovery_acknowledgement=ack)
granted = qg_v7_execution.grant(e, actor_id=owner, assessment_id=ASSESSMENT, objective_ids=OBJ,
                                quantity=8, model=None,
                                manifest_sha256=preview['manifest_sha256'], granted=True,
                                request_id='9f0c1c2e-0000-4000-8000-00000000c006',
                                recovery_acknowledgement=ack)
print('granted:', granted['granted'], '| slots:', len(granted['consent_ids']),
      '| max_provider_calls:', granted['maximum_provider_calls'])

after = status.read(e, actor_id=owner, assessment_id=ASSESSMENT, confirmation_id=conf, context_id=ctx)
print('--- after grant ---')
print('status                :', after['status'])
print('unresolved            :', after['unresolved'])
print('unknown outcomes      :', after['unknown_provider_outcomes'])
print('acknowledged          :', after['acknowledged_unavailable_outputs'])
print('blocking              :', after['blocking_unknown_provider_outcomes'])
print('blocking ids          :', after['blocking_unknown_authorization_ids'])
print('reserved dispatches   :', after['dispatch_accounting']['reserved_dispatches'])
print('active ack ceiling    :', (after.get('active_recovery_acknowledgement') or {}).get('cumulative_dispatch_ceiling'))
print('persisted questions   :', after['persisted_questions'])
