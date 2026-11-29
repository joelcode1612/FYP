import psycopg2
dsn = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
conn = psycopg2.connect(dsn); conn.autocommit = True
cur = conn.cursor()
cur.execute("""select column_name, data_type from information_schema.columns
 where table_schema='public' and table_name='assessment' order by ordinal_position""")
for r in cur.fetchall(): print(r)
print("---")
cur.execute("""select assessment_id, status, property_selected_at, report_generated_at,
                      current_stage_key, property_id
                 from public.assessment order by created_at""")
for r in cur.fetchall(): print(r)
