import psycopg2
APP = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
EE  = "postgresql://p1_ee01_runtime:ee01_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
a = psycopg2.connect(APP); a.autocommit = True
c = a.cursor()
c.execute("select user_id from public.assessment where assessment_id='ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137'")
actor = c.fetchone()[0]
print("actor:", actor)
e = psycopg2.connect(EE); e.autocommit = True
k = e.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (str(actor),))
k.execute("select status, count(*) from public.ee01_measurement_snapshots group by 1 order by 2 desc")
print("statuses:", k.fetchall())
k.execute("select campaign_id, count(*), string_agg(distinct status, ',') from public.ee01_measurement_snapshots group by 1 order by 1")
for r in k.fetchall(): print("campaign", r[0], "n=", r[1], "states=", r[2])
