import psycopg2
DB="postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(DB); c.autocommit=True; k=c.cursor()
k.execute("""select r.rolname as member, g.rolname as grp
               from pg_auth_members m
               join pg_roles r on r.oid=m.member
               join pg_roles g on g.oid=m.roleid
              where r.rolname like 'p1ai%' or g.rolname like 'p1ai%'
              order by 1,2""")
for r in k.fetchall(): print(r)
