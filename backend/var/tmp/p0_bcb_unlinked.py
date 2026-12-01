import psycopg2
A='32ef694a-69b0-4863-a77f-b9cf6c056b56'
DB="postgresql://sitewise_e2e:sitewise_e2e_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c=psycopg2.connect(DB); c.autocommit=True; k=c.cursor()
k.execute("""select a.assessment_id, a.property_id, a.property_selected_at is not null
               from public.assessment a
              where a.user_id=%s and a.property_selected_at is not null
              order by a.created_at""",(A,))
rows=k.fetchall(); print(f"openable reports: {len(rows)}")
k.execute("select count(*) from public.m2_assessment_links"); print("links (unbound count):", k.fetchone())
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
k.execute("select marketplace_assessment_id, m2_assessment_id from public.m2_assessment_links")
linked={str(r[0]):str(r[1]) for r in k.fetchall()}
print(f"links (bound): {len(linked)}")
for aid, pid, _ in rows:
    print(f"  {pid:10} {aid}  {'LINKED' if str(aid) in linked else 'NO LINK'}")
