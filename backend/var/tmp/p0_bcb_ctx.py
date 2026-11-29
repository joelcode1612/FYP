import psycopg2
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(M2); c.autocommit = True; k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
T = {'MD-03209':'df15adf3-be2c-4751-86aa-78fda663cf93','MD-03578':'1ec3e873-265d-4c45-a4ed-1a121bfd66c5'}
for label, mid in T.items():
    print(f"\n===== {label} {mid} =====")
    k.execute("""select context_id, assessment_revision, builder_version, lifecycle_status,
                        left(packet_hash,16), created_at, confirmation_id
                   from public.m2_business_contexts where assessment_id=%s
                  order by assessment_revision desc""", (mid,))
    for r in k.fetchall(): print("  ", r)
