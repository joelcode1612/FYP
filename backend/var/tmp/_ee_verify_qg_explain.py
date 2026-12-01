"""Read-only probe: run the real QG explanation service over every stored candidate.

No writes, no provider calls. Uses the same engine role the API uses (p1_m2_runtime)
and the same actor binding, so RLS behaves exactly as it does in production.
"""
import json
import os
import sys

from sqlalchemy import create_engine, text

from sitewise.project1 import qg_explanation_service as service

DSN = os.environ['M2_DATABASE_URL']
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

engine = create_engine(DSN, hide_parameters=True)

with engine.connect() as conn:
    conn.execute(text("select set_config('project1.actor_id', :a, false)"), {'a': ACTOR})
    rows = conn.execute(text(
        "select candidate_id::text cid, assessment_id::text aid, objective_id, "
        "execution_mode, structural_status from public.m2_qg_candidates "
        "order by assessment_id, candidate_id")).mappings().all()

print(f'candidates={len(rows)} actor={ACTOR[:8]}')
tally = {}
for r in rows:
    out = service.explain_candidate(
        engine, actor_id=ACTOR, assessment_id=r['aid'], candidate_id=r['cid'])
    state = out['explanation_state']
    code = out['refusal_code'] or '-'
    tally[(state, code)] = tally.get((state, code), 0) + 1
    expl = out.get('explanation') or {}
    headline = (expl.get('headline') or '')[:70]
    print(f"{r['cid'][:8]} {r['aid'][:8]} {r['execution_mode']:<9} "
          f"{r['structural_status']:<18} -> {state:<8} {code:<46} {headline}")

print('\n--- tally ---')
for k, v in sorted(tally.items(), key=lambda kv: -kv[1]):
    print(f'{v:>3}  {k[0]:<8} {k[1]}')

# one rendered example, in full, to show grounding provenance
for r in rows:
    out = service.explain_candidate(
        engine, actor_id=ACTOR, assessment_id=r['aid'], candidate_id=r['cid'])
    if out['explanation_state'] == 'RENDERED':
        print('\n--- sample rendered ---')
        print(json.dumps(out, indent=2)[:2600])
        break
