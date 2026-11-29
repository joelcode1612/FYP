import psycopg2
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("""select table_schema||'.'||table_name||'.'||column_name
               from information_schema.columns
              where column_name ilike '%marketplace%' order by 1""")
print("marketplace cols:", k.fetchall())
k.execute("""select table_schema||'.'||table_name from information_schema.tables
              where table_schema not in ('pg_catalog','information_schema') order by 1""")
print("tables:", [r[0] for r in k.fetchall()][:60])
