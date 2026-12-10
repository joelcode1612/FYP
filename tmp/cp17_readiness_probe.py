"""CP17 — read-only: why does Stage 4 readiness not pass for MD-01054?

Prints the server's own verdict and the reasons it reports. Nothing is written:
no consent, no authorization, no dispatch, no row update.
"""
import json
from uuid import UUID

from sqlalchemy import text

PROPERTY = 'MD-01054'

from sitewise.db.session import engine as marketplace_engine

with marketplace_engine.connect() as conn:
    row = conn.execute(text("""
        SELECT a.assessment_id, a.user_id, u.email, a.status
          FROM fyp.assessment a
          LEFT JOIN public.users u ON u.user_id = a.user_id
         WHERE a.property_id = :p
         ORDER BY a.created_at DESC
         LIMIT 1
    """), {'p': PROPERTY}).mappings().first()

print('assessment:', dict(row) if row else None)
if row is None:
    raise SystemExit('assessment not found for ' + PROPERTY)

assessment_id = row['assessment_id']
owner = row['user_id']

from sitewise.api.v1.m2 import get_assessment_link_service
from sitewise.dependencies import get_m2_service
from sitewise.db.m2_session import m2_session_for
from sitewise.db.session import engine as _mp_engine
from sitewise.api.v1.assessments import _service
from sqlmodel import Session as _Session

with _Session(_mp_engine) as session:
    assessment = _service(session, None).get_owned(assessment_id, owner)

with m2_session_for(owner) as m2_session:
    readiness = workflow_readiness = None
    from sitewise.services.assessment_workflow_readiness import workflow_readiness

    readiness = workflow_readiness(
        assessment, owner, row['email'],
        get_assessment_link_service(), get_m2_service(m2_session),
    )

print('\n--- stages ---')
for stage in readiness.get('stages') or []:
    print(' ', stage.get('number'), stage.get('key'),
          '| complete=', stage.get('complete'),
          '| state=', stage.get('state'),
          '| reason=', stage.get('reason'))

print('\n--- blocked ---')
print(json.dumps(readiness.get('blocked'), indent=2, default=str)[:2000])
print('\n--- outstanding ---')
print(json.dumps(readiness.get('outstanding'), indent=2, default=str)[:2000])

stage4 = (readiness.get('stages') or [None] * 4)[3] if len(readiness.get('stages') or []) > 3 else {}
print('\n--- stage 4 detail ---')
print(json.dumps(stage4, indent=2, default=str)[:3000])

print('\n--- readiness keys ---')
print(sorted(readiness.keys()))
for key in ('coverage', 'stage_4', 'question_coverage', 'composition'):
    if key in readiness:
        print(f'\n--- {key} ---')
        print(json.dumps(readiness[key], indent=2, default=str)[:4000])

# --- per-objective coverage (rule (c)), read-only -------------------------
print('\n=== per-objective coverage ===')
from sitewise.services import assessment_progress as ap

with m2_session_for(owner) as s:
    ev = ap.load_evidence(s, owner, [str(assessment_id)])
    for mid, evidence in ev.items():
        cov = evidence.get('coverage') or {}
        print('marketplace', mid)
        print('  coverage complete:', cov.get('complete'),
              '| reason:', cov.get('reason'))
        print('  counts:', json.dumps(cov.get('counts'), default=str))
        for blocker in cov.get('blockers') or []:
            print('  blocker:', json.dumps(blocker, default=str)[:400])
        for req in cov.get('requirements') or []:
            if req.get('status') != 'COVERED':
                print('  uncovered:', json.dumps(req, default=str)[:600])
        pool = evidence.get('confirmed_question_pool') or {}
        print('  pool:', json.dumps(pool, default=str))
