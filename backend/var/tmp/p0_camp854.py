import psycopg2, json
CQ = "postgresql://p1_cq_publisher:cq_publisher_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
c = psycopg2.connect(CQ); c.autocommit = True
k = c.cursor()
k.execute("select campaign_id from public.cq_campaigns where campaign_id::text like '854beed3%'")
row = k.fetchone(); print("campaign:", row)
if not row:
    k.execute("select campaign_id, created_at from public.cq_campaigns order by created_at desc limit 5")
    print("recent:", k.fetchall()); raise SystemExit
camp = row[0]
k.execute("select release_id, manifest_json from public.cq_manifest_releases r join public.cq_campaigns cc on cc.release_id=r.release_id where cc.campaign_id=%s", (camp,))
rel, mj = k.fetchone()
print("release:", rel)
qs = mj['questions']
print("questions:", len(qs))
for q in qs:
    print(" ", q['id'], q.get('type'), "codes=", len(q.get('codes') or []))
k.execute("select slot_id, question_id, status from public.cq_question_assignments where campaign_id=%s order by question_id", (camp,))
rows = k.fetchall()
print("assignments:", len(rows))
for r in rows: print("  ", r)
