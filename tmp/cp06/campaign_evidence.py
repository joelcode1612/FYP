"""Evidence for the recovery campaign: identity provenance, per-slot outcome,
question preservation and budget."""
import json
import sys
from pathlib import Path

sys.path.insert(0, 'src')

import httpx
from sqlalchemy import create_engine, text

from sitewise.core.config import settings

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
C = '7d9608f5-e9c8-44f4-ab37-2bcfb09f5acc'
token = Path('../tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
h = {'Authorization': f'Bearer {token}'}
base = f'http://127.0.0.1:8090/api/v1/m2/assessments/{A}/qg-v7'
e = create_engine(settings.database_url)

with e.connect() as c:
    rows = c.execute(text("""
        select a.objective_id, a.issued_at,
               r.receipt_json->>'reason' reason,
               r.receipt_json->'execution'->>'classification' cls,
               r.receipt_json->'execution'->>'model_requested' req,
               r.receipt_json->'execution'->>'model_returned' ret,
               r.receipt_json->'execution'->>'identity_verified' ver,
               (select count(*) from public.m2_qg_v7_questions q where q.run_id=r.run_id) qs
        from public.m2_qg_v7_runs r
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a
        order by a.issued_at desc limit 9"""), {'a': A}).mappings().all()

print('--- newest 9 runs ---')
for r in rows:
    print(f"  {r['objective_id']}  q={r['qs']}  reason={r['reason']}  "
          f"cls={r['cls']}  req={r['req']}  ret={r['ret']}  verified={r['ver']}")

with e.connect() as c:
    cls = c.execute(text("""
        select r.receipt_json->'execution'->>'classification' k, count(*)
        from public.m2_qg_v7_runs r
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a group by 1"""), {'a': A}).fetchall()
    print('\nidentity classification across all runs:', cls)
    q = c.execute(text("""select count(*) from public.m2_qg_v7_questions q
        join public.m2_qg_v7_runs r on r.run_id=q.run_id
        join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
        where a.assessment_id=:a"""), {'a': A}).scalar()
    total = c.execute(text("select count(*) from public.m2_assessments")).scalar()
print('v7 questions total:', q, ' assessments total:', total)

with e.connect() as c:
    conf, ctx = c.execute(text("""select confirmation_id, context_id from m2_qg_authorizations
        where assessment_id=:a order by issued_at desc limit 1"""), {'a': A}).one()
st = httpx.get(f'{base}/generation-status',
               params={'confirmation_id': str(conf), 'context_id': str(ctx)},
               headers=h, timeout=30).json()
print('\n--- status ---')
print('  status     :', st.get('status'))
print('  unresolved :', st.get('unresolved'))
print('  persisted  :', st.get('persisted_questions'))
print('  active_q   :', st.get('active_question_count'), 'basis:', st.get('question_count_basis'))
print('  reserved   :', st.get('dispatch_accounting', {}).get('reserved_dispatches'))
sc = st.get('generation_scope') or {}
print('  scope orig/pers/out:', sc.get('original_requested'), sc.get('persisted_unique'),
      sc.get('outstanding'))
print('  scope elig/unk/blk :', sc.get('eligible'), sc.get('unknown'), sc.get('blocked'))
