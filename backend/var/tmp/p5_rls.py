import psycopg2
DB="postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(DB); c.autocommit=True; k=c.cursor()
for t in ('bdj_results','explanation_results','bdj_objective_dispositions'):
    print(f"\n===== {t} =====")
    k.execute("""select relrowsecurity, relforcerowsecurity, pg_get_userbyid(relowner)
                   from pg_class where oid = ('project1_ai.'||%s)::regclass""",(t,))
    row=k.fetchone()
    if not row: print("  (absent)"); continue
    print(f"  rls={row[0]} force={row[1]} owner={row[2]}")
    k.execute("""select polname, polcmd, polpermissive, pg_get_expr(polqual,polrelid),
                        pg_get_expr(polwithcheck,polrelid)
                   from pg_policy where polrelid=('project1_ai.'||%s)::regclass""",(t,))
    for p in k.fetchall(): print("  policy:", p)
    k.execute("""select grantee, string_agg(privilege_type, ',' order by privilege_type)
                   from information_schema.role_table_grants
                  where table_schema='project1_ai' and table_name=%s
                  group by grantee order by grantee""",(t,))
    for g in k.fetchall(): print("  grant:", g)
