"""Measure, for every proposal, the binding and the measurement basis the card
receives. This reproduces the endpoint's own two calls (policy_binding then
measurement_specification) so the numbers in the report are not hand-typed."""
import sys
sys.path.insert(0, 'src')
from pathlib import Path

env = {}
for line in Path('var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if line and not line.startswith('#') and '=' in line:
        k, v = line.split('=', 1)
        env[k.strip()] = v.strip().strip('"').strip("'")

from sqlalchemy import create_engine, text
from sitewise.project1 import objective_admission as oa
from sitewise.project1 import objective_review as orv

engine = create_engine(env['DATABASE_URL'], future=True)
conn = engine.connect()
uid = conn.execute(text(
    "SELECT user_id FROM public.users WHERE user_id::text LIKE '32ef694a%'"
)).scalar()
conn.execute(text("SELECT set_config('project1.actor_id', :a, false)"), {'a': str(uid)})
conn.commit()

rows = conn.execute(text("""
    SELECT proposal_id, assessment_id, review_state, research_objective, source_refs
      FROM public.m2_bdj_objective_proposals
     ORDER BY assessment_id, proposal_id
""")).mappings().all()

print(f'{"proposal":10} {"state":10} {"registry":10} {"basis":32} {"qg":6} reason')
print('-' * 118)
tally, bindings = {}, 0
for r in rows:
    pid, state = r['proposal_id'], r['review_state']
    row = conn.execute(text(
        "SELECT * FROM public.m2_bdj_objective_proposals WHERE proposal_id = :p"
    ), {'p': pid}).mappings().one()
    try:
        policy = oa.policy_binding(conn, dict(row))
    except Exception as exc:                                  # noqa: BLE001
        print(f'{str(pid)[:8]:10} {state:10} BINDING FAILED: {exc}')
        continue
    rid = policy.get('objective_id')
    spec = orv.measurement_specification(conn, rid, uid)
    not_applicable = (policy.get('admissible') is False
                      and str(policy.get('reason') or '').startswith(
                          'ADMISSION_NOT_RESEARCH_SUITABLE'))
    reg = orv.objective_registry.get(rid) if rid else None
    basis = orv._measurement(reg, spec, not_applicable=not_applicable)['basis']
    tally[basis] = tally.get(basis, 0) + 1
    if rid:
        bindings += 1
    print(f'{str(pid)[:8]:10} {state:10} {str(rid):10} {basis:32} '
          f'{str(policy.get("qg_eligible")):6} {str(policy.get("reason"))[:46]}')

print()
print('tally:', tally)
print('bound to a fixed objective:', bindings, 'of', len(rows))
print('spec rows:', conn.execute(text(
    "SELECT measurement_id, objective_id, status FROM public.m2_measurement_specs"
)).all())
conn.close()
