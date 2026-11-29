import psycopg2, json
A='32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2="postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(M2); c.autocommit=True; k=c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("select provenance from public.m2_research_objective_sources where objective_id=%s",
          ('9f3158b1-90b3-4e04-ab94-98c2121c192a',))
p=k.fetchone()[0]
for key in ('origin','approval_status','objective_contract','objective_version','policy_version',
            'policy_disposition','owner_decision','admission_id','proposal_id','finding_id',
            'confirmation_id','assessment_revision','context_packet_hash'):
    v=p.get(key)
    print(f"  {key:22} = {str(v)[:90]}")
print("  source_refs           =", json.dumps(p.get('source_refs'))[:300])
print("\n-- admissions for this assessment (newest first) --")
k.execute("""select admission_id, objective_id, decision, policy_classification,
                    policy_disposition, confirmation_revision, created_at
               from public.m2_bdj_objective_admissions
              where assessment_id=%s order by created_at desc limit 5""",
          ('df15adf3-be2c-4751-86aa-78fda663cf93',))
for r in k.fetchall(): print("  ", r)
