"""Reconcile every measured slot: CQ selections vs persisted EE-01 cells."""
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
  select id, assessment_id, campaign_id, release_id, slot_id, q, s, a, v, counts_json
    from public.ee01_measurement_snapshots
   where v > 0 order by campaign_id, slot_id, created_at""")
snaps = cur.fetchall()

AGG = """
  with eff as (
    select ea.session_id, ar.value_json
      from public.cq_effective_answers ea
      join public.cq_answer_revisions ar on ar.id = ea.answer_event_id
      join public.cq_sessions cs on cs.id = ea.session_id
     where ea.slot_id = %s and ea.state = 'ANSWERED_SUBSTANTIVE'
       and cs.campaign_id = %s and cs.release_id = %s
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
  select code, count(distinct session_id) n from exploded group by code order by code
"""
V_SQL = """
  select count(distinct ea.session_id) n
    from public.cq_effective_answers ea
    join public.cq_sessions cs on cs.id = ea.session_id
   where ea.slot_id = %s and ea.state = 'ANSWERED_SUBSTANTIVE'
     and cs.campaign_id = %s and cs.release_id = %s
"""

print('%-9s %-4s %4s %4s %4s %4s %6s %6s %s'
      % ('snap', 'slot', 'Q', 'S', 'A', 'V', 'aggV', 'x_sum', 'reconciliation'))
ok = bad = 0
detail = []
for s in snaps:
    key = (s['slot_id'], str(s['campaign_id']), str(s['release_id']))
    cur.execute(AGG, key)
    agg = {r['code']: int(r['n']) for r in cur.fetchall()}
    cur.execute(V_SQL, key)
    agg_v = int(cur.fetchone()['n'])

    cur.execute("""select code, x, v, status from public.ee01_category_cells
                    where snapshot_id=%s order by code""", (str(s['id']),))
    cells = {r['code']: dict(r) for r in cur.fetchall()}

    diffs = []
    for code in sorted(set(cells) | set(agg)):
        cell = cells.get(code) or {}
        cx = cell.get('x')
        if cx is not None and int(cx) != agg.get(code, 0):
            diffs.append('%s(agg=%d,cell=%d)' % (code, agg.get(code, 0), int(cx)))
    v_ok = (agg_v == int(s['v']))
    x_sum = sum(agg.values())
    verdict = 'OK' if (not diffs and v_ok) else 'DIFF'
    if verdict == 'OK':
        ok += 1
    else:
        bad += 1
        if len(detail) < 6:
            detail.append((str(s['id'])[:8], s['slot_id'], diffs,
                           'aggV=%d vs v=%d' % (agg_v, int(s['v']))))
    print('%-9s %-4s %4s %4s %4s %4s %6d %6d %s'
          % (str(s['id'])[:8], s['slot_id'], s['q'], s['s'], s['a'], s['v'],
             agg_v, x_sum, verdict))

print('\nreconciled OK: %d | DIFF: %d' % (ok, bad))
for d in detail:
    print('  DIFF', d)

# The multi-select case, spelled out.
cur.execute("""
  select id, slot_id, v, q from public.ee01_measurement_snapshots
   where slot_id='Q05' and v>0 order by created_at desc limit 1""")
q5 = cur.fetchone()
key = (q5['slot_id'], str(q5['campaign_id']) if 'campaign_id' in q5 else None, None)
cur.execute("""select campaign_id, release_id, id, v from public.ee01_measurement_snapshots
                where id=%s""", (str(q5['id']),))
row = cur.fetchone()
cur.execute(AGG, (row['slot_id'] if 'slot_id' in row else 'Q05',
                  str(row['campaign_id']), str(row['release_id'])))
print('\nQ05 (multi-select) snapshot', str(row['id'])[:8], 'V =', row['v'])
tot = 0
for r in cur.fetchall():
    print('   %-28s %d' % (r['code'], r['n']))
    tot += r['n']
print('   selections total = %d (> V=%d is expected for multi-select; respondents not double-counted)'
      % (tot, row['v']))

c.rollback()
c.close()
