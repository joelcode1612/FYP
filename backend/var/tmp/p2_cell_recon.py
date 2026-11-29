"""Re-derive every EE-01 cell from the frozen units using the exact production rule.

Rule (ee01_service.py:184-186, 190-192):
  categories = {code: [code] for code in substantive_codes}
  if qid == 'Q05' and {'PROB_YES','DEF_YES'} <= set(categories):
      categories['TOP_TWO_STATED_INTEREST'] = ['PROB_YES','DEF_YES']
  x = sum(qualified and shown and state=='ANSWERED_SUBSTANTIVE'
          and value intersects codes)
"""
import psycopg2, json

EE = "postgresql://p1_ee01_runtime:ee01_runtime_dev_only@127.0.0.1:5544/project1_pg18_migrated_tests"
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

c = psycopg2.connect(EE); c.autocommit = True
k = c.cursor()
k.execute("select set_config('project1.actor_id', %s, false)", (ACTOR,))

k.execute("""select id, campaign_id, slot_id, q, s, a, v, status, counts_json, metadata_json
               from public.ee01_measurement_snapshots order by slot_id, cutoff""")
snaps = k.fetchall()

def cells_of(sid):
    k.execute("select code, x, v, status from public.ee01_category_cells where snapshot_id=%s order by code", (sid,))
    return {r[0]: (r[1], r[2], r[3]) for r in k.fetchall()}

def units_of(sid):
    k.execute("select source_json from public.ee01_source_units where snapshot_id=%s", (sid,))
    return [r[0] for r in k.fetchall()]

tot = same = diff = 0
report = []
for sid, camp, slot, q, s, a, v, status, counts, meta in snaps:
    units = units_of(sid)
    persisted = cells_of(sid)
    codes = sorted(persisted)
    subst = [cd for cd in codes if cd != 'TOP_TWO_STATED_INTEREST']
    derived = {cd: [cd] for cd in subst}
    if slot == 'Q05' and {'PROB_YES', 'DEF_YES'} <= set(derived):
        derived['TOP_TWO_STATED_INTEREST'] = ['PROB_YES', 'DEF_YES']
    for code, cl in derived.items():
        x = 0
        for u in units:
            if not (u.get('qualified') and u.get('shown') and u.get('state') == 'ANSWERED_SUBSTANTIVE'):
                continue
            val = u.get('value')
            vals = val if isinstance(val, list) else [val]
            if set(vals) & set(cl):
                x += 1
        p = persisted.get(code)
        if p is None:
            continue
        tot += 1
        if p[0] == x:
            same += 1
        else:
            diff += 1
            report.append((slot, camp[:8], code, 'persisted', p[0], 'rederived', x, 'V', v, 'units', len(units)))

print(f"cells compared: {tot}   exact: {same}   differ: {diff}")
for r in report:
    print("  DIFF", r)
