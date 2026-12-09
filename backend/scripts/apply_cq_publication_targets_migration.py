"""Apply 20261209_01 (pre-publication respondent target) and prove it took effect.

Why a script rather than a psql redirect
---------------------------------------
A DDL statement that ran is not a control that holds. Every check below either
reads a catalogue (is this object really here, with this privilege set?) or tries
to break a rule and records whether the database stopped it. The one that matters
most is the negative one: ``p1_cq_publisher`` must be unable to write the target,
because publishing reports a configuration and must never choose one.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/apply_cq_publication_targets_migration.py
"""
from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import psycopg2  # noqa: E402
from psycopg2 import errors  # noqa: E402

from sitewise.core.config import settings  # noqa: E402

MIGRATION = BACKEND / 'migrations' / 'cq' / '20261209_01_cq_publication_targets.sql'
DATABASE = settings.m2_expected_database or 'Final_Location_Analysis'

RECEIPT = (
    'Owner authorised 2026-12-09 (Stage 5 PUB-V2 integration, CP-PUB02/CP-PUB03) '
    f'applying 20261209_01 to {DATABASE}. Additive only: one new table for the '
    'respondent target configured before a campaign exists, its RLS policies and '
    'grants. No existing object is altered, no row is deleted, no release is '
    'touched. This receipt authorises a schema; it does not publish any '
    'questionnaire, does not authorise fielding, and does not set any target.'
)

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _connect():
    dsn = settings.database_url.replace('postgresql+psycopg2://', 'postgresql://', 1)
    connection = psycopg2.connect(dsn)
    connection.autocommit = False
    return connection


def _apply(connection, sha: str) -> None:
    sql = MIGRATION.read_text(encoding='utf-8')
    with connection.cursor() as cur:
        cur.execute("SELECT set_config('project1.cq_migration_target', %s, true)",
                    (DATABASE,))
        cur.execute("SELECT set_config('project1.cq_migration_receipt', %s, true)",
                    (RECEIPT,))
        cur.execute("SELECT set_config('project1.cq_migration_sha256', %s, true)",
                    (sha,))
        cur.execute(sql)
    connection.commit()


def _verify(connection) -> None:
    with connection.cursor() as cur:
        cur.execute("SELECT to_regclass('public.cq_publication_targets')")
        record('table exists', cur.fetchone()[0] is not None)

        cur.execute("""
            SELECT attname, format_type(atttypid, atttypmod)
              FROM pg_attribute
             WHERE attrelid = 'public.cq_publication_targets'::regclass
               AND attnum > 0 AND NOT attisdropped
             ORDER BY attnum""")
        columns = dict(cur.fetchall())
        record('columns are exactly the contract',
               list(columns) == ['assessment_id', 'owner_user_id',
                                 'respondent_target', 'last_request_id',
                                 'created_at', 'updated_at'],
               ','.join(columns))

        cur.execute("""
            SELECT relrowsecurity FROM pg_class
             WHERE oid = 'public.cq_publication_targets'::regclass""")
        record('RLS enabled', cur.fetchone()[0] is True)

        cur.execute("""
            SELECT count(*) FROM pg_policies
             WHERE schemaname='public' AND tablename='cq_publication_targets'""")
        record('four policies', cur.fetchone()[0] == 4)

        cur.execute("""
            SELECT has_table_privilege('p1_ee01_runtime',
                       'public.cq_publication_targets','SELECT,INSERT,UPDATE')""")
        record('ee01 runtime may read and configure', cur.fetchone()[0] is True)

        cur.execute("""
            SELECT has_table_privilege('p1_ee01_runtime',
                       'public.cq_publication_targets','DELETE')""")
        record('ee01 runtime may not delete', cur.fetchone()[0] is False)

        cur.execute("""
            SELECT has_table_privilege('p1_cq_publisher',
                       'public.cq_publication_targets','SELECT')""")
        record('publisher may read', cur.fetchone()[0] is True)

        cur.execute("""
            SELECT has_table_privilege('p1_cq_publisher',
                       'public.cq_publication_targets','INSERT,UPDATE,DELETE')""")
        record('publisher may not write', cur.fetchone()[0] is False)

        cur.execute("""
            SELECT count(*) FROM cq_schema_migrations WHERE version='20261209_01'""")
        record('migration recorded', cur.fetchone()[0] == 1)

        # -- the control must actually stop something -----------------------
        cur.execute('SAVEPOINT bounds')
        try:
            cur.execute("""
                INSERT INTO public.cq_publication_targets
                       (assessment_id, owner_user_id, respondent_target)
                VALUES (%s, %s, 0)""",
                (str(uuid.uuid4()), str(uuid.uuid4())))
            record('zero target is refused', False, 'insert succeeded')
        except errors.CheckViolation:
            record('zero target is refused', True, 'CHECK constraint')
            cur.execute('ROLLBACK TO SAVEPOINT bounds')

        cur.execute('SAVEPOINT bounds2')
        try:
            cur.execute("""
                INSERT INTO public.cq_publication_targets
                       (assessment_id, owner_user_id, respondent_target)
                VALUES (%s, %s, 10000)""",
                (str(uuid.uuid4()), str(uuid.uuid4())))
            record('target above 9999 is refused', False, 'insert succeeded')
        except errors.CheckViolation:
            record('target above 9999 is refused', True, 'CHECK constraint')
            cur.execute('ROLLBACK TO SAVEPOINT bounds2')

        cur.execute('SAVEPOINT bounds3')
        try:
            cur.execute("""
                INSERT INTO public.cq_publication_targets
                       (assessment_id, owner_user_id, respondent_target)
                VALUES (%s, %s, 30)""",
                (str(uuid.uuid4()), str(uuid.uuid4())))
            record('unknown assessment is refused', False, 'insert succeeded')
        except errors.ForeignKeyViolation:
            record('unknown assessment is refused', True, 'foreign key')
            cur.execute('ROLLBACK TO SAVEPOINT bounds3')

        # -- the publisher principal must be refused a write ---------------
        cur.execute('SAVEPOINT pub')
        try:
            cur.execute('SET LOCAL ROLE p1_cq_publisher')
            cur.execute("""
                INSERT INTO public.cq_publication_targets
                       (assessment_id, owner_user_id, respondent_target)
                SELECT id, owner_user_id, 25 FROM public.m2_assessments LIMIT 1""")
            record('publisher cannot write the target', False, 'insert succeeded')
        except errors.InsufficientPrivilege:
            record('publisher cannot write the target', True, 'permission denied')
            cur.execute('ROLLBACK TO SAVEPOINT pub')
        finally:
            cur.execute('RESET ROLE')
            cur.execute('ROLLBACK TO SAVEPOINT pub')


def main() -> int:
    sha = hashlib.sha256(MIGRATION.read_bytes()).hexdigest()
    connection = _connect()
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT to_regclass('public.cq_publication_targets')")
            if cur.fetchone()[0] is None:
                _apply(connection, sha)
                record('migration applied', True, sha[:12])
            else:
                record('migration already applied', True, 'skipped')
        _verify(connection)
        connection.rollback()
    finally:
        connection.close()

    width = max(len(name) for name, _, _ in results)
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name.ljust(width)}  {detail}")
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    if failed:
        print('FAILED: ' + ', '.join(failed))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
