import psycopg2, psycopg2.extras
env = {}
for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    env[k.strip()] = v.strip()

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
dsn = env['EE01_DATABASE_URL'].replace('postgresql+psycopg2://', 'postgresql://')
c = psycopg2.connect(dsn)
cur = c.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("select set_config('project1.actor_id', %s, true)", (ACTOR,))
cur.execute("select current_user")
print('principal:', cur.fetchone()['current_user'])

cur.execute("""select assessment_id, count(*) n from public.cq_campaigns
               group by assessment_id having count(*)>1""")
print('\nassessments with >1 campaign:', [dict(r) for r in cur.fetchall()])

cur.execute("""select campaign_id, count(*) n from public.ee01_measurement_snapshots
               group by campaign_id order by n desc""")
print('\nsnapshots per campaign:')
for r in cur.fetchall():
    print('  ', dict(r))

cur.execute("""select c.id, c.assessment_id, c.release_id, c.created_at,
                      (select count(*) from public.ee01_measurement_snapshots s where s.campaign_id=c.id) n
               from public.cq_campaigns c order by c.assessment_id, c.created_at""")
print('\nall campaigns:')
for r in cur.fetchall():
    print('  ', r['id'], 'asm', r['assessment_id'], 'rel', r['release_id'], r['created_at'], 'snapshots=', r['n'])
c.rollback(); c.close()
