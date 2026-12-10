import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

e = create_engine(settings.database_url)
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
TAB = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

with e.connect() as c:
    for t in ('users', 'user_tokens'):
        cols = [r[0] for r in c.execute(text("""
            select column_name from information_schema.columns
            where table_schema='public' and table_name=:t order by ordinal_position"""),
            {'t': t})]
        print(f'{t}: {cols}')

    print('\n--- m2_assessments owner distribution ---')
    for r in c.execute(text("""
            select owner_user_id, count(*) from public.m2_assessments
            group by 1 order by 2 desc""")).fetchall():
        print(' ', r[0], r[1])

    # Which email owns the assessments?
    print('\n--- users table sample ---')
    for r in c.execute(text("select * from public.users limit 5")).mappings().all():
        print(' ', {k: (v if k not in ('password_hash', 'hashed_password') else '<redacted>')
                    for k, v in r.items()})
