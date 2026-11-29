import psycopg2, json
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
TARGETS = {'MD-03209': 'df15adf3-be2c-4751-86aa-78fda663cf93',
           'MD-03578': '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'}
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("""select column_name from information_schema.columns
              where table_schema='public' and table_name='m2_business_contexts' order by ordinal_position""")
print("m2_business_contexts cols:", [r[0] for r in k.fetchall()])
for label, mid in TARGETS.items():
    k.execute("""select * from public.m2_business_contexts where assessment_id=%s
                  order by created_at desc""", (mid,))
    rows = k.fetchall()
    print(f"\n=== {label} ({mid[:8]}) rows={len(rows)} ===")
    for row in rows:
        for d, v in zip(k.description, row):
            s = str(v)
            print(f"  {d[0]:26} = {s[:300]}")
        print("  ---")
