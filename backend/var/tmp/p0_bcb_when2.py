import psycopg2
A='32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2="postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(M2); c.autocommit=True; k=c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("""select column_name, data_type from information_schema.columns
              where table_schema='public' and table_name='m2_research_objective_sources'
              order by ordinal_position""")
print("objective_sources cols:", [r[0] for r in k.fetchall()])
k.execute("""select * from public.m2_research_objective_sources
              where objective_id=%s""", ('9f3158b1-90b3-4e04-ab94-98c2121c192a',))
cur_desc=[d[0] for d in k.description]
for r in k.fetchall():
    for col,val in zip(cur_desc,r):
        if col in ('provenance','exact_text'): continue
        print(f"   {col} = {val}")
    print("   provenance keys =", list((r[cur_desc.index('provenance')] or {}).keys()))
k.execute("""select table_name from information_schema.tables
              where table_schema='public' and (table_name like '%ledger%' or table_name like '%event%')""")
print("\ncandidate tables:", [r[0] for r in k.fetchall()])
