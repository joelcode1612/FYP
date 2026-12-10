"""Read-only: which assessment actually shows 7 unconfirmed dispatches?

The Stage 4 panel renders `blocking_unknown_authorization_ids.length`, not the raw
count of unknown-outcome runs. An assessment with 8 unknown runs where one was
already acknowledged shows 7. So the screen identity has to be resolved on the
blocking count, computed by the same reader the API uses.
"""
import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings
from sitewise.services import qg_generation_status as status

e = create_engine(settings.database_url)

with e.connect() as c:
    rows = c.execute(text("""
        select distinct a.assessment_id, a.issued_by
        from public.m2_qg_authorizations a
        order by a.assessment_id""")).fetchall()

print(f'{len(rows)} assessments with QG authorizations\n')
print(f'{"assessment":38} {"blocking":>8} {"pending":>8} {"persisted":>9}  status')
print('-' * 82)

seven = []
for aid, owner in rows:
    with e.connect() as c:
        last = c.execute(text("""
            select confirmation_id, context_id from public.m2_qg_authorizations
            where assessment_id=:a and issued_by=:u
            order by issued_at desc limit 1"""), {'a': aid, 'u': owner}).fetchone()
    if not last:
        continue
    try:
        r = status.read(e, actor_id=owner, assessment_id=aid,
                        confirmation_id=last[0], context_id=last[1])
    except Exception as exc:  # noqa: BLE001 - diagnostic sweep
        print(f'{aid}  read failed: {type(exc).__name__}: {exc}')
        continue
    blocking = len(r.get('blocking_unknown_authorization_ids') or [])
    pending = len(r.get('pending_authorization_ids') or [])
    print(f'{aid}  {blocking:>8} {pending:>8} {r.get("persisted_questions", 0):>9}  {r.get("status")}')
    if blocking == 7:
        seven.append(aid)

print('\nassessments whose blocking count is exactly 7:')
for a in seven:
    print(' ', a)
