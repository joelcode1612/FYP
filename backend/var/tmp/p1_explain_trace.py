import psycopg2
AI = "postgresql://p1ai_engine:p1ai_engine_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(AI); c.autocommit = True
k = c.cursor()
k.execute("""select table_name from information_schema.tables
 where table_schema='project1_ai' order by 1""")
print("project1_ai tables:", [r[0] for r in k.fetchall()])
