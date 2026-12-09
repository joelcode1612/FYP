import sys, json
sys.path.insert(0, 'src')
from sitewise.core.config import settings
from sqlalchemy import create_engine, text
from sitewise.services import qg_generation_status as status

ASSESSMENT = '42b28e18-f1da-4699-9e0b-03f7cdc9041a'
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text("SELECT owner_user_id FROM m2_assessments WHERE id=:a"), {'a': ASSESSMENT}).one()
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': ASSESSMENT}).one()
r = status.read(e, actor_id=owner, assessment_id=ASSESSMENT, confirmation_id=conf, context_id=ctx)
s = r.get('generation_scope') or {}
print('status:', r['status'], '| unresolved:', r['unresolved'])
print('scope original:', s.get('original_requested'), '| persisted:', s.get('persisted_unique'),
      '| outstanding:', s.get('outstanding'))
print('scope eligible:', s.get('eligible'), '| unknown:', s.get('unknown'),
      '| blocked:', s.get('blocked'), '| terminal:', s.get('terminal'))
print('eligible slots:', [(x['objective_id'], x['purpose'], x['ordinal']) for x in s.get('eligible_slots') or []])
print('outstanding dispositions:', sorted({(x['disposition'], x['category']) for x in s.get('outstanding_slots') or []}))
