"""Read-only inspection of Stage 4 readiness and the AR consent state.

No writes, no provider calls, no consent grants: every function called here is a
read. Output is the evidence needed to explain why two rail rows stay unticked.
"""
from __future__ import annotations

import json

from sqlalchemy import text

from sitewise.db.session import engine

ASSESSMENT = '3f225026-53f7-41f6-bba8-483caff53e16'


def section(title):
    print('\n' + '=' * 72)
    print(title)
    print('=' * 72)


with engine.connect() as c:
    row = c.execute(text("""
        SELECT id, owner_user_id, revision, confirmed_revision
        FROM m2_assessments WHERE id = :a
    """), {'a': ASSESSMENT}).mappings().first()
    if not row:
        raise SystemExit('assessment not found')
    owner = str(row['owner_user_id'])
    print('assessment  ', row['id'])
    print('owner       ', owner)
    print('revision    ', row['revision'], 'confirmed_revision', row['confirmed_revision'])

section('1. Authoritative Stage 4 readiness (assessment_progress / STAGE_4_RULE)')
try:
    from sitewise.services import assessment_progress
    fn = getattr(assessment_progress, 'stage_readiness', None) or getattr(
        assessment_progress, 'readiness', None)
    print('candidate functions:', [n for n in dir(assessment_progress)
                                   if 'stage' in n.lower() or 'read' in n.lower()][:12])
except Exception as exc:  # pragma: no cover - diagnostic only
    print('import failed:', exc)

section('2. Confirmed pool (what Adaptive Design actually runs on)')
try:
    from sitewise.db.m2_session import m2_session_for
    from sitewise.services import confirmed_question_pool
    with m2_session_for(owner) as session:
        pool = confirmed_question_pool.build(
            session=session, actor_id=owner, assessment_id=ASSESSMENT,
            revision=row['confirmed_revision'],
            confirmation_id=None) if False else None
    print('skipped: build needs the confirmation id; read the row instead')
    with engine.connect() as c2:
        pool_rows = c2.execute(text("""
            SELECT objective_id, question_id, question_version, state
            FROM m2_qg_v7_questions
            WHERE assessment_id = :a AND state IN ('APPROVED','SELECTED')
            ORDER BY objective_id
        """), {'a': ASSESSMENT}).mappings().all()
    print('approved/selected questions:', len(pool_rows))
    for p in pool_rows:
        print('  ', p['objective_id'], p['state'], str(p['question_id'])[:14],
              p['question_version'])
except Exception as exc:
    print('pool read failed:', type(exc).__name__, exc)

section('3. AR prepare() blockers (read-only)')
try:
    from sitewise.services import routing_pool_integration as ar
    prep = ar.prepare(engine, actor_id=owner, assessment_id=ASSESSMENT)
    print('confirmed_question_count', prep.get('confirmed_question_count'))
    print('blockers', prep.get('blockers'))
    print('reuse_existing_results', prep.get('reuse_existing_results'))
    print('outdated_result_count', prep.get('outdated_result_count'))
    print('superseded_result_count', prep.get('superseded_result_count'))
    print('generation_scope_id', prep.get('generation_scope_id'))
    es = prep.get('adaptive_execution_state') or {}
    print('execution consent_state', es.get('consent_state'))
    print('execution can_dispatch  ', es.get('can_dispatch'))
    print('execution in_flight     ', es.get('in_flight'))
    print('authorization           ', json.dumps(es.get('authorization'), default=str)[:400])
    print('states present          ',
          {k: len(v) for k, v in (es.get('by_state') or {}).items()} if es.get('by_state') else 'n/a')
except Exception as exc:
    print('prepare failed:', type(exc).__name__, exc)

section('4. AR execution_preview() — the consent form payload')
try:
    from sitewise.services import routing_pool_integration as ar
    prev = ar.execution_preview(engine, actor_id=owner, assessment_id=ASSESSMENT)
    for key in ('ready_for_consent', 'consent_state', 'renewal_required',
                'renewal_reason', 'blocked', 'executable', 'authorization',
                'authorization_id', 'expires_at', 'seconds_remaining'):
        if key in prev:
            print(f'{key:22}', json.dumps(prev[key], default=str)[:300])
    print('all keys', sorted(prev.keys()))
except Exception as exc:
    print('execution_preview failed:', type(exc).__name__, exc)
