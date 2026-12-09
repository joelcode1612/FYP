import sys, json
sys.path.insert(0, 'src')
from sitewise.core.config import settings
from sqlalchemy import create_engine, text
from sitewise.services import qg_generation_status as status

ASSESSMENT = '42b28e18-f1da-4699-9e0b-03f7cdc9041a'
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text("SELECT owner_user_id FROM m2_assessments WHERE id=:a"),
                       {'a': ASSESSMENT}).one()
print('owner:', owner)
with e.connect() as c:
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': ASSESSMENT}).one()
print('confirmation:', conf, 'context:', ctx)
r = status.read(e, actor_id=owner, assessment_id=ASSESSMENT,
                confirmation_id=conf, context_id=ctx)
print(json.dumps({k: v for k, v in r.items() if k not in ('attempts', 'generation_scope')},
                 indent=2, default=str))
print('blocking ids:', r['blocking_unknown_authorization_ids'])
print('pending ids :', r['pending_authorization_ids'])
