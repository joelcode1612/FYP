import psycopg2
T = 'df15adf3-be2c-4751-86aa-78fda663cf93'
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("select count(*) from public.m2_assessments"); print("m2_assessments rows:", k.fetchone()[0])
k.execute("select id, owner_user_id, instrument_id, revision, confirmed_revision from public.m2_assessments where id=%s", (T,))
print("m2_assessments row:", k.fetchone())

k.execute("select * from public.m2_workflow_summary where assessment_id=%s", (T,))
row = k.fetchone()
print("\nm2_workflow_summary:")
for d, v in zip(k.description, row or []):
    print(f"  {d[0]:26} = {str(v)[:200]}")

k.execute("select * from public.m2_workflow_campaigns where assessment_id=%s", (T,))
row = k.fetchone()
print("\nm2_workflow_campaigns:")
for d, v in zip(k.description, row or []):
    print(f"  {d[0]:26} = {str(v)[:400]}")

k.execute("""select assessment_revision, actor_user_id, left(snapshot_digest,16), created_at
               from public.m2_confirmation_snapshots where assessment_id=%s order by 1""", (T,))
print("\nconfirmations:", k.fetchall())
k.execute("select id, assessment_id, owner_user_id, release_id from public.cq_campaigns where assessment_id=%s", (T,))
print("cq_campaigns:", k.fetchall())
