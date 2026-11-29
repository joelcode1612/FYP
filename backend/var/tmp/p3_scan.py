import psycopg2
TARGET = 'df15adf3-be2c-4751-86aa-78fda663cf93'
ROLES = {
 'app':  "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests",
 'm2':   "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests",
 'cq':   "postgresql://p1_cq_publisher:cq_publisher_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests",
 'ee':   "postgresql://p1_ee01_runtime:ee01_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests",
 'ai':   "postgresql://p1ai_engine:p1ai_engine_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests",
}
for name, dsn in ROLES.items():
    c = psycopg2.connect(dsn); c.autocommit = True
    k = c.cursor()
    try:
        k.execute("select set_config('project1.actor_id','32ef694a-69b0-4863-a77f-b9cf6c056b56',false)")
    except Exception:
        c.rollback()
    k.execute("""select table_schema, table_name from information_schema.columns
                  where column_name in ('assessment_id','m2_assessment_id')
                    and table_schema in ('public','project1_ai')
                  group by 1,2 order by 1,2""")
    tables = k.fetchall()
    for sch, tab in tables:
        try:
            k.execute(f"select count(*) from {sch}.{tab} where assessment_id = %s", (TARGET,))
            n = k.fetchone()[0]
            if n:
                print(f"  {name:4} {sch}.{tab}: {n}")
        except Exception:
            c.rollback()
    c.close()
print("scan complete")
