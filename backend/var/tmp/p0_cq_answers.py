"""P0-02 / P1-04 — CQ answer persistence and option aggregation.

Read-only. Aggregates selected options from the CQ answer store and reconciles
them against the persisted EE-01 category cells. No writes, no snapshots rebuilt.
"""
import json

import psycopg2
import psycopg2.extras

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

print('=== snapshots with measurement content ===')
cur.execute("""
  select s.id, s.assessment_id, s.campaign_id, s.release_id, s.slot_id,
         s.question_version, s.status, s.q, s.s, s.a, s.v,
         (select count(*) from public.ee01_category_cells c
           where c.snapshot_id = s.id and c.v > 0) cells_with_v,
         (select sum(c.x) from public.ee01_category_cells c
           where c.snapshot_id = s.id) x_total
    from public.ee01_measurement_snapshots s
   order by s.created_at""")
rows = cur.fetchall()
for r in rows:
    print('  %s slot=%-4s q=%-4s s=%-4s a=%-4s v=%-4s status=%-12s cells_v>0=%-3s x_sum=%s'
          % (str(r['id'])[:8], r['slot_id'], r['q'], r['s'], r['a'], r['v'],
             r['status'], r['cells_with_v'], r['x_total']))

print('\n=== one snapshot: persisted cells vs independent aggregation ===')
cur.execute("""
  select id, campaign_id, release_id, slot_id, q, s, a, v, counts_json
    from public.ee01_measurement_snapshots
   where v > 0
   order by created_at desc limit 1""")
snap = cur.fetchone()
print('  snapshot', str(snap['id'])[:8], 'campaign', str(snap['campaign_id'])[:8],
      'release', str(snap['release_id'])[:8], 'slot', snap['slot_id'])
print('  Q/S/A/V =', snap['q'], snap['s'], snap['a'], snap['v'])
print('  counts_json =', json.dumps(snap['counts_json'])[:300])

cur.execute("""
  select code, x, v, percentage, status
    from public.ee01_category_cells
   where snapshot_id = %s order by code""", (str(snap['id']),))
cells = {r['code']: dict(r) for r in cur.fetchall()}
print('  persisted cells:', len(cells))

# Independent aggregation: distinct sessions whose effective answer for this
# slot is substantive, exploded over the selected option codes.
cur.execute("""
  with eff as (
    select ea.session_id, ar.value_json
      from public.cq_effective_answers ea
      join public.cq_answer_revisions ar on ar.id = ea.answer_event_id
      join public.cq_sessions cs on cs.id = ea.session_id
     where ea.slot_id = %s
       and ea.state = 'ANSWERED_SUBSTANTIVE'
       and cs.campaign_id = %s
       and cs.release_id = %s
  ), exploded as (
    select e.session_id, t.code
      from eff e
      cross join lateral (
        select jsonb_array_elements_text(e.value_json) as code
         where jsonb_typeof(e.value_json) = 'array'
        union all
        select trim(both '"' from e.value_json::text) as code
         where jsonb_typeof(e.value_json) <> 'array'
      ) t
  )
  select code, count(distinct session_id) n
    from exploded group by code order by code""",
            (snap['slot_id'], str(snap['campaign_id']), str(snap['release_id'])))
agg = {r['code']: r['n'] for r in cur.fetchall()}

cur.execute("""
  select count(distinct ea.session_id) n
    from public.cq_effective_answers ea
    join public.cq_sessions cs on cs.id = ea.session_id
   where ea.slot_id = %s and ea.state = 'ANSWERED_SUBSTANTIVE'
     and cs.campaign_id = %s and cs.release_id = %s""",
            (snap['slot_id'], str(snap['campaign_id']), str(snap['release_id'])))
agg_v = cur.fetchone()['n']

print('  aggregated V =', agg_v, '| snapshot v =', snap['v'])
print('  %-24s %8s %8s %8s' % ('code', 'agg_x', 'cell_x', 'cell_v'))
mismatch = []
for code in sorted(set(cells) | set(agg)):
    cell = cells.get(code) or {}
    a = agg.get(code, 0)
    p = cell.get('x')
    flag = '' if p is None or int(p) == int(a) else '  <-- MISMATCH'
    if flag:
        mismatch.append(code)
    print('  %-24s %8s %8s %8s%s' % (code, a, p, cell.get('v'), flag))
print('  mismatches:', mismatch or 'none')

c.rollback()
c.close()
