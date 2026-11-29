"""Read-only readiness probe for the isolated PostgreSQL 18 instance.

Writes each line to disk as soon as it is known, because on this machine a
single catalogue query can take ~20 s and the shell may be killed before the
script finishes. A partial file is still evidence; a lost buffer is not.

Read-only throughout: the session is opened read-only and every statement is a
SELECT against the catalogue.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'var/bdj_a/probe_db.out'
OUT.write_text('', encoding='utf-8')


def say(line: str) -> None:
    with OUT.open('a', encoding='utf-8') as fh:
        fh.write(line + '\n')
        fh.flush()
        os.fsync(fh.fileno())


env_path = ROOT / 'var/e2e/pg18/app_pg18.env'
for raw in env_path.read_text(encoding='utf-8').splitlines():
    line = raw.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    key, _, value = line.partition('=')
    os.environ.setdefault(key.strip(), value.strip())

try:
    import psycopg2
    url = os.environ['DATABASE_URL'].replace('postgresql+psycopg2://', 'postgresql://')
    conn = psycopg2.connect(url, connect_timeout=90)
    conn.set_session(readonly=True, autocommit=True)
    say('CONNECTED')
    cur = conn.cursor()
    cur.execute('show server_version')
    say(f'server_version={cur.fetchone()[0]}')
    cur.execute('select current_database(), current_user')
    db, usr = cur.fetchone()
    say(f'database={db} user={usr}')
    # One catalogue query for everything the deterministic path needs, so the
    # probe costs one round trip rather than one per table.
    cur.execute("""
        select n.nspname || '.' || c.relname
        from pg_class c join pg_namespace n on n.oid = c.relnamespace
        where c.relkind = 'r'
          and (c.relname like 'm2%' or c.relname like 'bdj%')
          and n.nspname not in ('pg_catalog', 'information_schema')
        order by 1
    """)
    names = [r[0] for r in cur.fetchall()]
    say(f'm2_and_bdj_relations={len(names)}')
    for name in names:
        say(f'  {name}')
    conn.close()
    say('STATUS=READY')
except Exception as exc:                                   # noqa: BLE001
    say(f'STATUS=NOT_READY {type(exc).__name__}: {exc}')

sys.exit(0)
