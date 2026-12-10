"""Execute the granted recovery campaign through the real generate endpoint.

Nine dispatches on `deepseek-v4.1-flash:free` — the free tier the owner approved.
No paid model is reachable: the route rejects anything outside ALLOWED_MODELS and
every allowed id is a :free or explicitly registered variant.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, 'src')

import httpx
from sqlalchemy import create_engine, text

from sitewise.core.config import settings

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
MODEL = 'deepseek-v4.1-flash:free'
OBJECTIVES = ['O01', 'O02', 'O03', 'O04', 'O05', 'O06']
QUANTITY = 10

token = Path('../tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
h = {'Authorization': f'Bearer {token}'}
base = f'http://127.0.0.1:8090/api/v1/m2/assessments/{A}/qg-v7'
e = create_engine(settings.database_url)

with e.connect() as c:
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': A}).one()
    total_before = c.execute(text("select count(*) from public.m2_assessments")).scalar()

body = {'confirmation_id': str(conf), 'context_id': str(ctx),
        'objective_ids': OBJECTIVES, 'quantity': QUANTITY, 'model': MODEL}
print('POST generate', body)
r = httpx.post(f'{base}/generate', json=body, headers=h, timeout=900)
print('HTTP', r.status_code)
if r.status_code != 200:
    print(json.dumps(r.json(), indent=2)[:1200])
    sys.exit(1)

d = r.json()
keep = ('campaign_id', 'status', 'persisted', 'persisted_question_ids', 'requested',
        'dispatched', 'rounds_used', 'shortfall', 'recovery_rounds_used')
print('\n--- generate result ---')
for k in keep:
    if k in d:
        v = d[k]
        print(f'  {k}: {len(v) if isinstance(v, list) else v}')
print('  top-level keys:', sorted(d.keys()))

with e.connect() as c:
    q = c.execute(text("""select count(*) from public.m2_qg_v7_questions q
        join public.m2_qg_v7_runs r on r.run_id=q.run_id
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a"""), {'a': A}).scalar()
    total_after = c.execute(text("select count(*) from public.m2_assessments")).scalar()
    models = c.execute(text("""select r.receipt_json->>'model' m, count(*)
        from public.m2_qg_v7_runs r
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a group by 1"""), {'a': A}).fetchall()

print('\n--- DB after generation ---')
print('  v7 questions      :', q)
print('  total assessments :', total_before, '->', total_after,
      '(unchanged)' if total_before == total_after else '(CHANGED!)')
print('  models used       :', models)
