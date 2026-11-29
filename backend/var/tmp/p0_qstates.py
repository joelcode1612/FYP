import psycopg2
dsn = "postgresql://p1_ee01_runtime:ee01_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
conn = psycopg2.connect(dsn); conn.autocommit = True
cur = conn.cursor()
cur.execute("select status, count(*) from public.ee01_measurement_snapshots group by 1 order by 2 desc")
print("snapshot statuses:", cur.fetchall())
cur.execute("select campaign_id, count(*), string_agg(distinct status, ',') from public.ee01_measurement_snapshots group by 1 order by 1")
for r in cur.fetchall(): print("campaign", r[0], "n=", r[1], "states=", r[2])
