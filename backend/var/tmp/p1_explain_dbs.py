import psycopg2
base = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/"
c = psycopg2.connect(base + "project1_pg18_migrated_tests"); c.autocommit = True
k = c.cursor()
k.execute("select datname from pg_database where datistemplate=false order by 1")
dbs = [r[0] for r in k.fetchall()]
print("databases:", dbs)
for db in dbs:
    try:
        d = psycopg2.connect(base + db); d.autocommit = True
        kk = d.cursor()
        kk.execute("""select table_schema||'.'||table_name from information_schema.tables
                       where table_name in ('explanation_results','ml_explanation_cache')""")
        found = [r[0] for r in kk.fetchall()]
        if found:
            out = []
            for f in found:
                kk.execute(f"select count(*) from {f}")
                out.append((f, kk.fetchone()[0]))
            print(db, "->", out)
        d.close()
    except Exception as e:
        print(db, "ERR", type(e).__name__)
