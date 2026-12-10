"""Read-only post-grant inspection. Never re-grants."""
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
    row = c.execute(text("""select id, revision, confirmed_revision from public.m2_assessments
        where id=:a"""), {'a': A}).mappings().first()
    q = c.execute(text("""select count(*) from public.m2_qg_v7_questions q
        join public.m2_qg_v7_runs r on r.run_id=q.run_id
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a"""), {'a': A}).scalar()
    auth = c.execute(text("select count(*) from public.m2_qg_authorizations where assessment_id=:a"),
                     {'a': A}).scalar()
    cons = c.execute(text("select count(*) from public.m2_qg_v7_execution_consents where assessment_id=:a"),
                     {'a': A}).scalar()
    total = c.execute(text("select count(*) from public.m2_assessments")).scalar()
    blk = c.execute(text("""select consent_block::text from public.m2_qg_v7_execution_consents
        where assessment_id=:a and consent_block::text like '%recovery_acknowledgement%'
        order by granted_at desc limit 1"""), {'a': A}).scalar()

print('--- DB AFTER consent ---')
print('  assessment row   :', dict(row) if row else 'MISSING')
print('  questions (v7)   :', q)
print('  authorizations   :', auth)
print('  consent grants   :', cons)
print('  total assessments:', total)
if blk:
    a = (json.loads(blk).get('recovery_acknowledgement') or {})
    print('  ack decision     :', a.get('decision'))
    print('  ack owner        :', a.get('owner_user_id'))
    print('  ack assessment   :', a.get('assessment_id'))
    print('  ack ids stored   :', len(a.get('authorization_ids') or []))
    print('  ack ceiling      :', a.get('cumulative_dispatch_ceiling'))
else:
    print('  NO acknowledgement found in any consent block')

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
print('  active ack ceiling:', (st.get('active_recovery_acknowledgement') or {}).get(
    'cumulative_dispatch_ceiling'))
sc = st.get('generation_scope') or {}
print('  scope eligible/unknown/blocked:', sc.get('eligible'), sc.get('unknown'), sc.get('blocked'))
for slot in (sc.get('slots') or [])[:12]:
    print('   ', slot.get('objective_id'), slot.get('purpose'),
          (slot.get('verdict') or {}).get('disposition'),
          (slot.get('verdict') or {}).get('category'))
