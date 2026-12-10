import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

e = create_engine(settings.database_url)
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'

with e.connect() as c:
    cols = [r[0] for r in c.execute(text("""
        select column_name from information_schema.columns
        where table_schema='public' and table_name='user_tokens'
        order by ordinal_position"""))]
    print('user_tokens columns:', cols)
    n = c.execute(text("select count(*) from public.user_tokens")).scalar()
    print('rows:', n)
    rows = c.execute(text("select * from public.user_tokens limit 3")).mappings().all()
    for r in rows:
        print({k: (str(v)[:40] + '...' if isinstance(v, str) and len(str(v)) > 40 else v)
               for k, v in r.items()})
    # any token bound to the owner?
    if 'user_id' in cols:
        own = c.execute(text("select count(*) from public.user_tokens where user_id=:u"),
                        {'u': OWNER}).scalar()
        print('tokens for the assessment owner:', own)
