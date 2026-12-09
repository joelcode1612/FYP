import sys, json
from pathlib import Path
sys.path.insert(0, 'src')
import httpx
from sqlalchemy import create_engine, text
from sitewise.core.config import settings

ASSESSMENT = sys.argv[1] if len(sys.argv) > 1 else '5d961aa4-a1af-4425-b21e-7c7b7cbdf60a'
token = Path('../tmp/cp06/token.txt').read_text(encoding='utf-8').strip()
e = create_engine(settings.database_url)
with e.connect() as c:
    owner, = c.execute(text('SELECT owner_user_id FROM m2_assessments WHERE id=:a'), {'a': ASSESSMENT}).one()
    conf, ctx = c.execute(text('''SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1'''), {'a': ASSESSMENT}).one()
print('owner:', owner, '| confirmation:', conf, '| context:', ctx)
r = httpx.get(f'http://127.0.0.1:8090/api/v1/m2/assessments/{ASSESSMENT}/qg-v7/generation-status',
              params={'confirmation_id': str(conf), 'context_id': str(ctx)},
              headers={'Authorization': f'Bearer {token}'}, timeout=30)
print('HTTP', r.status_code)
if r.status_code != 200:
    print(r.text[:600]); sys.exit(0)
d = r.json()
print('status            :', d.get('status'))
print('unresolved        :', d.get('unresolved'))
print('has blocking ids  :', 'blocking_unknown_authorization_ids' in d)
print('blocking ids      :', d.get('blocking_unknown_authorization_ids'))
print('pending ids       :', d.get('pending_authorization_ids'))
print('persisted_questions:', d.get('persisted_questions'))
print('reserved          :', (d.get('dispatch_accounting') or {}).get('reserved_dispatches'))
s = d.get('generation_scope') or {}
print('scope original    :', s.get('original_requested'), '| persisted:', s.get('persisted_unique'))
print('scope eligible    :', s.get('eligible'), '| unknown:', s.get('unknown'), '| blocked:', s.get('blocked'))
print('campaign_id       :', d.get('campaign_id'))
