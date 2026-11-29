import os, psycopg2
dsn = os.environ.get("P1_DSN") or "postgresql+psycopg2://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
dsn = dsn.replace("postgresql+psycopg2://", "postgresql://")
conn = psycopg2.connect(dsn); conn.autocommit = True
cur = conn.cursor()
cur.execute("select current_user, current_database(), version()")
print("IDENT:", cur.fetchone()[:2])
# find assessment table
cur.execute("""select table_schema, table_name from information_schema.columns
 where column_name='property_selected_at' order by 1,2""")
print("COLS:", cur.fetchall())
cur.execute("""select table_schema, table_name from information_schema.columns
 where column_name='report_generated_at' order by 1,2""")
print("RGEN:", cur.fetchall())
