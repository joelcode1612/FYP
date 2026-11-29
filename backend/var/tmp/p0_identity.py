"""P0: authorized query context for each runtime role the app uses."""
import psycopg2

env = {}
for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    env[k.strip()] = v.strip()

for label, key in [('app    DATABASE_URL', 'DATABASE_URL'),
                   ('ee01   EE01_DATABASE_URL', 'EE01_DATABASE_URL'),
                   ('m2     M2_DATABASE_URL', 'M2_DATABASE_URL'),
                   ('p1ai   PROJECT1_RUNTIME_DATABASE_URL', 'PROJECT1_RUNTIME_DATABASE_URL'),
                   ('audit  PROJECT1_AUDIT_DATABASE_URL', 'PROJECT1_AUDIT_DATABASE_URL'),
                   ('cqpub  CQ_PUBLICATION_DATABASE_URL', 'CQ_PUBLICATION_DATABASE_URL')]:
    try:
        dsn = env[key].replace('postgresql+psycopg2://', 'postgresql://')
        c = psycopg2.connect(dsn); cur = c.cursor()
        cur.execute("""select current_user, current_database(), inet_server_addr()::text,
                              inet_server_port(), current_setting('search_path'),
                              current_setting('server_version')""")
        u, d, h, p, sp, ver = cur.fetchone()
        cur.execute("select rolsuper, rolbypassrls from pg_roles where rolname=current_user")
        sr, br = cur.fetchone()
        print(f'{label}: user={u} db={d} host={h} port={p} pg={ver}')
        print(f'    search_path={sp}  super={sr} bypassrls={br}')
        c.rollback(); c.close()
    except Exception as e:
        print(f'{label}: FAILED {type(e).__name__}: {str(e)[:140]}')
