"""Smoke-test the E2E stack: database, API routing, SPA, and the publication route.

Run through `e2e_stack.py run --probe tools/e2e_smoke.py` so that the stack is
brought up and torn down around it. Running it standalone only works if the
services happen to be up already, which is exactly the assumption this harness
cannot guarantee.

Exit code is the number of failed checks, so a harness can gate on it.
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ENV_FILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
API = 'http://127.0.0.1:8093'
FAILED: list[str] = []


def check(label: str, ok: bool, detail: str = '') -> None:
    print(f'  [{"PASS" if ok else "FAIL"}] {label}{("  " + detail) if detail else ""}', flush=True)
    if not ok:
        FAILED.append(label)


def http(path: str) -> tuple[int, int, str]:
    """(status, bytes, content-type). A 401/403 is a *routing* success."""
    request = urllib.request.Request(API + path, method='GET')
    try:
        with urllib.request.urlopen(request, timeout=8) as response:  # noqa: S310
            body = response.read()
            return response.status, len(body), response.headers.get('content-type', '')
    except urllib.error.HTTPError as exc:
        body = exc.read()
        return exc.code, len(body), exc.headers.get('content-type', '') if exc.headers else ''
    except Exception as exc:  # noqa: BLE001
        return 0, 0, str(exc)[:120]


def main() -> int:
    print('database', flush=True)
    from dotenv import dotenv_values
    import psycopg2

    values = dotenv_values(ENV_FILE)
    dsn = str(values['DATABASE_URL']).replace('+psycopg2', '')
    conn = psycopg2.connect(dsn, connect_timeout=5)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute('select current_database(), inet_server_port(), pg_is_in_recovery()')
        name, port, recovery = cur.fetchone()
        check('connected to the migrated test database', name == 'project1_pg18_migrated_tests', name)
        check('listening on 5544', port == 5544, str(port))
        check('not in recovery', recovery is False, str(recovery))

        cur.execute(
            "select count(*) from information_schema.tables where table_schema = 'public'"
        )
        tables = cur.fetchone()[0]
        check('public schema populated', tables >= 80, f'{tables} tables')

        # The three tables the questionnaire workflow writes to. Their *existence*
        # is what this checks; row counts are RLS-filtered for these principals
        # and would read 0 whether or not the tables hold data.
        for table in (
            'm2_qg_candidates',
            'm2_qg_candidate_reviews',
            'cq_manifest_releases',
            'cq_question_assignments',
            'cq_campaigns',
        ):
            cur.execute(
                'select count(*) from information_schema.columns '
                'where table_schema = %s and table_name = %s',
                ('public', table),
            )
            cols = cur.fetchone()[0]
            check(f'{table} present', cols > 0, f'{cols} columns')

        cur.execute(
            "select column_name from information_schema.columns "
            "where table_schema='public' and table_name='m2_qg_candidate_reviews' "
            "and column_name='expected_option_codes'"
        )
        check('owner-intention column exists', cur.fetchone() is not None)
    conn.close()

    print('api', flush=True)
    status, size, _ = http('/api/v1/auth/me')
    check('auth route routed and guarded', status == 401, f'HTTP {status}')

    status, size, _ = http('/api/v1/cq/publication/00000000-0000-0000-0000-000000000000')
    check('publication route routed and guarded', status in (401, 403, 404), f'HTTP {status}')

    print('spa', flush=True)
    status, size, ctype = http('/')
    check('index served', status == 200 and size > 2000, f'HTTP {status}, {size}b')
    status, size, _ = http('/main.client.dart.js')
    check('client bundle served', status == 200 and size > 500_000, f'HTTP {status}, {size}b')

    served = BACKEND / 'var' / 'e2e' / 'frontend' / 'main.client.dart.js'
    built = BACKEND.parent / 'fyp_jaspr_web' / 'build' / 'jaspr' / 'main.client.dart.js'
    if served.exists() and built.exists():
        import hashlib

        def digest(path: Path) -> str:
            return hashlib.sha256(path.read_bytes()).hexdigest()

        check('served bundle is the current build', digest(served) == digest(built), digest(served)[:16])

    print(f'\n{len(FAILED)} failed', flush=True)
    return len(FAILED)


if __name__ == '__main__':
    sys.exit(main())
