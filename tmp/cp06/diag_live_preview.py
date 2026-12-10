"""Live check: does the running server accept the exact abandon call that failed?

Read-only (execution-preview is a manifest, it dispatches nothing). If this still
returns 409 BINDING_MISMATCH the process is holding the pre-fix module in memory
and needs a restart; if it returns 200 the fix is live.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, 'src')

import httpx
from sqlalchemy import create_engine, text

from sitewise.core.config import settings

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
token = Path('../tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
e = create_engine(settings.database_url)
with e.connect() as c:
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': A}).one()

base = f'http://127.0.0.1:8090/api/v1/m2/assessments/{A}/qg-v7'
h = {'Authorization': f'Bearer {token}'}

res = httpx.get(f'{base}/generation-status',
                params={'confirmation_id': str(conf), 'context_id': str(ctx)},
                headers=h, timeout=30)
print('status HTTP', res.status_code)
status = res.json()
if res.status_code != 200:
    print(json.dumps(status, indent=2)[:500])
ids = status.get('blocking_unknown_authorization_ids') or []
print('status field :', status.get('status'), 'unresolved:', status.get('unresolved'))
print('blocking ids reported by the live server:', len(ids))
if not ids:
    raise SystemExit('no blocking ids from the live server; refusing to build an empty acknowledgement')

body = {'objective_ids': ['O01', 'O02', 'O03', 'O04', 'O05', 'O06'],
        'quantity': 10,
        'recovery_acknowledgement': {
            'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
            'authorization_ids': ids}}
r = httpx.post(f'{base}/execution-preview', json=body, headers=h, timeout=60)
print('HTTP', r.status_code)
if r.status_code == 200:
    d = r.json()
    m = d.get('manifest') or {}
    print('ready_for_consent    :', d.get('ready_for_consent'))
    print('requests             :', len(m.get('requests') or []))
    print('calls                :', len(m.get('calls') or []))
    print('requested_questions  :', m.get('requested_question_count'))
    print('cumulative ceiling   :', m.get('cumulative_dispatch_ceiling'))
    print('prior reserved       :', m.get('prior_reserved_dispatches'))
else:
    print(json.dumps(r.json(), indent=2)[:800])
