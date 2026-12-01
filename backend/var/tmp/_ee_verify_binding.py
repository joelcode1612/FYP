"""Cross-assessment binding: a candidate id must not resolve under another assessment."""
import os

from sqlalchemy import create_engine, text

from sitewise.project1 import qg_explanation_service as service

DSN = os.environ['M2_DATABASE_URL']
OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
engine = create_engine(DSN, hide_parameters=True)

with engine.connect() as conn:
    conn.execute(text("select set_config('project1.actor_id', :a, false)"), {'a': OWNER})
    rows = conn.execute(text(
        "select candidate_id::text cid, assessment_id::text aid, execution_mode "
        "from public.m2_qg_candidates where execution_mode='LIVE' "
        "order by assessment_id, candidate_id")).mappings().all()

by_assessment = {}
for r in rows:
    by_assessment.setdefault(r['aid'], []).append(r['cid'])
ids = list(by_assessment)
print('live assessments:', {k[:8]: len(v) for k, v in by_assessment.items()})

a_cid = by_assessment[ids[0]][0]
for other in ids[1:]:
    out = service.explain_candidate(engine, actor_id=OWNER, assessment_id=other,
                                    candidate_id=a_cid)
    print(f"candidate {a_cid[:8]} (belongs to {ids[0][:8]}) asked under {other[:8]} "
          f"-> {out['explanation_state']} {out['refusal_code']}")
