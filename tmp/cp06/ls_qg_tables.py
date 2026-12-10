import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

e = create_engine(settings.database_url)
with e.connect() as c:
    for r in c.execute(text("""
            select table_name from information_schema.tables
            where table_schema='public' and table_name like '%qg%'
            order by 1""")).fetchall():
        print(r[0])
