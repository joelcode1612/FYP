"""Count rows as a named principal, and say what the count actually means.

Why this module exists
----------------------
At CP-ARD-40 I reported that every question, review, release and campaign table
in `project1_pg18_migrated_tests` held 0 rows. That was wrong. The counts had
been taken as `sitewise_e2e`, which is subject to row-level security on every
`public.*` M2/QG/release table (the policy is `owner_user_id = project1_actor()`,
and no actor was bound), so each `SELECT count(*)` returned 0. I read a
permission result as an absence of data and wrote it into a report.

The mistake is not the query. It is that a count was treated as a fact about the
world when it was only a fact about the connection. This module makes the
principal part of the measurement, so the same mistake has to be made on
purpose.

What a count can mean
---------------------
For each table and principal this module distinguishes four outcomes, and only
one of them is "there is no data":

``ABSENT``
    The table does not exist for this principal — a schema difference or the
    wrong database. Not an absence of rows.
``TRULY_EMPTY``
    The table exists and a principal that *can* see every row counts zero.
``PRESENT_BUT_HIDDEN``
    Rows exist, this principal cannot see them. A visibility result.
``PRESENT_AND_VISIBLE``
    Rows exist and this principal can see all of them.

The superuser connection is the only one that can establish ``TRULY_EMPTY``,
because it holds `rolsuper` and `rolbypassrls`. Any other principal's zero means
"hidden or empty, and I cannot tell which" — which is why
`assert_sees_everything()` exists and why the census refuses to report
``TRULY_EMPTY`` for a principal without bypass.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/principal_counts.py
    backend/.venv/Scripts/python.exe backend/scripts/principal_counts.py m2_qg_candidates cq_campaigns

    from principal_counts import census, assert_sees_everything
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping
from urllib.parse import unquote, urlparse

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

PROFILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'

ABSENT = 'ABSENT'
TRULY_EMPTY = 'TRULY_EMPTY'
PRESENT_BUT_HIDDEN = 'PRESENT_BUT_HIDDEN'
PRESENT_AND_VISIBLE = 'PRESENT_AND_VISIBLE'

#: Every table this project has ever drawn a conclusion from. Kept here rather
#: than in each script so a new table is added once and every census sees it.
CENSUS_TABLES: tuple[str, ...] = (
    'public.m2_assessments',
    'public.m2_qg_candidates',
    'public.m2_qg_candidate_reviews',
    'public.m2_candidate_owner_reviews',
    'public.m2_qg_active_question',
    'public.m2_review_question_versions',
    'public.m2_item_versions',
    'public.m2_bdj_objective_admissions',
    'public.m2_qg_authorizations',
    'public.cq_manifest_releases',
    'public.cq_campaigns',
    'public.cq_question_assignments',
    'public.cq_bank_versions',
    'public.cq_sessions',
    'public.cq_presentations',
    'public.cq_render_events',
    'public.cq_effective_answers',
    'public.cq_routing_decisions',
    'public.ee01_measurement_snapshots',
    'public.assessment_workflow_projection',
    'public.m2_review_events',
    'public.assessment',
    'project1.routing_design_candidates',
    'project1.routing_design_rules',
    'project1.routing_design_events',
)


def _profile_env() -> dict[str, str]:
    values: dict[str, str] = {}
    if not PROFILE.exists():
        return values
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        values[key.strip()] = value.strip()
    return values


def _parse_dsn(url: str) -> dict[str, object]:
    """Turn `postgresql+psycopg2://user:pw@host:port/db` into connect kwargs."""
    parsed = urlparse(url.replace('postgresql+psycopg2://', 'postgresql://', 1))
    return {
        'host': parsed.hostname or '127.0.0.1',
        'port': parsed.port or 5432,
        'dbname': (parsed.path or '/').lstrip('/'),
        'user': unquote(parsed.username or ''),
        'password': unquote(parsed.password or ''),
    }


def connect(principal: str):
    """Open a read-only-minded connection as the named principal.

    Recognised principals: ``superuser``, ``app``, ``m2_runtime``, or any
    ``KEY`` whose value in the profile is a DSN (``DATABASE_URL``,
    ``M2_DATABASE_URL``).
    """
    import psycopg2

    env = _profile_env()
    if principal == 'superuser':
        from tests.project1 import _authoritative_db as auth
        kwargs = {
            'host': auth.HOST,
            'port': auth.PORT,
            'dbname': os.environ.get('M2_EXPECTED_DATABASE')
            or env.get('M2_EXPECTED_DATABASE')
            or 'project1_pg18_migrated_tests',
            'user': auth.LOGIN,
            'password': auth.password(),
        }
    elif principal in ('app', 'm2_runtime'):
        key = 'DATABASE_URL' if principal == 'app' else 'M2_DATABASE_URL'
        if key not in env:
            raise RuntimeError(f'{key} is not set in {PROFILE.name}')
        kwargs = _parse_dsn(env[key])
    elif principal in env and '://' in env[principal]:
        kwargs = _parse_dsn(env[principal])
    else:
        raise RuntimeError(f'unknown principal {principal!r}')

    conn = psycopg2.connect(**kwargs)
    conn.autocommit = True
    return conn


@dataclass(frozen=True)
class PrincipalPrivilege:
    name: str
    role: str
    is_super: bool
    bypass_rls: bool
    database: str
    server_version: str

    @property
    def sees_every_row(self) -> bool:
        return self.is_super or self.bypass_rls

    def describe(self) -> str:
        return (f'{self.name}: role={self.role} super={self.is_super} '
                f'bypassrls={self.bypass_rls} db={self.database} '
                f'pg={self.server_version}')


def privilege(conn, name: str) -> PrincipalPrivilege:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT current_user, current_database(), current_setting('server_version'),
                   r.rolsuper, r.rolbypassrls
            FROM pg_roles r WHERE r.rolname = current_user
        """)
        role, database, version, is_super, bypass = cur.fetchone()
    return PrincipalPrivilege(name=name, role=role, is_super=bool(is_super),
                              bypass_rls=bool(bypass), database=database,
                              server_version=version)


