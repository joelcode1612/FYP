import psycopg2
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("select * from public.m2_assessment_links limit 0")
print("cols:", [d[0] for d in k.description])
k.execute("select marketplace_assessment_id, m2_assessment_id from public.m2_assessment_links where m2_assessment_id='df15adf3-be2c-4751-86aa-78fda663cf93'")
print("link:", k.fetchall())
k.execute("select count(*) from public.m2_assessment_links")
print("links:", k.fetchone()[0])
