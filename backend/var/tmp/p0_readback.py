import psycopg2, psycopg2.extras, json
env={}
for line in open('var/e2e/pg18/app_pg18.env',encoding='utf-8'):
    line=line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); env[k.strip()]=v.strip()
ACTOR='32ef694a-69b0-4863-a77f-b9cf6c056b56'
def cur_for(key, actor=True):
    c=psycopg2.connect(env[key].replace('postgresql+psycopg2://','postgresql://'))
    cur=c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    if actor: cur.execute("select set_config('project1.actor_id',%s,true)",(ACTOR,))
    return c,cur

print('=== bdj_results (project1_ai) — all owner-visible ===')
c,cur=cur_for('PROJECT1_RUNTIME_DATABASE_URL')
cur.execute("""select result_id, assessment_id, assessment_revision, execution_outcome,
                      review_outcome, validation_status, finding_authority, finding_count,
                      execution_mode, provider_dispatched, source_fingerprint, created_at
               from project1_ai.bdj_results order by created_at""")
for r in cur.fetchall(): print('  ', dict(r))
c.rollback(); c.close()

print('\n=== m2_business_contexts for our three assessments ===')
c,cur=cur_for('DATABASE_URL')
for aid in ['df15adf3-be2c-4751-86aa-78fda663cf93','1ec3e873-265d-4c45-a4ed-1a121bfd66c5','0f958d15-c629-4df4-90b1-ba444e042612']:
    cur.execute("""select context_id, assessment_revision, confirmation_id, lifecycle_status,
                          schema_version, builder_version, snapshot_digest, created_at,
                          length(canonical_body) body_len
                   from public.m2_business_contexts where assessment_id=%s
                   order by assessment_revision desc""",(aid,))
    rows=cur.fetchall()
    print(f'  {aid[:8]}: {len(rows)} contexts')
    for r in rows[:4]: print('     ', dict(r))
c.rollback(); c.close()

print('\n=== m2_bdj_objective_admissions ===')
c,cur=cur_for('DATABASE_URL')
cur.execute("""select admission_id, assessment_id, objective_id, decision, policy_disposition,
                      policy_classification, confirmation_revision, created_at
               from public.m2_bdj_objective_admissions order by created_at""")
for r in cur.fetchall(): print('  ', dict(r))
c.rollback(); c.close()

print('\n=== m2_qg_active_question (selected questions) ===')
c,cur=cur_for('DATABASE_URL')
cur.execute("""select selection_id, assessment_id, objective_id, objective_kind, candidate_id,
                      assessment_revision, supersedes, recorded_at
               from public.m2_qg_active_question order by recorded_at""")
for r in cur.fetchall(): print('  ', dict(r))
c.rollback(); c.close()
