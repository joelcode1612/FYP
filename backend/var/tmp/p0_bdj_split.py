"""Which BDJ result store does the report read, and which ones hold rows?

Discovery only: read-only, actor-bound, no writes.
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
M2 = {'df15adf3-be2c-4751-86aa-78fda663cf93': 'MD-03209',
      '1ec3e873-265d-4c45-a4ed-1a121bfd66c5': 'MD-03578',
      '0f958d15-c629-4df4-90b1-ba444e042612': 'EP-02638'}


def cur_for(key, actor=True):
    c = psycopg2.connect(env[key].replace('postgresql+psycopg2://', 'postgresql://'))
    cur = c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    if actor:
        cur.execute("select set_config('project1.actor_id',%s,true)", (ACTOR,))
    return c, cur


print('=== M2-side BDJ stores (the report reads these) ===')
c, cur = cur_for('DATABASE_URL')
for table in ('m2_bdj_evaluations', 'm2_bdj_findings', 'm2_bdj_objective_admissions',
              'm2_confirmed_uncertainties', 'm2_qg_candidates', 'm2_qg_candidate_reviews'):
    cur.execute(f'select count(*) n from public.{table}')
    total = cur.fetchone()['n']
    cur.execute(f"""select assessment_id, count(*) n from public.{table}
                    where assessment_id = ANY(CAST(%s AS uuid[]))
                    group by assessment_id""",
                (list(M2),))
    per = {str(r['assessment_id'])[:8]: r['n'] for r in cur.fetchall()}
    print(f'  {table:32s} actor-visible={total:5d}  per-assessment={per}')

print('\n=== m2_bdj_evaluations detail ===')
cur.execute("""select evaluation_id, assessment_id, assessment_revision, evaluator_version,
                      created_at
                 from public.m2_bdj_evaluations order by created_at""")
for r in cur.fetchall():
    print('  ', dict(r))
c.rollback(); c.close()

print('\n=== project1_ai.bdj_results (the other store) ===')
c, cur = cur_for('PROJECT1_RUNTIME_DATABASE_URL')
cur.execute("""select result_id, assessment_id, assessment_revision, execution_outcome,
                      review_outcome, validation_status, finding_count, execution_mode,
                      provider_dispatched, created_at
                 from project1_ai.bdj_results order by created_at""")
for r in cur.fetchall():
    print('  ', dict(r))
c.rollback(); c.close()

print('\n=== m2_confirmed_uncertainties for the three (research objectives) ===')
c, cur = cur_for('DATABASE_URL')
for aid, label in M2.items():
    cur.execute("""select u.id, u.confirmation_id, u.created_at,
                          left(u.exact_text, 60) txt
                     from public.m2_confirmed_uncertainties u
                    where u.assessment_id = %s order by u.created_at""", (aid,))
    rows = cur.fetchall()
    print(f'  {label} ({aid[:8]}): {len(rows)} objectives')
    for r in rows[:5]:
        print('     ', r['id'], '|', (r['txt'] or '').replace('\n', ' '))
c.rollback(); c.close()

print('\n=== m2_research_objective_sources for the three ===')
c, cur = cur_for('DATABASE_URL')
for aid, label in M2.items():
    cur.execute("""select s.objective_id, s.provenance->>'owner_decision' owner_decision,
                          s.provenance->>'approval_status' approval_status,
                          s.provenance->>'assessment_revision' rev,
                          s.provenance->>'objective_contract' contract
                     from public.m2_research_objective_sources s
                     join public.m2_confirmed_uncertainties u on u.id = s.objective_id
                    where u.assessment_id = %s""", (aid,))
    rows = cur.fetchall()
    print(f'  {label}: {len(rows)} source rows')
    for r in rows[:5]:
        print('     ', dict(r))
c.rollback(); c.close()
