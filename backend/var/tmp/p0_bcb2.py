import psycopg2, json
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
TARGETS = {'MD-03209 (r25)': 'df15adf3-be2c-4751-86aa-78fda663cf93',
           'MD-03578 (r37)': '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'}
SECTIONS = ['concept_title','concept_details','product_categories','service_format',
            'offered_service_formats','customer_groups','primary_customer_group',
            'customer_occasion','concept_emphasis','business_stage','study_area',
            'concept_review_status']
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
for label, mid in TARGETS.items():
    k.execute("""select assessment_revision, confirmation_id, packet_json, lifecycle_status
                   from public.m2_business_contexts where assessment_id=%s
                  order by assessment_revision desc limit 1""", (mid,))
    row = k.fetchone()
    print(f"\n===== {label} =====")
    if not row:
        print("  NO BCB ROW"); continue
    rev, conf, packet, life = row
    print(f"  revision={rev}  confirmation={conf}  lifecycle={life}")
    body = packet.get('business_description') or packet.get('description') or {}
    if not body:
        print("  packet keys:", list(packet)[:12])
    for s in SECTIONS:
        v = body.get(s)
        if isinstance(v, dict):
            v = v.get('value', v)
        print(f"  {s:26} = {str(v)[:140]}")
