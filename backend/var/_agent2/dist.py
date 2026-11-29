import sys
from pathlib import Path
sys.path.insert(0, 'src')
env = {}
for line in Path('var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1); env[k.strip()] = v.strip()
url = env['DATABASE_URL']
from sqlalchemy import create_engine, text
from sitewise.project1 import objective_admission as oa
from sitewise.project1 import objective_review as orv
engine = create_engine(url)
owner = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
with engine.connect() as conn:
    conn.execute(text("SELECT set_config('project1.actor_id', :o, false)"), {'o': owner})
    rows = [dict(r) for r in conn.execute(text("""SELECT proposal_id, assessment_id,
      recommendation_status, problem_type, problem, research_objective, evidence_limitation,
      reason, source_refs, review_state FROM public.m2_bdj_objective_proposals ORDER BY created_at""")).mappings().all()]
    counts = {}
    for row in rows:
        pid = str(row['proposal_id'])[:8]
        aid = row['assessment_id']
        r = conn.execute(text("SELECT packet_json FROM public.m2_business_contexts WHERE assessment_id=:a ORDER BY created_at DESC LIMIT 1"), {'a': str(aid)}).fetchone()
        packet = r[0] if r else None
        policy = oa.policy_binding(conn, row)
        reg = policy.get('objective_id')
        na = (policy.get('admissible') is False and str(policy.get('reason') or '').startswith('ADMISSION_NOT_RESEARCH_SUITABLE'))
        spec = orv.measurement_specification(conn, reg, owner)
        proj = orv.project(conn, row, packet, registry_objective_id=reg, specification=spec, not_applicable=na)
        sc = proj['owner_intention']['scope']
        counts[sc] = counts.get(sc, 0) + 1
        print(f"{pid} {str(aid)[:8]} {row['review_state']:9} {row['recommendation_status']:14} scope={sc:22} basis={proj['measurement']['basis']:32} reg={reg}")
    print('\nSCOPE_COUNTS', counts)
    print('TOTAL', len(rows))
    print('\n--- TEXT CHECK ---')
    for row in rows:
        pid = str(row['proposal_id'])[:8]
        if pid in ('3bb74170','ac827eef','efe89582','495044db'):
            print(pid, '| OBJECTIVE:', repr(row['research_objective']))
            print('     problem:', repr(row['problem']), '| reason:', repr(row['reason'])[:120])
    conn.rollback()
