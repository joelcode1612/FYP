"""Reconcile persisted EE-01 cells against the FROZEN source units.

The live answer store keeps growing; a snapshot is frozen at its cutoff. The
reproducible basis is ee01_source_units, not cq_effective_answers.
"""
import json
import psycopg2, psycopg2.extras

env = {}
for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    env[k.strip()] = v.strip()

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
c = psycopg2.connect(env['EE01_DATABASE_URL'].replace('postgresql+psycopg2://', 'postgresql://'))
cur = c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("select set_config('project1.actor_id',%s,true)", (ACTOR,))

cur.execute("""
  select id, assessment_id, campaign_id, release_id, slot_id, question_version,
         q, s, a, v, cutoff
    from public.ee01_measurement_snapshots
   where v > 0 order by campaign_id, slot_id, created_at""")
snaps = cur.fetchall()

FROZEN = """
  with u as (
    select session_id,
           source_json->>'state' as state,
           source_json->>'value' as value
      from public.ee01_source_units
     where snapshot_id = %s
  ), exploded as (
    select u.session_id, t.code
      from u
      cross join lateral (
        select jsonb_array_elements_text(
                 CASE WHEN left(u.value, 1) = '['
                      THEN CAST(u.value AS jsonb) END) as code
         where u.value is not null and left(u.value, 1) = '['
        union all
        select trim(both '"' from u.value) as code
         where u.value is not null and left(u.value, 1) <> '['
      ) t
     where u.state = 'ANSWERED_SUBSTANTIVE'
  )
  select code, count(distinct session_id) n from exploded group by code order by code
"""
FROZEN_V = """
  select count(distinct session_id) n from public.ee01_source_units
   where snapshot_id = %s and source_json->>'state' = 'ANSWERED_SUBSTANTIVE'
"""

print('%-9s %-4s %4s %4s %4s %4s %6s %7s %s'
      % ('snap', 'slot', 'Q', 'S', 'A', 'V', 'frzV', 'x_sum', 'verdict'))
ok = bad = 0
rows_out = []
for s in snaps:
    cur.execute(FROZEN, (str(s['id']),))
    agg = {r['code']: int(r['n']) for r in cur.fetchall()}
    cur.execute(FROZEN_V, (str(s['id']),))
    frz_v = int(cur.fetchone()['n'])
    cur.execute("""select code, x, v, percentage, status from public.ee01_category_cells
                    where snapshot_id=%s order by code""", (str(s['id']),))
    cells = {r['code']: dict(r) for r in cur.fetchall()}

    diffs = []
    for code in sorted(set(cells) | set(agg)):
        cell = cells.get(code) or {}
        cx = cell.get('x')
        if cx is not None and int(cx) != agg.get(code, 0):
            diffs.append('%s(agg=%d,cell=%d)' % (code, agg.get(code, 0), int(cx)))
    verdict = 'OK' if (not diffs and frz_v == int(s['v'])) else 'DIFF'
    if verdict == 'OK':
        ok += 1
    else:
        bad += 1
    print('%-9s %-4s %4s %4s %4s %4s %6d %7d %s'
          % (str(s['id'])[:8], s['slot_id'], s['q'], s['s'], s['a'], s['v'],
             frz_v, sum(agg.values()), verdict))
    if diffs:
        print('        diffs:', diffs)
    rows_out.append((s, agg, cells, frz_v))

print('\nFROZEN reconciliation OK: %d | DIFF: %d' % (ok, bad))

# Full detail for the largest current campaign, one slot each way.
print('\n=== deliverable detail: campaign with Q=142 ===')
for s, agg, cells, frz_v in rows_out:
    if int(s['q']) != 142:
        continue
    print('\nslot %s (snapshot %s, V=%d)' % (s['slot_id'], str(s['id'])[:8], s['v']))
    for code in sorted(cells):
        cell = cells[code]
        pct = cell['percentage']
        print('   %-26s x=%-4s v=%-4s pct=%-8s status=%-24s agg=%s'
              % (code, cell['x'], cell['v'], pct, cell['status'], agg.get(code, 0)))

c.rollback()
c.close()
