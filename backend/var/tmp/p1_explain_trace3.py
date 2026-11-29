import psycopg2
APP = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(APP); c.autocommit = True
k = c.cursor()
k.execute("select status, count(*) from public.ml_explanation_cache group by 1 order by 2 desc")
print("ml_explanation_cache:", k.fetchall())
k.execute("""select cache_key, property_id, model_name, model_version, status,
                    left(artifact_sha256,12), left(background_sha256,12), method,
                    created_at, updated_at
               from public.ml_explanation_cache order by updated_at desc limit 6""")
for r in k.fetchall(): print(r)
