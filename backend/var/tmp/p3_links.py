import psycopg2
T = 'df15adf3-be2c-4751-86aa-78fda663cf93'
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("select count(*) from public.m2_assessment_links"); print("links UNBOUND:", k.fetchone()[0])
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("select count(*) from public.m2_assessment_links"); print("links BOUND  :", k.fetchone()[0])
k.execute("""select link_id, m2_assessment_id, marketplace_assessment_id, created_at, revoked_at
               from public.m2_assessment_links order by created_at""")
for r in k.fetchall(): print("  ", r)
