"""Decision-register sources: objectives, admissions, candidates, reviews.

Read-only discovery for report section 04 (research + question decisions).
"""
import psycopg2, psycopg2.extras

env = {}
for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    env[k.strip()] = v.strip()

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
TARGETS = [('df15adf3-be2c-4751-86aa-78fda663cf93', 'MD-03209'),
           ('1ec3e873-265d-4c45-a4ed-1a121bfd66c5', 'MD-03578'),
           ('0f958d15-c629-4df4-90b1-ba444e042612', 'EP-02638')]


def cur_for(key, actor=True):
    c = psycopg2.connect(env[key].replace('postgresql+psycopg2://', 'postgresql://'))
    cur = c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    if actor:
        cur.execute("select set_config('project1.actor_id',%s,true)", (ACTOR,))
    return c, cur


c, cur = cur_for('DATABASE_URL')

for aid, label in TARGETS:
    print(f'\n===== {label}  m2={aid} =====')
    cur.execute("""select id, revision, confirmed_revision from public.m2_assessments
                    where id=%s""", (aid,))
    a = cur.fetchone()
    print('  assessment:', dict(a) if a else None)
    cur.execute("""select id, assessment_revision, snapshot_digest, created_at
                     from public.m2_confirmation_snapshots
                    where assessment_id=%s order by assessment_revision desc""", (aid,))
    snaps = cur.fetchall()
    print(f'  confirmation snapshots: {len(snaps)}')
    for s in snaps[:3]:
        print('    ', s['id'], 'rev', s['assessment_revision'])

    cur.execute("""select admission_id, confirmation_revision, objective_id, decision,
                          policy_classification, policy_disposition, created_at
                     from public.m2_bdj_objective_admissions
                    where assessment_id=%s order by created_at""", (aid,))
    adm = cur.fetchall()
    print(f'  objective admissions: {len(adm)}')
    for r in adm:
        print('    ', dict(r))

    cur.execute("""select candidate_id, assessment_revision, objective_id,
                          objective_admission_id, candidate_state, structural_status,
                          semantic_status, provenance_status, objective_kind,
                          measurement_basis, created_at
                     from public.m2_qg_candidates
                    where assessment_id=%s order by assessment_revision desc, created_at""",
                (aid,))
    cands = cur.fetchall()
    print(f'  qg candidates: {len(cands)}')
    for r in cands[:8]:
        print('    ', str(r['candidate_id'])[:8], 'rev', r['assessment_revision'],
              '| state', r['candidate_state'], '| struct', r['structural_status'],
              '| sem', r['semantic_status'], '| prov', r['provenance_status'],
              '| kind', r['objective_kind'])

    cur.execute("""select r.candidate_id, r.decision, r.recorded_at
                     from public.m2_qg_candidate_reviews r
                     join public.m2_qg_candidates qc on qc.candidate_id = r.candidate_id
                    where qc.assessment_id=%s order by r.recorded_at""", (aid,))
    revs = cur.fetchall()
    print(f'  candidate reviews: {len(revs)}')
    for r in revs[:8]:
        print('    ', str(r['candidate_id'])[:8], r['decision'], r['recorded_at'])

# objectives are keyed by confirmation, so read them per current confirmation
print('\n===== confirmed uncertainties per current confirmation =====')
cur.execute("""select a.id m2_id, a.revision, c.id conf_id, c.assessment_revision
                 from public.m2_assessments a
                 join public.m2_confirmation_snapshots c
                   ON c.assessment_id = a.id
                  AND c.assessment_revision = a.revision
                  AND a.confirmed_revision = a.revision
                  AND c.actor_user_id = a.owner_user_id
                where a.id = ANY(CAST(%s AS uuid[]))""", ([t[0] for t in TARGETS],))
for row in cur.fetchall():
    cur.execute("""select u.id, left(u.exact_text, 70) txt,
                          s.provenance->>'owner_decision' owner_decision,
                          s.provenance->>'approval_status' approval_status,
                          s.provenance->>'assessment_revision' rev,
                          s.provenance->>'objective_contract' contract
                     from public.m2_confirmed_uncertainties u
                     left join public.m2_research_objective_sources s
                            on s.objective_id = u.id
                    where u.confirmation_id = %s order by u.created_at""",
                (str(row['conf_id']),))
    objs = cur.fetchall()
    print(f"  m2={str(row['m2_id'])[:8]} rev={row['assessment_revision']}: {len(objs)} objectives")
    for o in objs:
        print('    ', str(o['id'])[:8], '|', (o['txt'] or '').replace('\n', ' '),
              '|', o['owner_decision'], '/', o['approval_status'],
              '| rev', o['rev'], '|', o['contract'])

c.rollback(); c.close()
