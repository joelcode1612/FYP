import psycopg2
A='32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2="postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(M2); c.autocommit=True; k=c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("""select column_name from information_schema.columns
              where table_schema='public' and table_name='m2_bdj_objective_admissions'
              order by ordinal_position""")
cols=[r[0] for r in k.fetchall()]; print("admission cols:", cols)
sel=[x for x in cols if x in ('admission_id','objective_id','actor_user_id','owner_user_id','decided_by','created_at','decision','confirmation_revision')]
k.execute(f"select {','.join(sel)} from public.m2_bdj_objective_admissions where admission_id=%s",
          ('9df1038f-c8a4-4e5d-a403-fd9b9298fb71',))
print(dict(zip(sel, k.fetchone())))
k.execute("""select column_name from information_schema.columns
              where table_schema='public' and table_name='m2_confirmed_uncertainties'
              order by ordinal_position""")
print("\nuncertainty cols:", [r[0] for r in k.fetchall()])
