"""Control: acknowledge on an assessment that already holds questions.

696d4b6c has zero questions, so it cannot demonstrate that an acknowledgement
preserves them. This runs the identical operation on another assessment the same
owner holds, and compares question rows, authorization rows and spent dispatch
accounting before and after.
"""
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, 'src')

import httpx
from sqlalchemy import create_engine, text

from sitewise.core.config import settings

A = sys.argv[1]
MODEL = 'deepseek-v4.1-flash:free'
token = Path('../tmp/cp06/token_owner696.txt').read_text(encoding='utf-8').strip()
h = {'Authorization': f'Bearer {token}'}
base = f'http://127.0.0.1:8090/api/v1/m2/assessments/{A}/qg-v7'
e = create_engine(settings.database_url)


def facts():
    with e.connect() as c:
        q = c.execute(text("""select count(*) from public.m2_qg_v7_questions q
            join public.m2_qg_v7_runs r on r.run_id=q.run_id
            join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
            where a.assessment_id=:a"""), {'a': A}).scalar()
        ids = c.execute(text("""select q.question_row_id::text from public.m2_qg_v7_questions q
            join public.m2_qg_v7_runs r on r.run_id=q.run_id
            join public.m2_qg_authorizations a on a.authorization_id=r.qg_authorization_id
            where a.assessment_id=:a order by 1"""), {'a': A}).scalars().all()
        auth = c.execute(text("select count(*) from public.m2_qg_authorizations where assessment_id=:a"),
                         {'a': A}).scalar()
        row = c.execute(text("select revision, confirmed_revision from public.m2_assessments where id=:a"),
                        {'a': A}).mappings().first()
        total = c.execute(text("select count(*) from public.m2_assessments")).scalar()
        conf, ctx = c.execute(text("""select confirmation_id, context_id from m2_qg_authorizations
            where assessment_id=:a order by issued_at desc limit 1"""), {'a': A}).one()
    return {'q': q, 'ids': list(ids), 'auth': auth, 'row': dict(row),
            'total': total, 'conf': conf, 'ctx': ctx}


before = facts()
print(f'assessment {A}')
print('BEFORE questions=%d auth=%d row=%s total=%d' % (
    before['q'], before['auth'], before['row'], before['total']))

st = httpx.get(f'{base}/generation-status',
               params={'confirmation_id': str(before['conf']),
                       'context_id': str(before['ctx'])}, headers=h, timeout=30).json()
ids = st.get('blocking_unknown_authorization_ids') or []
print('status=%s unresolved=%s blocking=%d reserved=%s' % (
    st.get('status'), st.get('unresolved'), len(ids),
    st.get('dispatch_accounting', {}).get('reserved_dispatches')))
if not ids:
    print('nothing blocking here; control not applicable')
    sys.exit(0)

obj = sorted({s.get('objective_id') for s in
              ((st.get('generation_scope') or {}).get('outstanding_slots') or [])
              if s.get('objective_id')})
if not obj:
    obj = ['O01']
print('objectives:', obj, 'quantity:', len(obj))

body = {'objective_ids': obj, 'quantity': max(1, min(20, len(obj))), 'model': MODEL,
        'recovery_acknowledgement': {
            'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
            'authorization_ids': ids}}
r = httpx.post(f'{base}/execution-preview', json=body, headers=h, timeout=120)
print('preview HTTP', r.status_code)
if r.status_code != 200:
    print(json.dumps(r.json())[:500])
    sys.exit(1)
d = r.json()
m = d['manifest']
print('  requests=%d calls=%d ceiling=%s ready=%s' % (
    len(m['requests']), len(m['calls']), m.get('cumulative_dispatch_ceiling'),
    d.get('ready_for_consent')))

grant = dict(body)
grant['manifest_sha256'] = d['manifest_sha256']
grant['granted'] = True
grant['request_id'] = str(uuid.uuid4())
g = httpx.post(f'{base}/execution-consent', json=grant, headers=h, timeout=180)
print('consent HTTP', g.status_code)
if g.status_code != 200:
    print(json.dumps(g.json())[:500])
    sys.exit(1)
print('  slots written:', len(g.json().get('consent_ids') or []))

after = facts()
print('\nAFTER  questions=%d auth=%d row=%s total=%d' % (
    after['q'], after['auth'], after['row'], after['total']))
print('  question ids preserved :', after['ids'] == before['ids'])
print('  question count delta   :', after['q'] - before['q'])
print('  authorization delta    :', after['auth'] - before['auth'])
print('  assessment row same    :', after['row'] == before['row'])
print('  no new assessment      :', after['total'] == before['total'])

st2 = httpx.get(f'{base}/generation-status',
                params={'confirmation_id': str(before['conf']),
                        'context_id': str(before['ctx'])}, headers=h, timeout=30).json()
print('  status after           :', st2.get('status'),
      'unresolved=', st2.get('unresolved'),
      'reserved=', st2.get('dispatch_accounting', {}).get('reserved_dispatches'))
