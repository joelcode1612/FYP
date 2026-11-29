import psycopg2, json
A = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
M2 = "postgresql://p1_m2_runtime:m2_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
TARGETS = {'MD-03209 (r25)': 'df15adf3-be2c-4751-86aa-78fda663cf93',
           'MD-03578 (r37)': '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'}
c = psycopg2.connect(M2); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (A,))
for label, mid in TARGETS.items():
    k.execute("""select assessment_revision, packet_json from public.m2_business_contexts
                  where assessment_id=%s order by assessment_revision desc limit 1""", (mid,))
    rev, p = k.fetchone()
    bd = p['business_description']
    print(f"\n===== {label}  source={bd.get('source')} =====")
    for key, cell in bd['sections'].items():
        val = cell.get('value')
        if isinstance(val, list): val = ', '.join(map(str, val))
        ref = cell.get('ref') or {}
        print(f"  {key:24} = {str(val)[:110]}")
        print(f"  {'':24}   ref: item={ref.get('item_key')} state={ref.get('answer_state')} rev={str(ref.get('answer_revision_id'))[:8]}")
    print("  limitations:", (p.get('limitations') or [])[:3])
