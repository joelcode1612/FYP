import psycopg2, json
CQ = "postgresql://p1_cq_publisher:cq_publisher_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(CQ); c.autocommit = True
k = c.cursor()
k.execute("select column_name from information_schema.columns where table_schema='public' and table_name='cq_campaigns' order by ordinal_position")
print("cq_campaigns cols:", [r[0] for r in k.fetchall()])
k.execute("select column_name from information_schema.columns where table_schema='public' and table_name='cq_question_assignments' order by ordinal_position")
print("assignments cols:", [r[0] for r in k.fetchall()])
