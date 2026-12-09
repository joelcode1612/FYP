import sys, json
from pathlib import Path
sys.path.insert(0, 'src')
import httpx
from sqlalchemy import create_engine, text
from sitewise.core.config import settings
A = sys.argv[1]
token = Path('../tmp/cp06/token.txt').read_text(encoding='utf-8').strip()
e = create_engine(settings.database_url)
with e.connect() as c:
    conf, ctx = c.execute(text('''SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1'''), {'a': A}).one()
r = httpx.get(f'http://127.0.0.1:8090/api/v1/m2/assessments/{A}/qg-v7/generation-status',
              params={'confirmation_id': str(conf), 'context_id': str(ctx)},
              headers={'Authorization': f'Bearer {token}'}, timeout=30)
d = r.json()
print('keys:', sorted(d.keys()))
print('accounting:', json.dumps(d.get('accounting'), indent=2)[:600])
print('attempts:', len(d.get('attempts') or []))
print('recovery-ish:', {k: d.get(k) for k in ('campaign_id','recovery_rounds_used','yield','status_basis')})
