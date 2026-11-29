import psycopg2
AI = "postgresql://p1ai_engine:p1ai_engine_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(AI); c.autocommit = True
k = c.cursor()
k.execute("""select c.relname, c.relrowsecurity, c.relforcerowsecurity
               from pg_class c join pg_namespace n on n.oid=c.relnamespace
              where n.nspname='project1_ai' and c.relname like 'explanation%'""")
print("rls:", k.fetchall())
k.execute("select polname, polcmd from pg_policy p join pg_class c on c.oid=p.polrelid where c.relname='explanation_results'")
print("policies:", k.fetchall())
k.execute("select count(*) from project1_ai.explanation_results")
print("count as engine:", k.fetchone()[0])
k.execute("select set_config('project1.actor_id','32ef694a-69b0-4863-a77f-b9cf6c056b56',false)")
k.execute("select count(*) from project1_ai.explanation_results")
print("count with actor:", k.fetchone()[0])
k.execute("select count(*) from project1_ai.runs")
print("runs:", k.fetchone()[0])
k.execute("select count(*) from project1_ai.bdj_results")
print("bdj_results:", k.fetchone()[0])
