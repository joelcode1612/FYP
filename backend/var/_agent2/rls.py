import sys
from pathlib import Path
sys.path.insert(0, 'src')
env = {}
for line in Path('var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k, v = line.split('=', 1); env[k.strip()] = v.strip()
from sqlalchemy import create_engine, text
engine = create_engine(env['DATABASE_URL'])
with engine.connect() as conn:
    print('TABLE OWNER', conn.execute(text("SELECT tableowner FROM pg_tables WHERE tablename='m2_measurement_specs'")).scalar())
    for r in conn.execute(text("""SELECT polname, polroles::regrole[], pg_get_expr(polqual, polrelid) AS qual
        FROM pg_policy WHERE polrelid='public.m2_measurement_specs'::regclass""")).mappings():
        print('POLICY', dict(r))
    conn.rollback()
