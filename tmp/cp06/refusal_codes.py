"""Prove the refusals are now distinguishable through the API.

Read-only: execution-preview computes a manifest and writes nothing, and these
calls are refused before any plan is produced.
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
h = {'Authorization': f'Bearer {token}'}
base = f'http://127.0.0.1:8090/api/v1/m2/assessments/{A}/qg-v7'
e = create_engine(settings.database_url)

with e.connect() as c:
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': A}).one()

st = httpx.get(f'{base}/generation-status',
               params={'confirmation_id': str(conf), 'context_id': str(ctx)},
               headers=h, timeout=30).json()
ids = st.get('blocking_unknown_authorization_ids') or []
print(f'blocking now: {len(ids)}')

base_body = {'objective_ids': ['O01', 'O02', 'O03', 'O04', 'O05', 'O06'], 'quantity': 10,
             'model': 'deepseek-v4.1-flash:free'}

cases = [
    ('partial scope (stale id list)', {
        'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
        'authorization_ids': ids[:max(1, len(ids) - 1)]}),
    ('wrong decision literal', {
        'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
        'authorization_ids': ids}),
    ('impossible ceiling', {
        'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
        'authorization_ids': ids, 'cumulative_dispatch_ceiling': 7}),
]

# The binding fields (owner/assessment/confirmation/context/revision) are not on
# the HTTP model at all -- ``RecoveryAcknowledgement`` forbids extra keys -- so
# BINDING_MISMATCH is only reachable from an internal caller. That is itself the
# reason it must not share a code with the scope check.

for label, ack in cases:
    body = {**base_body, 'recovery_acknowledgement': ack}
    if label == 'wrong decision literal':
        body['recovery_acknowledgement']['decision'] = 'ABANDON_EVERYTHING'
    r = httpx.post(f'{base}/execution-preview', json=body, headers=h, timeout=120)
    try:
        d = r.json()
    except Exception:
        d = r.text[:200]
    print(f'\n{label}: HTTP {r.status_code}')
    print('  ', json.dumps(d)[:420])
