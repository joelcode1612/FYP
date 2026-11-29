import psycopg2
T = 'df15adf3-be2c-4751-86aa-78fda663cf93'
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
CQ = "postgresql://p1_cq_publisher:cq_publisher_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(CQ); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("select id, assessment_id, release_id, created_at from public.cq_campaigns where assessment_id=%s order by created_at", (T,))
for r in k.fetchall(): print("campaign:", r)
k.execute("select id from public.cq_campaigns order by created_at")
print("all campaign ids:", [str(r[0])[:8] for r in k.fetchall()])
