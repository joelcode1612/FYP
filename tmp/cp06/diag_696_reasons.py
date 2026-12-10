import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

e = create_engine(settings.database_url)
A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
with e.connect() as c:
    rows = c.execute(text("""
        select a.authorization_id, a.objective_id, a.consumed_at,
               r.run_id, r.receipt_json->>'reason' as reason
        from public.m2_qg_authorizations a
        left join public.m2_qg_v7_runs r on r.qg_authorization_id=a.authorization_id
        where a.assessment_id=:a
        order by a.issued_at, a.authorization_id"""), {'a': A}).fetchall()

print(f'{len(rows)} authorizations on {A}\n')
for r in rows:
    reason = r[4] or '(no run)'
    flag = 'UNKNOWN ' if 'OUTCOME_UNKNOWN' in reason else '        '
    print(f'{flag}{r[0]}  {r[1]}  consumed={bool(r[2])}  {reason}')
