"""Build the authoritative database connection map for the explanation components.

Why this exists
---------------
Two checkpoints disagreed about how many rows the explanation tables hold. One
reported populated tables; a later one reported zero. Neither was wrong about
what it measured. They measured *different databases*, and nothing in either
report named which one.

An argument about a count is unresolvable until the connection is named. This
script names it: every DSN configured anywhere under ``var/e2e/pg18``, resolved
to server, port, database, role and schema, with the explanation-relevant table
counts read from each.

What it will not do
-------------------
* It never writes. Every statement is a ``SELECT``.
* It never copies rows between databases. Making two counts agree by moving data
  is the failure mode this script exists to diagnose, not to perform.
* It never prints a password. DSNs are rendered with the password masked, and the
  mask is applied before the string is built rather than by redacting afterwards.
* It does not retry with a guessed credential. A database that refuses the
  configured password is reported as unreachable, because an unreachable database
  and an empty one look identical if you only print a count.

Usage
-----
    python backend/scripts/explanation_db_identity_map.py \
        --out deliverables/qg_ee01_integration_20261129/db_connection_map.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV_DIR = ROOT / 'var' / 'e2e' / 'pg18'

#: Tables whose counts the two checkpoints disagreed about, plus the CQ session
#: tables that would hold a synthetic respondent cohort if one were persisted.
WATCHED = (
    ('project1_ai', 'explanation_results'),
    ('project1_ai', 'explanation_result_validations'),
    ('public', 'ee01_measurement_snapshots'),
    ('public', 'cq_sessions'),
    ('public', 'cq_submission_receipts'),
    ('project1_ai', 'attempts'),
)


#: The actor whose rows the map reports. Both explanation tables and the EE-01
#: snapshot table are RLS-scoped to ``project1.actor_id``, so a count taken
#: without binding this value measures the RLS policy, not the table. That
#: mistake is what produced the disagreement this script reconciles, so the
#: binding is now part of the instrument rather than the caller's responsibility.
DEFAULT_ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'


def _mask(dsn: str) -> str:
    """Render a DSN with the password replaced. Never returns the secret."""
    try:
        from sqlalchemy.engine.url import make_url

        url = make_url(dsn)
        if url.password:
            url = url.set(password='***')
        return url.render_as_string(hide_password=False)
    except Exception:  # noqa: BLE001 - an unparseable DSN is still reportable
        return '<unparseable dsn>'


def _collect_dsns() -> list[dict]:
    """Every distinct DSN in the e2e env directory, with the keys that named it."""
    from dotenv import dotenv_values

    seen: dict[str, set[str]] = defaultdict(set)
    files: dict[str, set[str]] = defaultdict(set)
    for path in sorted(ENV_DIR.glob('*.env')):
        for key, value in dotenv_values(path).items():
            if not isinstance(value, str):
                continue
            if not value.startswith(('postgresql+psycopg2://', 'postgresql://')):
                continue
            seen[value].add(key)
            files[value].add(path.name)
    return [{'dsn': dsn, 'keys': sorted(keys), 'files': sorted(files[dsn])}
            for dsn, keys in sorted(seen.items())]


def _probe(dsn: str, actor: str = DEFAULT_ACTOR) -> dict:
    """Connect, identify, and count. Every failure mode is reported, not raised.

    Counts are taken twice: once with ``project1.actor_id`` bound and once
    without. The pair is the finding. A table whose bound count is nonzero and
    whose unbound count is zero is not empty — it is RLS-scoped, and any report
    that quotes the unbound number alone is wrong by construction.
    """
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine.url import make_url

    url = make_url(dsn)
    result = {
        'server': url.host,
        'port': url.port,
        'database': url.database,
        'role': url.username,
        'reachable': False,
        'error': None,
        'schema': None,
        'search_path': None,
        'server_version': None,
        'counts': {},
        'counts_bound': {},
        'counts_unbound': {},
        'missing_tables': [],
        'denied_tables': [],
    }
    try:
        engine = create_engine(dsn, connect_args={'connect_timeout': 5})
        with engine.connect() as conn:
            conn.execute(text('select 1'))
            result['reachable'] = True
            result['server_version'] = conn.execute(
                text('show server_version')).scalar()
            result['search_path'] = conn.execute(
                text('show search_path')).scalar()
            result['current_database'] = conn.execute(
                text('select current_database()')).scalar()
            result['current_user'] = conn.execute(
                text('select current_user')).scalar()
            for schema, table in WATCHED:
                qualified = f'{schema}.{table}'
                try:
                    # ``to_regclass`` raises rather than returning NULL when the
                    # role lacks USAGE on the schema, so this must be inside the
                    # try. A role that cannot see the schema at all is a finding
                    # about the grant, not an absence of the table — conflating
                    # the two is how "0 rows" gets mistaken for "no data".
                    exists = conn.execute(text(
                        'select to_regclass(:q) is not null'), {'q': qualified}).scalar()
                except Exception as exc:  # noqa: BLE001
                    marker = f'NO SCHEMA ACCESS: {type(exc).__name__}'
                    result['counts_bound'][qualified] = marker
                    result['counts_unbound'][qualified] = marker
                    result['counts'][qualified] = marker
                    result['denied_tables'].append(qualified)
                    conn.rollback()
                    continue
                if not exists:
                    result['missing_tables'].append(qualified)
                    continue
                for bound, bucket in ((True, result['counts_bound']),
                                      (False, result['counts_unbound'])):
                    try:
                        conn.execute(text(
                            "select set_config('project1.actor_id', :a, false)"),
                            {'a': actor if bound else ''})
                        bucket[qualified] = conn.execute(
                            text(f'select count(*) from {qualified}')).scalar()
                    except Exception as exc:  # noqa: BLE001 - a denial is a finding
                        # A table that exists but refuses a count is the grant
                        # case. Reporting it as 0 would be the exact error this
                        # script exists to prevent, so the refusal is recorded.
                        bucket[qualified] = f'DENIED: {type(exc).__name__}'
                        result['denied_tables'].append(qualified)
                        conn.rollback()
            # The headline number: bound where the role may read, else unbound.
            for table in set(result['counts_bound']) | set(result['counts_unbound']):
                bound_value = result['counts_bound'].get(table)
                result['counts'][table] = bound_value
        engine.dispose()
    except Exception as exc:  # noqa: BLE001 - unreachable is a result, not a crash
        result['error'] = f'{type(exc).__name__}: {str(exc).splitlines()[0][:120]}'
    return result


def _rls_note(dsn: str) -> dict:
    """Whether RLS is on, and whether the connecting role bypasses it.

    A count read through RLS is a count of *visible* rows, which is not the same
    as a count of rows. The distinction is the difference between the two
    checkpoints that disagreed.
    """
    from sqlalchemy import create_engine, text

    note = {'rls_enabled_tables': [], 'role_bypasses_rls': None, 'role_is_superuser': None}
    try:
        engine = create_engine(dsn, connect_args={'connect_timeout': 5})
        with engine.connect() as conn:
            note['role_bypasses_rls'] = conn.execute(text(
                'select rolbypassrls from pg_roles where rolname = current_user')).scalar()
            note['role_is_superuser'] = conn.execute(text(
                'select rolsuper from pg_roles where rolname = current_user')).scalar()
            rows = conn.execute(text(
                "select n.nspname || '.' || c.relname "
                "  from pg_class c join pg_namespace n on n.oid = c.relnamespace "
                " where c.relrowsecurity "
                "   and n.nspname in ('public', 'project1_ai') "
                " order by 1")).fetchall()
            note['rls_enabled_tables'] = [r[0] for r in rows]
        engine.dispose()
    except Exception as exc:  # noqa: BLE001
        note['error'] = f'{type(exc).__name__}'
    return note


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)

    entries = _collect_dsns()
    map_rows = []
    for entry in entries:
        probe = _probe(entry['dsn'])
        if probe['reachable']:
            probe['rls'] = _rls_note(entry['dsn'])
        else:
            probe['rls'] = None
        probe['masked_dsn'] = _mask(entry['dsn'])
        probe['env_keys'] = entry['keys']
        probe['env_files'] = entry['files']
        map_rows.append(probe)

    # Collapse by (port, database, role): the same target reached by several keys
    # is one connection, not several, and reporting it twice would overstate the
    # number of places the explanation layer could be pointed at.
    by_target = defaultdict(list)
    for row in map_rows:
        by_target[(row['port'], row['current_database'] if row['reachable']
                   else row['database'], row['role'])].append(row)

    report = {
        'report': 'explanation-db-identity-map/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'env_dir': str(ENV_DIR),
        'distinct_dsns': len(map_rows),
        'distinct_targets': len(by_target),
        'watched_tables': [f'{s}.{t}' for s, t in WATCHED],
        'targets': [
            {
                'port': port, 'database': database, 'role': role,
                'reachable': rows[0]['reachable'],
                'server_version': rows[0]['server_version'],
                'current_database': rows[0].get('current_database'),
                'counts': rows[0]['counts'],
                'counts_bound': rows[0]['counts_bound'],
                'counts_unbound': rows[0]['counts_unbound'],
                'missing_tables': rows[0]['missing_tables'],
                'denied_tables': rows[0]['denied_tables'],
                'rls': rows[0]['rls'],
                'error': rows[0]['error'],
                'env_keys': sorted({k for r in rows for k in r['env_keys']}),
                'env_files': sorted({f for r in rows for f in r['env_files']}),
                'masked_dsns': sorted({r['masked_dsn'] for r in rows}),
            }
            for (port, database, role), rows in sorted(
                by_target.items(), key=lambda kv: (kv[0][0] or 0, str(kv[0][1])))
        ],
        'connections': map_rows,
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')

    print(f'{report["distinct_dsns"]} distinct DSNs → {report["distinct_targets"]} targets')
    for t in report['targets']:
        state = 'reachable' if t['reachable'] else f'unreachable ({t["error"]})'
        print(f'\n:{t["port"]}/{t["database"]} as {t["role"]} — {state}')
        for table in t['counts']:
            bound = t['counts_bound'].get(table)
            unbound = t['counts_unbound'].get(table)
            note = '' if bound == unbound else f'   (unbound={unbound} → RLS-scoped)'
            print(f'    {table}: bound={bound}{note}')
        for table in t['missing_tables']:
            print(f'    {table}: ABSENT')
        for table in t['denied_tables']:
            print(f'    {table}: NO GRANT for this role')
    print(f'\nwritten to {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
