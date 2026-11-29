import psycopg2, json
CQ = "postgresql://p1_cq_publisher:cq_publisher_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(CQ); c.autocommit = True
k = c.cursor()
k.execute("select id, assessment_id, release_id from public.cq_campaigns where id::text like '854beed3%'")
row = k.fetchone()
print("campaign row:", row)
camp, assess, rel = row
k.execute("select manifest_json from public.cq_manifest_releases where release_id=%s", (rel,))
mj = k.fetchone()[0]
qs = mj['questions']
print("manifest questions:", len(qs))
for q in qs:
    print("  ", q['id'], q.get('type'), "codes:", len(q.get('codes') or []))
k.execute("select question_id, count(*) from public.cq_question_assignments where release_id=%s group by 1 order by 1", (rel,))
print("assignments by question:", k.fetchall())