def assert_sees_everything(conn, name: str) -> PrincipalPrivilege:
    """Refuse to let a visibility-limited principal certify an absence."""
    info = privilege(conn, name)
    if not info.sees_every_row:
        raise AssertionError(
            f'{name} ({info.role}) has neither rolsuper nor rolbypassrls: a count '
            'of 0 from this connection means hidden-or-empty, not empty. Use the '
            'superuser principal to establish an absence.')
    return info


def _table_meta(conn, table: str) -> dict[str, object] | None:
    schema, _, name = table.partition('.')
    with conn.cursor() as cur:
        cur.execute("""
            SELECT c.relrowsecurity, c.relforcerowsecurity
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = %s AND c.relname = %s AND c.relkind IN ('r','p')
        """, (schema or 'public', name))
        row = cur.fetchone()
        if row is None:
            return None
        rls, force = row
        cur.execute("""
            SELECT count(*) FROM pg_policies
            WHERE schemaname = %s AND tablename = %s
        """, (schema or 'public', name))
        policies = cur.fetchone()[0]
    return {'relrowsecurity': bool(rls), 'relforcerowsecurity': bool(force),
            'policies': policies}


def count(conn, table: str) -> int | None:
    """Row count, or None if the table is not visible to this principal at all."""
    try:
        with conn.cursor() as cur:
            cur.execute(f'SELECT count(*) FROM {table}')  # noqa: S608 - fixed names
            return int(cur.fetchone()[0])
    except Exception:  # noqa: BLE001 - absent table or no privilege
        conn.rollback()
        return None


