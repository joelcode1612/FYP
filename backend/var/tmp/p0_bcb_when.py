import psycopg2
A='32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2="postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(M2); c.autocommit=True; k=c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
MID='df15adf3-be2c-4751-86aa-78fda663cf93'
k.execute("""select id, revision, confirmed_revision, created_at
               from public.m2_assessments where id=%s""",(MID,))
print("assessment:", k.fetchone())
k.execute("""select id, assessment_revision, snapshot_digest, created_at
               from public.m2_confirmation_snapshots where assessment_id=%s
              order by assessment_revision desc limit 3""",(MID,))
print("confirmations:", *k.fetchall(), sep="\n  ")
k.execute("""select objective_id, created_at, provenance->>'objective_contract'
               from public.m2_research_objective_sources where objective_id=%s""",
          ('9f3158b1-90b3-4e04-ab94-98c2121c192a',))
print("objective sources:", k.fetchall())
k.execute("""select table_name from information_schema.tables
              where table_schema='public' and (table_name like '%ledger%' or table_name like '%objective%')""")
print("candidate tables:", [r[0] for r in k.fetchall()])
