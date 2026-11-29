import psycopg2
dsn = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
conn = psycopg2.connect(dsn); conn.autocommit = True
cur = conn.cursor()
cur.execute("""select count(*),
                      count(property_selected_at),
                      count(report_generated_at),
                      count(requirements_saved_at),
                      count(*) filter (where status='completed')
                 from public.assessment""")
print("total / prop_sel / rgen / req / completed =", cur.fetchone())
print("--- the three named records ---")
cur.execute("""select a.assessment_id, a.property_id, a.status, a.property_selected_at,
                      a.report_generated_at, a.requirements_saved_at,
                      (select count(*) from public.m2_confirmation_snapshots m where m.assessment_id=a.assessment_id)
                 from public.assessment a
                where a.property_id in ('MD-03578','MD-03209','EP-02638')
                order by a.property_id, a.created_at""")
for r in cur.fetchall(): print(r)
