"""Verify the corrected recovery path through the real HTTP API as the owner.

Everything here goes through uvicorn: generation-status, execution-preview. The
database is read only to prove what the acknowledgement did *not* change.

Stage 1 of 2: snapshot, status, preview. The consent grant is a separate step so
the disclosed envelope can be inspected before any slot is written.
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


def snapshot(tag):
    with e.connect() as c:
        row = c.execute(text("""select id, owner_user_id, revision, confirmed_revision
            from public.m2_assessments where id=:a"""), {'a': A}).mappings().first()
        q = c.execute(text("""select count(*) from public.m2_qg_v7_questions q
            join public.m2_qg_v7_runs r on r.run_id=q.run_id
            join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
            where a.assessment_id=:a"""), {'a': A}).scalar()
        auth = c.execute(text("""select count(*) from public.m2_qg_authorizations
            where assessment_id=:a"""), {'a': A}).scalar()
        cons = c.execute(text("""select count(*) from public.m2_qg_v7_execution_consents
            where assessment_id=:a"""), {'a': A}).scalar()
        assess_total = c.execute(text("select count(*) from public.m2_assessments")).scalar()
    print(f'--- DB {tag} ---')
    print(f'  assessment row      : {dict(row) if row else "MISSING"}')
    print(f'  questions (v7)      : {q}')
    print(f'  authorizations      : {auth}')
    print(f'  consent grants      : {cons}')
    print(f'  total assessments   : {assess_total}')
    return {'questions': q, 'auth': auth, 'cons': cons, 'assessments': assess_total,
            'row': dict(row) if row else None}


before = snapshot('BEFORE')

with e.connect() as c:
    conf, ctx = c.execute(text("""SELECT confirmation_id, context_id FROM m2_qg_authorizations
        WHERE assessment_id=:a ORDER BY issued_at DESC LIMIT 1"""), {'a': A}).one()

st = httpx.get(f'{base}/generation-status',
               params={'confirmation_id': str(conf), 'context_id': str(ctx)},
               headers=h, timeout=30)
print(f'\n--- generation-status BEFORE (HTTP {st.status_code}) ---')
s = st.json()
ids = s.get('blocking_unknown_authorization_ids') or []
print('  status            :', s.get('status'))
print('  unresolved        :', s.get('unresolved'))
print('  blocking ids      :', len(ids))
print('  pending ids       :', len(s.get('pending_authorization_ids') or []))
print('  persisted         :', s.get('persisted_questions'))
print('  reserved          :', s.get('dispatch_accounting', {}).get('reserved_dispatches'))
sc = s.get('generation_scope') or {}
print('  scope original/persisted/outstanding:',
      sc.get('original_requested'), sc.get('persisted_unique'), sc.get('outstanding'))
print('  scope eligible/unknown/blocked      :',
      sc.get('eligible'), sc.get('unknown'), sc.get('blocked'))

body = {'objective_ids': OBJECTIVES, 'quantity': QUANTITY, 'model': MODEL,
        'recovery_acknowledgement': {
            'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
            'authorization_ids': ids}}
r = httpx.post(f'{base}/execution-preview', json=body, headers=h, timeout=120)
print(f'\n--- execution-preview (HTTP {r.status_code}) ---')
if r.status_code != 200:
    print(json.dumps(r.json(), indent=2)[:900])
    sys.exit(1)

d = r.json()
m = d['manifest']
print('  ready_for_consent     :', d.get('ready_for_consent'))
print('  requests              :', len(m['requests']))
print('  calls                 :', len(m['calls']))
print('  requested_question_cnt:', m.get('requested_question_count'))
print('  maximum_questions     :', m.get('maximum_questions'))
print('  cumulative ceiling    :', m.get('cumulative_dispatch_ceiling'))
print('  prior reserved        :', m.get('prior_reserved_dispatches'))
print('  max_calls disclosed   :', m.get('max_calls'))
print('  held                  :', [(x.get('objective_id'), x.get('reason')) for x in m.get('held') or []])

print('\n  per-request plan:')
from collections import Counter
pairs = Counter()
for req in m['requests']:
    pairs[(req['objective_id'], req['purpose'])] += 1
for (oid, purpose), n in sorted(pairs.items()):
    print(f'    {oid} {purpose:12} x{n}')

print('\n  calls per round:')
rounds = Counter(call['round'] for call in m['calls'])
for k in sorted(rounds):
    print(f'    round {k}: {rounds[k]}')

Path('../tmp/cp06/preview_manifest.json').write_text(json.dumps(
    {'manifest_sha256': d['manifest_sha256'], 'body': body}, indent=2), encoding='utf-8')
print('\n  manifest_sha256 saved for the consent step:', d['manifest_sha256'])
