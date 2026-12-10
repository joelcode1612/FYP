import sys
from pathlib import Path
sys.path.insert(0,str(Path('backend/src').resolve()))
from sqlalchemy import create_engine,text
env={}
for line in Path('backend/.env').read_text(encoding='utf-8').splitlines():
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,_,v=line.partition('='); env[k.strip()]=v.strip().strip('"').strip("'")
e=create_engine(env.get('DATABASE_URL') or env.get('M2_DATABASE_URL'))
owner='f56fa3fa-6dde-4176-92e5-d8a460aafd01'
with e.connect() as c:
    print('roles present:')
    for r in c.execute(text("select lower(role), account_status, count(*) from public.users group by 1,2 order by 1")):
        print('  ',r)
    from sitewise.services.cq_distribution import eligible_respondent_ids, ELIGIBLE_ROLES
    print('\nELIGIBLE_ROLES:',ELIGIBLE_ROLES)
    ids=eligible_respondent_ids(c,owner_user_id=owner)
    print('eligible respondents that would receive an invitation:',len(ids))
    for uid in ids:
        row=c.execute(text("select user_id,email,role,account_status from public.users where user_id=:u"),{'u':uid}).mappings().first()
        print('  ',uid,row['role'],row['account_status'],row['email'])
