import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

OWNER = 'f56fa3fa-6dde-4176-92e5-d8a460aafd01'
e = create_engine(settings.database_url)

with e.connect() as c:
    rows = c.execute(text("""
        select a.assessment_id,
               (select count(*) from public.m2_qg_v7_questions q
                 join public.m2_qg_v7_runs r on r.run_id=q.run_id
                 join public.m2_qg_authorizations x on x.authorization_id=r.qg_authorization_id
                 where x.assessment_id=a.assessment_id) questions
        from public.m2_qg_authorizations a
        where a.issued_by=:u
        group by a.assessment_id
        order by questions desc"""), {'u': OWNER}).fetchall()
    print('assessments owned by the owner, with question counts:')
    for aid, q in rows:
        print(f'  {aid}  questions={q}')
