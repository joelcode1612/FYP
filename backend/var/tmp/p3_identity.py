import psycopg2
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
APP = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
TARGET = 'df15adf3-be2c-4751-86aa-78fda663cf93'

m = psycopg2.connect(M2); m.autocommit = True
k = m.cursor()
for t in ('m2_assessments', 'assessment_workflow_projection', 'm2_workflow_campaigns'):
    k.execute("""select column_name from information_schema.columns
                  where table_schema='public' and table_name=%s order by ordinal_position""", (t,))
    print(t, '->', [r[0] for r in k.fetchall()])

print("\n-- does m2_assessments carry a marketplace id? --")
try:
    k.execute("select * from public.m2_assessments where id=%s", (TARGET,))
    row = k.fetchone()
    if row:
        for d, v in zip(k.description, row):
            print(f"  {d[0]:28} = {v}")
    else:
        print("  not found as id")
except Exception as e:
    print("  ERR", e)
