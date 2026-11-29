import psycopg2, json
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("""select packet_json from public.m2_business_contexts
              where assessment_id='df15adf3-be2c-4751-86aa-78fda663cf93'
              order by assessment_revision desc limit 1""")
p = k.fetchone()[0]
print("top-level keys:", list(p))
for kk in p:
    v = p[kk]
    print(f"  {kk:24} {type(v).__name__}  {str(v)[:120]}")
