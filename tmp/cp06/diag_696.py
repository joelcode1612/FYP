import sys, json
sys.path.insert(0, 'src')
from sitewise.core.config import settings
from sqlalchemy import create_engine, text
from sitewise.services import qg_generation_status as status

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text("SELECT owner_user_id FROM m2_assessments WHERE id=:a"), {'a':A}).one()
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a':A}).one()
r = status.read(e, actor_id=owner, assessment_id=A, confirmation_id=conf, context_id=ctx)
print('status            :', r['status'])
print('unresolved        :', r['unresolved'])
print('blocking count    :', r['blocking_unknown_provider_outcomes'])
print('blocking ids      :', len(r['blocking_unknown_authorization_ids']))
print('pending ids       :', r['pending_authorization_ids'])
print('persisted         :', r['persisted_questions'])
print('reserved          :', r['dispatch_accounting']['reserved_dispatches'])
s = r.get('generation_scope')
print('scope present     :', s is not None)
if s:
    print('  original/persisted/outstanding:', s['original_requested'], s['persisted_unique'], s['outstanding'])
    print('  eligible/unknown/blocked      :', s['eligible'], s['unknown'], s['blocked'])
    print('  outstanding slots:')
    for x in s['outstanding_slots']:
        print('   ', x['objective_id'], x['purpose'], x['ordinal'], x['disposition'], x['category'])
print('--- raw blocking ids ---')
for i in r['blocking_unknown_authorization_ids']: print('  ', i)
print('--- attempts with reason ---')
for a in r['attempts']:
    if a.get('reason'): print('  ', a['authorization_id'], a['objective_id'], a['reason'])