@dataclass(frozen=True)
class TableReading:
    table: str
    exists: bool
    relrowsecurity: bool
    policies: int
    total: int | None          # as the reference principal
    visible: int | None        # as the principal under test
    verdict: str

    def line(self) -> str:
        if self.table.startswith('# '):
            return self.table[2:]
        total = '-' if self.total is None else str(self.total)
        visible = '-' if self.visible is None else str(self.visible)
        flag = '' if self.verdict == PRESENT_AND_VISIBLE else f'  <- {self.verdict}'
        return f'{self.table:44s} total={total:>6s} visible={visible:>6s}{flag}'


def classify(*, exists: bool, relrowsecurity: bool, total: int | None,
             visible: int | None, principal_sees_all: bool,
             reference_sees_all: bool = True) -> str:
    """Name what a count means, given who took it.

    `total` is always taken by the reference principal. If the reference can see
    every row then `total` is authoritative and a zero really is empty — the
    subject's visibility is then only interesting when `total` is non-zero.
    Only when the *reference itself* is RLS-limited does a zero become
    indeterminate.
    """
    if not exists or total is None:
        return ABSENT
    if total == 0:
        return TRULY_EMPTY if reference_sees_all else PRESENT_BUT_HIDDEN
    if principal_sees_all:
        return PRESENT_AND_VISIBLE if (visible or 0) >= total else PRESENT_BUT_HIDDEN
    if visible is None or visible < total:
        return PRESENT_BUT_HIDDEN
    return PRESENT_AND_VISIBLE


def census(tables: Iterable[str] = CENSUS_TABLES, *,
           subject: str = 'app',
           reference: str = 'superuser') -> list[TableReading]:
    """Count every table twice — once as a principal that sees all, once as `subject`.

    The reference principal establishes the truth; the subject principal shows
    what the application actually sees. A table whose two numbers differ is a
    visibility boundary, not a data gap, and is labelled as such.
    """
    ref_conn = connect(reference)
    sub_conn = connect(subject)
    try:
        ref_priv = assert_sees_everything(ref_conn, reference)
        sub_priv = privilege(sub_conn, subject)
        readings: list[TableReading] = []
        for table in tables:
            meta = _table_meta(ref_conn, table)
            if meta is None:
                readings.append(TableReading(table, False, False, 0, None, None, ABSENT))
                continue
            total = count(ref_conn, table)
            visible = count(sub_conn, table)
            verdict = classify(
                exists=True,
                relrowsecurity=bool(meta['relrowsecurity']),
                total=total,
                visible=visible,
                principal_sees_all=sub_priv.sees_every_row,
                reference_sees_all=ref_priv.sees_every_row,
            )
            readings.append(TableReading(table, True, bool(meta['relrowsecurity']),
                                         int(meta['policies']), total, visible, verdict))
        readings.append(TableReading(
            f'# {reference}: {ref_priv.describe()}', True, False, 0, None, None,
            PRESENT_AND_VISIBLE))
        readings.append(TableReading(
            f'# {subject}: {sub_priv.describe()}', True, False, 0, None, None,
            PRESENT_AND_VISIBLE))
        return readings
    finally:
        ref_conn.close()
        sub_conn.close()


def summarise(readings: Iterable[TableReading]) -> Mapping[str, int]:
    counts: dict[str, int] = {ABSENT: 0, TRULY_EMPTY: 0, PRESENT_BUT_HIDDEN: 0,
                              PRESENT_AND_VISIBLE: 0}
    for reading in readings:
        if reading.table.startswith('# '):
            continue
        counts[reading.verdict] = counts.get(reading.verdict, 0) + 1
    return counts


def _main(argv: list[str]) -> int:
    tables = tuple(argv) if argv else CENSUS_TABLES
    readings = census(tables)
    for reading in readings:
        print(reading.line())
    print()
    for verdict, number in summarise(readings).items():
        print(f'{verdict:22s} {number}')
    hidden = [r for r in readings if r.verdict == PRESENT_BUT_HIDDEN]
    if hidden:
        print()
        print(f'{len(hidden)} table(s) hold rows the subject principal cannot see. '
              'Any count from that principal would have read 0.')
    return 0


if __name__ == '__main__':
    raise SystemExit(_main(sys.argv[1:]))
