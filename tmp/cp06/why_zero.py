import json
import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
e = create_engine(settings.database_url)

with e.connect() as c:
    rows = c.execute(text("""
        select r.run_id, a.objective_id, a.issued_at,
               r.receipt_json->>'reason' reason,
               r.receipt_json->>'validation_result' validation,
               r.receipt_json->>'error_type' error_type,
               r.receipt_json->>'dispatched' dispatched,
               r.receipt_json->>'cloud_attempted' cloud_attempted,
               (select count(*) from public.m2_qg_v7_questions q where q.run_id=r.run_id) qs
        from public.m2_qg_v7_runs r
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a
        order by a.issued_at desc, a.authorization_id
        limit 12"""), {'a': A}).mappings().all()

print('most recent runs:')
for r in rows:
    print(f"  {str(r['run_id'])[:8]} {r['objective_id']} reason={r['reason']!r} "
          f"val={r['validation']!r} err={r['error_type']!r} "
          f"dispatched={r['dispatched']} cloud={r['cloud_attempted']} q={r['qs']}")

print('\n--- authorizations total ---')
with e.connect() as c2:
    print(c2.execute(text("select count(*) from public.m2_qg_authorizations where assessment_id=:a"),
                     {'a': A}).scalar())
    print('--- consent consumed ---')
    print(c2.execute(text("""select count(*) from public.m2_qg_v7_execution_consents
        where assessment_id=:a and consumed_at is not null"""), {'a': A}).scalar())
