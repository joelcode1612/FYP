import psycopg2
dsn = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
conn = psycopg2.connect(dsn); conn.autocommit = True
cur = conn.cursor()
cur.execute("""select column_name from information_schema.columns
 where table_schema='public' and table_name='m2_confirmation_snapshots' order by ordinal_position""")
print([r[0] for r in cur.fetchall()])
cur.execute("select count(*) from public.m2_confirmation_snapshots")
print("rows:", cur.fetchone()[0])
