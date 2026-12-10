import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

e = create_engine(settings.database_url)
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
TAB = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

with e.connect() as c:
    tables = [r[0] for r in c.execute(text("""
        select table_name from information_schema.tables
        where table_schema='public' and (table_name like '%user%' or table_name like '%account%')
        order by 1"""))]
    print('user-ish tables:', tables)

    for t in tables:
        cols = [r[0] for r in c.execute(text("""
            select column_name from information_schema.columns
            where table_schema='public' and table_name=:t"""), {'t': t})]
        if 'id' not in cols:
            continue
        try:
            row = c.execute(text(f"select * from public.{t} where id=:i"),
                            {'i': OWNER}).mappings().first()
        except Exception:
            continue
        if row:
            print(f'\n--- {t} row for owner ---')
            for k, v in row.items():
                if k in ('password_hash', 'hashed_password'):
                    v = '<redacted>'
                print(f'  {k}: {v}')

    print('\n--- is the tab token a different user? ---')
    for t in tables:
        cols = [r[0] for r in c.execute(text("""
            select column_name from information_schema.columns
            where table_schema='public' and table_name=:t"""), {'t': t})]
        if 'id' not in cols:
            continue
        try:
            row = c.execute(text(f"select id, email from public.{t} where id=:i"),
                            {'i': TAB}).mappings().first()
        except Exception:
            continue
        if row:
            print(f'  {t}: {row["id"]} {row["email"]}')
