import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

e = create_engine(settings.database_url)
OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
TAB = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

with e.connect() as c:
    for label, uid in (('assessment owner', OWNER), ('tab token user', TAB)):
        row = c.execute(text("""select user_id, full_name, email, role, account_status,
            email_verified, last_login from public.users where user_id=:u"""),
            {'u': uid}).mappings().first()
        print(f'{label}: {dict(row) if row else "NO ROW IN users"}')

    print('\n--- how many assessments does each of these own ---')
    for uid in (OWNER, TAB):
        n = c.execute(text("select count(*) from public.m2_assessments where owner_user_id=:u"),
                      {'u': uid}).scalar()
        print(f'  {uid}: {n}')

    print('\n--- does the tab user own 696d4b6c ---')
    print(' ', c.execute(text("""select id, owner_user_id from public.m2_assessments
        where id='696d4b6c-f035-4c95-a2b4-d41aecdf5d40'""")).fetchone())
