import sys
sys.path.insert(0, 'src')
from sitewise.core.config import settings
from sqlalchemy import create_engine, text
from sitewise.services import qg_generation_status as status, qg_v7_execution as ex

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text("SELECT owner_user_id FROM m2_assessments WHERE id=:a"), {'a':A}).one()
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a':A}).one()
r = status.read(e, actor_id=owner, assessment_id=A, confirmation_id=conf, context_id=ctx)
ack = {'decision':'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
       'authorization_ids': r['blocking_unknown_authorization_ids']}
OBJ = ['O01','O02','O04','O05','O06']
for q in (10, 8, 7, 5):
    try:
        p = ex.prepare(e, actor_id=owner, assessment_id=A, objective_ids=OBJ,
                       quantity=q, recovery_acknowledgement=ack)
        m = p['manifest']
        print(f'quantity={q:>2} -> OK  calls={len(m["calls"])} ceiling={m.get("cumulative_dispatch_ceiling")} requests={len(m["requests"])}')
    except Exception as exc:
        print(f'quantity={q:>2} -> {getattr(exc,"code",str(exc))}')
