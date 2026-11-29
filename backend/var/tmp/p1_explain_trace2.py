import psycopg2
AI = "postgresql://p1ai_engine:p1ai_engine_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(AI); c.autocommit = True
k = c.cursor()
for t in ('explanation_results','explanation_result_validations'):
    k.execute("select column_name, data_type from information_schema.columns where table_schema='project1_ai' and table_name=%s order by ordinal_position", (t,))
    print(t, "->", [r[0] for r in k.fetchall()])
k.execute("select count(*) from project1_ai.explanation_results")
print("results:", k.fetchone()[0])
k.execute("select count(*) from project1_ai.explanation_result_validations")
print("validations:", k.fetchone()[0])
