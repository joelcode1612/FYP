"""Reproduce the client's *exact* abandon call for 696d4b6c.

The notifier derives the objective list from the campaign rounds and passes
`quantity: requested`, where `requested` is the outstanding slot count when that
is larger than the objective count. That is not the same thing as the number of
requests `prepare_requests` can build, and `prepare()` raises
QG_RECOVERY_ACKNOWLEDGEMENT_BINDING_MISMATCH when `quantity > len(request_details)`.
"""
import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings
from sitewise.services import qg_generation_status as status, qg_v7_execution as ex

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text("SELECT owner_user_id FROM m2_assessments WHERE id=:a"), {'a': A}).one()
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': A}).one()

r = status.read(e, actor_id=owner, assessment_id=A, confirmation_id=conf, context_id=ctx)
ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
       'authorization_ids': r['blocking_unknown_authorization_ids']}
print('blocking ids supplied :', len(ack['authorization_ids']))
print('outstanding           :', r['generation_scope']['outstanding'])

# What the notifier actually builds: every objective named by any round verdict.
report = r.get('campaign') or {}
objs = []
for rnd in reversed(report.get('rounds') or []):
    for v in rnd.get('verdicts') or []:
        oid = str(v.get('objective_id') or '').strip()
        if oid and oid not in objs:
            objs.append(oid)
objs.sort()
print('objectives from rounds:', objs)

if not objs:
    objs = ['O01', 'O02', 'O03', 'O04', 'O05', 'O06']
    print('fallback objectives   :', objs)

outstanding = report.get('remaining') or r['generation_scope']['outstanding']
requested = max(outstanding, len(objs)) if outstanding > 0 else len(objs)
print('requested (quantity)  :', requested)
print()

for q in (requested, len(objs), outstanding):
    try:
        p = ex.prepare(e, actor_id=owner, assessment_id=A, objective_ids=objs,
                       quantity=q, recovery_acknowledgement=ack)
        m = p['manifest']
        print(f'quantity={q:>2} objs={len(objs)} -> OK  requests={len(m["requests"])} '
              f'calls={len(m["calls"])} ceiling={m.get("cumulative_dispatch_ceiling")}')
    except Exception as exc:  # noqa: BLE001 - diagnostic
        print(f'quantity={q:>2} objs={len(objs)} -> REFUSED {getattr(exc, "code", exc)}')
