import json, sys
from pathlib import Path
import psycopg2
sys.path.insert(0, 'src')

env = {}
for line in Path('var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    env[k.strip()] = v.strip()
url = env['DATABASE_URL'].replace('postgresql+psycopg2://', 'postgresql://')

from sitewise.project1 import objective_admission as oa
from sitewise.project1 import objective_review as orv

conn = psycopg2.connect(url); conn.autocommit = False
cur = conn.cursor()
owner = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
cur.execute("SELECT set_config('project1.actor_id', %s, false)", (owner,))

def packet_for(aid):
    cur.execute("""SELECT packet_json FROM public.m2_business_contexts
       WHERE assessment_id=%s ORDER BY created_at DESC LIMIT 1""", (aid,))
    r = cur.fetchone()
    return r[0] if r else None

cur.execute("""SELECT proposal_id, assessment_id, recommendation_status, problem_type,
  problem, evidence_limitation, reason, source_refs, review_state, owner_user_id
  FROM public.m2_bdj_objective_proposals ORDER BY created_at""")
cols = [d[0] for d in cur.description]
rows = [dict(zip(cols, r)) for r in cur.fetchall()]

focus = ['3bb74170','ac827eef','c6083655','efe89582','495044db','91d9da52','5a6b77a1','9c16db41']
for row in rows:
    pid = str(row['proposal_id'])[:8]
    if pid not in focus:
        continue
    aid = row['assessment_id']
    packet = packet_for(aid)
    policy = oa.policy_binding(conn, row)
    registry_id = policy.get('objective_id')
    not_applicable = (policy.get('admissible') is False
                      and str(policy.get('reason') or '').startswith('ADMISSION_NOT_RESEARCH_SUITABLE'))
    spec = orv.measurement_specification(conn, registry_id, owner)
    proj = orv.project(conn, row, packet, registry_objective_id=registry_id,
                       specification=spec, not_applicable=not_applicable)
    print('='*70)
    print('PID', pid, 'AID', str(aid)[:8], 'review', row['review_state'])
    print('POLICY admissible=', policy.get('admissible'), 'reason=', policy.get('reason'),
          'disposition=', policy.get('disposition'), 'resolution=', policy.get('resolution'),
          'objective_id=', registry_id, 'candidates=', policy.get('candidate_objectives'))
    print('TEXT_RESOLUTION', policy.get('text_resolution', {}).get('resolution'),
          policy.get('text_resolution', {}).get('reason'))
    print('MEASUREMENT basis=', proj['measurement']['basis'],
          'status=', proj['measurement']['specification_status'],
          'construct=', proj['measurement']['construct'])
    print('EXPECTED available=', proj['expected_evidence']['available'])
    print('INTENTION scope=', proj['owner_intention']['scope'],
          'recorded=', proj['owner_intention']['recorded'],
          'cited=', proj['owner_intention']['cited_items'],
          'assessment_items=', proj['owner_intention']['assessment_level_items'])
    print('INTENTION rows=', [(r['item_key'], r['scope'], r['value'][:40]) for r in proj['owner_intention']['rows']])
    print('LIMITATIONS dup=', proj['limitations']['duplicates_justification'],
          'is_recorded=', proj['limitations']['is_recorded'])
    print('DECLARATIONS', [(d['item_key'], d['answer_state']) for d in proj['declarations']])
    print('OBJECTIVE', proj['objective'])
    print('MANDATORY', proj['mandatory_objective'])
    print('PACKET_PRESENT', packet is not None)

conn.rollback(); conn.close()
