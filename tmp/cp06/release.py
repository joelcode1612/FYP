import sys, json
sys.path.insert(0, 'src')
from sitewise.core.config import settings
from sqlalchemy import create_engine, text
from sitewise.services import qg_generation_status as status
from sitewise.services import qg_v7_execution

ASSESSMENT = '42b28e18-f1da-4699-9e0b-03f7cdc9041a'
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text("SELECT owner_user_id FROM m2_assessments WHERE id=:a"), {'a': ASSESSMENT}).one()
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': ASSESSMENT}).one()
r = status.read(e, actor_id=owner, assessment_id=ASSESSMENT, confirmation_id=conf, context_id=ctx)
print('unresolved before:', r['unresolved'], '| reserved:', r['dispatch_accounting']['reserved_dispatches'])

OBJ = ['O01', 'O04', 'O05', 'O06']
# 1. No acknowledgement: must still refuse.
try:
    qg_v7_execution.prepare(e, actor_id=owner, assessment_id=ASSESSMENT,
                            objective_ids=OBJ, quantity=8)
    print('FAIL: prepared without acknowledgement')
except Exception as exc:
    print('without ack ->', getattr(exc, 'code', str(exc)))

# 2. With the exact acknowledgement scope: must release.
ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
       'authorization_ids': r['blocking_unknown_authorization_ids']}
p = qg_v7_execution.prepare(e, actor_id=owner, assessment_id=ASSESSMENT,
                            objective_ids=OBJ, quantity=8, recovery_acknowledgement=ack)
m = p['manifest']
print('with ack   -> ready_for_consent:', p['ready_for_consent'])
print('  calls:', len(m['calls']), '| max_calls:', m['max_calls'])
print('  ceiling:', m['cumulative_dispatch_ceiling'], '| prior reserved:', m['prior_reserved_dispatches'])
print('  max_provider_calls:', m['execution_limits']['maximum_provider_calls'])
print('  rounds:', [x['round'] for x in m['rounds']])
print('  manifest_sha256:', p['manifest_sha256'])
print('  objectives:', m['selected_objective_ids'])
