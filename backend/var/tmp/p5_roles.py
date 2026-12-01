import psycopg2
DB="postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(DB); c.autocommit=True; k=c.cursor()
k.execute("""select rolname, rolsuper, rolbypassrls, rolcanlogin, rolcreatedb
               from pg_roles where rolname not like 'pg\_%' order by rolname""")
print(f"{'role':24} super bypass login createdb")
for r in k.fetchall(): print(f"{r[0]:24} {str(r[1]):5} {str(r[2]):6} {str(r[3]):5} {str(r[4])}")
k.execute("select version()"); print("\n", k.fetchone()[0])
k.execute("""select nspname, pg_get_userbyid(nspowner),
                    has_schema_privilege('p1ai_engine', nspname, 'CREATE') as eng_create,
                    has_schema_privilege('p1ai_audit', nspname, 'CREATE') as aud_create
               from pg_namespace where nspname in ('project1_ai','public')""")
print("\n", k.fetchall())
