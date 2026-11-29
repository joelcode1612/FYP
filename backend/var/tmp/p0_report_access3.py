import psycopg2
dsn = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
conn = psycopg2.connect(dsn); conn.autocommit = True
cur = conn.cursor()
cur.execute("""select assessment_id, status, property_selected_at, requirements_saved_at,
                      report_generated_at, property_id, created_at
                 from public.assessment order by created_at""")
rows = cur.fetchall()
print("COUNT:", len(rows))
for r in rows:
    print(r[0], "|", r[1], "| prop_sel:", r[2], "| req:", r[3], "| rgen:", r[4], "|", r[5], "|", r[6])
