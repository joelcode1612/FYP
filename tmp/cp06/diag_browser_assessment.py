"""Read-only: tie the browser's screen to a real assessment UUID.

The owner reported "7 unconfirmed" on the Stage 4 screen for MD-00510. Before
attributing the 7 blocking unknown outcomes to 696d4b6c I need to know that
696d4b6c *is* MD-00510, otherwise the diagnosis describes a different record.
"""
import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

UNKNOWN_SQL = """
    select count(*) from public.m2_qg_v7_runs r
    join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
    where a.assessment_id=:a and coalesce(r.receipt_json->>'reason','') like '%OUTCOME_UNKNOWN%'
"""

e = create_engine(settings.database_url)

with e.connect() as c:
    cols = [r[0] for r in c.execute(text("""
        select column_name from information_schema.columns
        where table_schema='public' and table_name='m2_assessments'
        order by ordinal_position"""))]
    print('columns:', cols)

    ref = next((x for x in ('public_id', 'display_id', 'reference', 'assessment_code', 'code')
                if x in cols), None)
    print('reference column:', ref)

    order = 'created_at desc' if 'created_at' in cols else 'id'
    sel = f"id, owner_user_id, coalesce({ref}::text,'') as ref" if ref else "id, owner_user_id, '' as ref"
    rows = c.execute(text(
        f"select {sel} from public.m2_assessments order by {order} nulls last limit 40")).fetchall()

    print('\n--- assessments with unknown-outcome dispatches ---')
    for r in rows:
        n = c.execute(text(UNKNOWN_SQL), {'a': r[0]}).scalar()
        if n:
            print(f'  {r[0]}  ref={r[2]!r}  unknown={n}')

    print('\n--- the record named in the report ---')
    print(' ', c.execute(text(f"select {sel} from public.m2_assessments where id=:a"),
                         {'a': '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'}).fetchone())

    if ref:
        print('\n--- assessments whose reference contains 00510 ---')
        for r in c.execute(text(
                f"select id, owner_user_id, {ref}::text from public.m2_assessments "
                f"where {ref}::text like '%00510%'")).fetchall():
            print(' ', r)
