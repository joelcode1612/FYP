import psycopg2
CQ = "postgresql://p1_cq_publisher:cq_publisher_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(CQ); c.autocommit = True
k = c.cursor()
k.execute("select id, assessment_id, owner_user_id, release_id from public.cq_campaigns where id='de3121ff-8e96-46dc-9330-1cc438b143a5'")
print("campaign:", k.fetchone())
