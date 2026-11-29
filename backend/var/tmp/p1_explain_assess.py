import psycopg2
APP = "postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(APP); c.autocommit = True
k = c.cursor()
k.execute("""select assessment_id, property_id, user_id, status, property_selected_at
               from public.assessment where assessment_id='df15adf3-be2c-4751-86aa-78fda663cf93'""")
print("assessment:", k.fetchone())
