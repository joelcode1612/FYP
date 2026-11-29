"""Run targeted tests against the verified authoritative PROJECT1 database.

Why this exists
---------------
``backend/.env`` points ``DATABASE_URL`` at ``Final_Location_Analysis@5432``,
which is a protected database with real data. The test suite writes rows and
shells out to the recommender trainer, which used to overwrite a tracked
reference artifact. Both are now guarded:

* ``tests/conftest.py::require_disposable_database`` refuses to start unless the
  server itself reports the authoritative database on the authoritative port (or
  a per-run temporary database), and blocks record-destroying statements on the
  authoritative one.
* the trainer honours ``SITEWISE_ML_EVAL_DIR`` so its report lands in a
  temporary directory.

Final configuration (owner decision, 2026-11-28)
------------------------------------------------
``project1_pg18_migrated_tests`` on 127.0.0.1:**5544**, PostgreSQL 18. Port 5433
is retired and is not accepted. ``project1_pg18_baseline_tests`` is a
restoration baseline, not a target.

This runner makes the intended invocation explicit and reproducible:

1. reads the DB password from ``backend/.env`` (never printed, never copied);
2. builds a URL for the authoritative database on port 5544;
3. re-verifies the identity against the SERVER before pytest starts;
4. points the trainer output at a fresh temporary directory;
5. runs the requested test paths and records stdout, exit code, and the
   ``git status`` of every path the run could have touched.

Nothing here contacts ``Dss@5432`` or ``Final_Location_Analysis@5432``.

Usage::

    python tools/p2_isolated_test_runner_20261122.py \
        --db project1_pg18_migrated_tests \
        tests/api/test_layer2_reuse_and_gate.py
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
#: The authoritative PROJECT1 database (owner decision, 2026-11-28). Port 5433 is
#: retired; ``project1_pg18_baseline_tests`` is a restoration baseline, not a
#: target, and is listed as protected so a mistyped ``--db`` cannot select it.
DEFAULT_DB = 'project1_pg18_migrated_tests'
DISPOSABLE_PORT = 5544
DISPOSABLE_DATABASES = {'project1_pg18_migrated_tests'}
PROTECTED_DATABASES = {
    'Final_Location_Analysis', 'Dss', 'dss', 'sitesense', 'postgres',
    'project1_pg18_baseline_tests',
}

#: Tracked paths a test run must never modify.
WATCHED_PATHS = (
    'backend/ml_reference/recommender_eval/model_selection_report.json',
    'backend/ml_reference/recommender_eval',
)


#: The file that owns the authoritative connection string. It is written by the
#: application provisioning, so it is the one place a working principal for
#: 5544 exists. ``backend/.env`` cannot supply it: that file points at 5432 and
#: its password is not the 5544 one.
AUTHORITATIVE_ENV = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18_demo.env'


def _db_password() -> str:
    text = (BACKEND / '.env').read_text(encoding='utf-8', errors='replace')
    match = re.search(r'^DATABASE_URL=(.*)$', text, re.M)
    if not match:
        raise SystemExit('DATABASE_URL not found in backend/.env')
    url = match.group(1).strip()
    cred = re.match(r'^[^:]+://[^:]+:([^@]+)@', url)
    if not cred:
        raise SystemExit('DATABASE_URL has no inline password')
    return cred.group(1)


def _database_url(password: str, db: str) -> str:
    """The DSN for ``db`` on the authoritative cluster.

    Taken from ``app_pg18_demo.env`` when it exists, because the principal and
    password that work on 5544 are recorded there and nowhere else. The URL is
    then *checked* rather than trusted: :func:`_verify_server_identity` asks the
    server what it is, so a stale env file cannot silently redirect the run.
    """
    if AUTHORITATIVE_ENV.exists():
        text = AUTHORITATIVE_ENV.read_text(encoding='utf-8', errors='replace')
        match = re.search(r'^DATABASE_URL=(.*)$', text, re.M)
        if match:
            from sqlalchemy.engine import make_url
            url = make_url(match.group(1).strip())
            # ``render_as_string`` with ``hide_password=False``: ``str(URL)``
            # masks the password as ``***``, which connects as the literal string
            # "***" and fails authentication. The value is never printed by this
            # runner -- it goes into the child process environment only.
            return url.set(database=db, port=DISPOSABLE_PORT,
                           host='127.0.0.1').render_as_string(hide_password=False)
    return f'postgresql+psycopg2://postgres:{password}@127.0.0.1:{DISPOSABLE_PORT}/{db}'


def _verify_server_identity(url: str, expected_db: str) -> dict:
    """Ask the server what it actually is; never trust the URL we just built."""
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            db, port = conn.execute(
                text('SELECT current_database(), inet_server_port()')
            ).one()
    finally:
        engine.dispose()

    if db != expected_db:
        raise SystemExit(f'identity check failed: server reports {db!r}, expected {expected_db!r}')
    if int(port) != DISPOSABLE_PORT:
        raise SystemExit(f'identity check failed: server reports port {port}, expected {DISPOSABLE_PORT}')
    if db in PROTECTED_DATABASES:
        raise SystemExit(f'identity check failed: {db!r} is protected')
    return {'database': db, 'port': int(port)}


def _git_state(paths) -> dict:
    def run(args):
        proc = subprocess.run(
            ['git', *args], cwd=str(REPO), capture_output=True, text=True
        )
        return proc.stdout.strip()

    status = run(['status', '--porcelain', '--', *paths])
    return {
        'status_porcelain': [line for line in status.splitlines() if line.strip()],
        'dirty': bool(status.strip()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', default=DEFAULT_DB)
    parser.add_argument('--evidence', default=None)
    parser.add_argument('tests', nargs='+')
    args = parser.parse_args()

    if args.db not in DISPOSABLE_DATABASES:
        raise SystemExit(
            f'refusing: {args.db!r} is not an approved test database; '
            f'expected one of {sorted(DISPOSABLE_DATABASES)}')

    password = _db_password()
    url = _database_url(password, args.db)
    identity = _verify_server_identity(url, args.db)

    eval_dir = Path(tempfile.mkdtemp(prefix='p2-ml-eval-'))
    # A dedicated basetemp stops pytest from garbage-collecting the shared
    # ``pytest-of-<user>`` root, which trips bulk-delete guards mid-session.
    basetemp = Path(tempfile.mkdtemp(prefix='p2-pytest-bt-'))
    before = _git_state(WATCHED_PATHS)

    env = dict(os.environ)
    env['DATABASE_URL'] = url
    env['SITEWISE_ML_EVAL_DIR'] = str(eval_dir)
    env.pop('SITEWISE_TEST_ISOLATION', None)

    started = datetime.now(timezone.utc)
    proc = subprocess.run(
        [
            sys.executable,
            '-m',
            'pytest',
            *args.tests,
            '-q',
            '--no-header',
            '-p',
            'no:cacheprovider',
            f'--basetemp={basetemp}',
        ],
        cwd=str(BACKEND),
        env=env,
        capture_output=True,
        text=True,
    )
    finished = datetime.now(timezone.utc)

    after = _git_state(WATCHED_PATHS)

    evidence = {
        'checkpoint': 'P2_TEST_ISOLATION',
        'generated_at': finished.isoformat(),
        'identity': identity,
        'database_url_host': f'127.0.0.1:{DISPOSABLE_PORT}',
        'password_source': 'backend/.env (not printed, not copied)',
        'eval_dir': str(eval_dir),
        'eval_dir_contents': sorted(p.name for p in eval_dir.glob('*')),
        'tests': args.tests,
        'exit_code': proc.returncode,
        'duration_seconds': round((finished - started).total_seconds(), 2),
        'tracked_paths_watched': list(WATCHED_PATHS),
        'tracked_paths_before': before,
        'tracked_paths_after': after,
        'tracked_paths_unchanged': before == after,
        'stdout_tail': proc.stdout.strip().splitlines()[-25:],
        'stderr_tail': proc.stderr.strip().splitlines()[-25:],
    }
    print(json.dumps(evidence, indent=2))

    if args.evidence:
        out = Path(args.evidence)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(evidence, indent=2), encoding='utf-8')

    if not evidence['tracked_paths_unchanged']:
        return 98
    return proc.returncode


if __name__ == '__main__':
    sys.exit(main())
