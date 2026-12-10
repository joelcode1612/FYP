"""Stage 2: record the acknowledgement via the real consent endpoint.

This is the write that makes the seven unconfirmed dispatches acknowledged. It
must leave the assessment, its questions, its authorization rows and its spent
dispatch accounting untouched — only the acknowledgement and the new envelope are
added.
"""
import json
import sys
import uuid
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

saved = json.loads(Path('../tmp/cp06/preview_manifest.json').read_text(encoding='utf-8'))
body = dict(saved['body'])
body['manifest_sha256'] = saved['manifest_sha256']
body['granted'] = True
body['request_id'] = str(uuid.uuid4())

r = httpx.post(f'{base}/execution-consent', json=body, headers=h, timeout=180)
print('execution-consent HTTP', r.status_code)
if r.status_code != 200:
    print(json.dumps(r.json(), indent=2)[:900])
    sys.exit(1)
d = r.json()
print('  granted      :', d.get('granted'))
print('  consent_ids  :', len(d.get('consent_ids') or []))
ack = (d.get('acknowledgement') or {})
print('  acknowledgement:', json.dumps(ack)[:300] if ack else '(not echoed)')

with e.connect() as c:
    q = c.execute(text("""select count(*) from public.m2_qg_v7_questions q
        join public.m2_qg_v7_runs r on r.run_id=q.run_id
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a"""), {'a': A}).scalar()
    auth = c.execute(text("select count(*) from public.m2_qg_authorizations where assessment_id=:a"),
                     {'a': A}).scalar()
    cons = c.execute(text("select count(*) from public.m2_qg_v7_execution_consents where assessment_id=:a"),
                     {'a': A}).scalar()
    total = c.execute(text("select count(*) from public.m2_assessments")).scalar()
    row = c.execute(text("""select id, revision, confirmed_revision from public.m2_assessments
        where id=:a"""), {'a': A}).mappings().first()
    blocks = c.execute(text("""select consent_block from public.m2_qg_v7_execution_consents
        where assessment_id=:a and consent_block::text like '%recovery_acknowledgement%'
        order by granted_at desc limit 1"""), {'a': A}).scalar()

print('\n--- DB AFTER consent ---')
print('  assessment row   :', dict(row) if row else 'MISSING')
print('  questions (v7)   :', q)
print('  authorizations   :', auth)
print('  consent grants   :', cons)
print('  total assessments:', total)
if blocks:
    blk = json.loads(blocks)
    a = blk.get('recovery_acknowledgement') or {}
    print('  ack in consent   :', {k: a.get(k) for k in
          ('decision', 'owner_user_id', 'assessment_id', 'cumulative_dispatch_ceiling')})
    print('  ack ids stored   :', len(a.get('authorization_ids') or []))

with e.connect() as c:
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': A}).one()
st = httpx.get(f'{base}/generation-status',
               params={'confirmation_id': str(conf), 'context_id': str(ctx)},
               headers=h, timeout=30).json()
print('\n--- generation-status AFTER ---')
print('  status      :', st.get('status'))
print('  unresolved  :', st.get('unresolved'))
print('  blocking ids:', len(st.get('blocking_unknown_authorization_ids') or []))
print('  pending ids :', len(st.get('pending_authorization_ids') or []))
print('  persisted   :', st.get('persisted_questions'))
print('  reserved    :', st.get('dispatch_accounting', {}).get('reserved_dispatches'))
sc = st.get('generation_scope') or {}
print('  scope eligible/unknown/blocked:',
      sc.get('eligible'), sc.get('unknown'), sc.get('blocked'))
