"""Read-only: find the statement that aborts Stage 3's transaction.

Stage 3 reads complete on a clean autocommit connection but incomplete inside the
application's transaction, which means a query inside ``collect`` fails and is
swallowed, aborting the transaction so every later read dies. This patches
``_rows`` to report the first real error and the SQL that caused it.
"""
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

import psycopg2
import psycopg2.extras

from sitewise.core.config import settings
from sitewise.services import stage3_completion as s3

psycopg2.extras.register_uuid()

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
MP = 'ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137'
M2 = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'

_original_rows = s3._rows
failures = []


def traced_rows(cur, sql, params=()):
    try:
        return _original_rows(cur, sql, params)
    except Exception as exc:  # noqa: BLE001 - report, then re-raise as before
        failures.append((type(exc).__name__, str(exc).splitlines()[0][:200],
                         ' '.join(str(sql).split())[:150]))
        raise


s3._rows = traced_rows

dsn = settings.database_url.replace('postgresql+psycopg2://', 'postgresql://')

for autocommit in (True, False):
    failures.clear()
    conn = psycopg2.connect(dsn)
    conn.autocommit = autocommit
    cur = conn.cursor()
    cur.execute('SET project1.actor_id = %s', (str(ACTOR),))
    label = 'autocommit' if autocommit else 'transaction (production shape)'
    try:
        verdict = s3.evaluate(
            cur,
            marketplace_assessment_id=MP,
            m2_assessment_id=M2,
            actor_id=ACTOR,
            assessment={'assessment_id': MP, 'user_id': ACTOR},
            link=None,
            ledger_cur=None,
            expected={},
        )
        print(f'\n[{label}] complete={verdict.get("complete")} reason={verdict.get("reason")}')
    except Exception as exc:  # noqa: BLE001
        print(f'\n[{label}] raised: {type(exc).__name__}: {str(exc).splitlines()[0][:160]}')
    print(f'  swallowed failures: {len(failures)}')
    for kind, message, sql in failures[:6]:
        print(f'    - {kind}: {message}')
        print(f'      sql: {sql}')
    cur.close()
    conn.close()
