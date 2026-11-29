"""P0 — authoritative runtime state, measured rather than remembered.

Why this script exists
----------------------
The directive arrived with a block of historical figures (146 sessions, 129
submitted, 18 snapshots, 50/50 budget). Every one of them was true at some
checkpoint. None of them is evidence about now. This script re-measures each one
against the live cluster and prints the value it actually read, so a later report
can quote a measurement instead of a memory.

What it will not do
-------------------
* It never writes. Every statement is a SELECT.
* It never prints a password. DSNs are masked before the string is built.
* It never treats an RLS-filtered zero as absent data: every count is taken twice,
  unbound and with the actor bound, and both are reported.
* It does not import, copy or repair a row. Reconciling a cohort by inserting rows
  is the failure mode this script exists to detect.

Usage
-----
    python backend/scripts/p0_runtime_state.py \
        --out deliverables/qg_ee01_extended_20261129/p0_runtime_state.json
"""
from __future__ import annotations

import argparse
import glob
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine.url import make_url  # noqa: E402

#: The entrepreneur whose rows the diagnostic components are scoped to.
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

#: Every table a P0 claim depends on. Counted bound and unbound.
WATCHED = (
    ('public', 'm2_qg_candidates'),
    ('public', 'm2_assessments'),
    ('public', 'm2_business_contexts'),
    ('public', 'm2_measurement_specs'),
    ('public', 'cq_sessions'),
    ('public', 'cq_submission_receipts'),
    ('public', 'ee01_measurement_snapshots'),
    ('project1_ai', 'explanation_results'),
    ('project1_ai', 'explanation_result_validations'),
    ('project1_ai', 'attempts'),
)


def _mask(dsn: str) -> str:
    try:
        url = make_url(dsn)
        if url.password:
            url = url.set(password='***')
        return url.render_as_string(hide_password=False)
    except Exception:  # noqa: BLE001
        return '<unparseable dsn>'


def _dsns() -> dict[str, set[str]]:
    seen: dict[str, set[str]] = {}
    for path in sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '*.env'))) + \
            sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '**' / '*.env'),
                             recursive=True)):
        for key, value in dotenv_values(path).items():
            if value and 'postgresql' in str(value):
                seen.setdefault(key, set()).add(str(value))
    return seen


def _git() -> dict:
    def run(*args):
        return subprocess.run(['git', *args], cwd=str(ROOT.parent), capture_output=True,
                              text=True).stdout.strip()

    status = run('status', '--porcelain').splitlines()
    return {
        'branch': run('rev-parse', '--abbrev-ref', 'HEAD'),
        'head': run('rev-parse', '--short', 'HEAD'),
        'head_date': run('log', '-1', '--format=%cd', '--date=iso'),
        'head_author': run('log', '-1', '--format=%an'),
        'dirty_files': len(status),
        'dirty_paths_of_interest': sorted(
            line.split(maxsplit=1)[-1] for line in status
            if any(token in line for token in (
                'qg_explanation', 'explanation_store', 'budget.py',
                'adaptive_design', 'routing_design', 'stage_four_question_review'))),
    }


def _connections() -> list[dict]:
    out = []
    for key, values in sorted(_dsns().items()):
        for dsn in sorted(values):
            url = make_url(dsn)
            entry = {
                'env_key': key,
                'masked_dsn': _mask(dsn),
                'role': url.username,
                'host': url.host,
                'port': url.port,
                'database': url.database,
            }
            try:
                engine = create_engine(dsn, pool_pre_ping=False)
                with engine.connect() as conn:
                    entry['reachable'] = True
                    entry['server_version'] = conn.execute(
                        text('show server_version')).scalar()
                    entry['current_database'] = conn.execute(
                        text('select current_database()')).scalar()
                    entry['current_user'] = conn.execute(
                        text('select current_user')).scalar()
                    entry['roles'] = [
                        {'rolname': r[0], 'can_login': r[1], 'super': r[2],
                         'bypassrls': r[3]}
                        for r in conn.execute(text(
                            'select rolname, rolcanlogin, rolsuper, rolbypassrls '
                            'from pg_roles where rolname not like \'pg_%\' '
                            'order by rolname'))]
                    entry['memberships'] = [
                        {'role': r[0], 'member': r[1], 'grantor': r[2]}
                        for r in conn.execute(text(
                            'select r.rolname, m.rolname, g.rolname '
                            'from pg_auth_members am '
                            'join pg_roles r on r.oid = am.roleid '
                            'join pg_roles m on m.oid = am.member '
                            'join pg_roles g on g.oid = am.grantor '
                            'order by 1, 2'))]
                    entry['counts'] = _counts(conn)
                engine.dispose()
            except Exception as exc:  # noqa: BLE001 - unreachable is a finding
                entry['reachable'] = False
                entry['error'] = f'{type(exc).__name__}: {str(exc).splitlines()[0][:160]}'
            out.append(entry)
    return out


def _counts(conn) -> dict:
    """Count each watched table twice: unbound, then with the actor bound.

    The two numbers answer different questions. Unbound measures the RLS policy;
    bound measures the rows the application can actually see. Reporting one as if
    it were the other is what produced the earlier disagreement.

    Every probe runs inside its own SAVEPOINT. Without one, the first
    ``InsufficientPrivilege`` aborts the surrounding transaction and every later
    probe reports ``InternalError`` instead of its own answer — which looks like a
    permissions problem across ten tables when it is one problem in one table.
    """
    result = {'bound': {}, 'unbound': {}}
    for bound, bucket in ((False, result['unbound']), (True, result['bound'])):
        for schema, table in WATCHED:
            qualified = f'{schema}.{table}'
            try:
                with conn.begin_nested():
                    conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                                 {'a': ACTOR if bound else ''})
                    if conn.execute(text('select to_regclass(:q)'),
                                    {'q': qualified}).scalar() is None:
                        bucket[qualified] = 'ABSENT'
                        continue
                    bucket[qualified] = conn.execute(
                        text(f'select count(*) from {qualified}')).scalar()
            except Exception as exc:  # noqa: BLE001
                bucket[qualified] = f'NO ACCESS: {type(exc).__name__}'
    return result


def _cohort(engine) -> dict:
    """The CUST03 cohort, reconstructed from the record rather than assumed."""
    with engine.connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': ACTOR})
        columns = [r[0] for r in conn.execute(text(
            "select column_name from information_schema.columns "
            "where table_schema='public' and table_name='cq_sessions' "
            "order by ordinal_position"))]
        by_state = dict(conn.execute(text(
            'select state, count(*) from public.cq_sessions group by 1 order by 1')).all())
        distinct = {}
        for column in ('respondent_id', 'respondent_ref', 'session_id',
                       'campaign_id', 'contract_version', 'source'):
            if column in columns:
                distinct[column] = conn.execute(text(
                    f'select count(distinct {column}) from public.cq_sessions')).scalar()
        receipts = conn.execute(text(
            'select count(*), count(distinct session_id) '
            'from public.cq_submission_receipts')).first() if conn.execute(text(
            "select to_regclass('public.cq_submission_receipts')")).scalar() else None
        window = conn.execute(text(
            'select min(created_at), max(created_at) from public.cq_sessions')).first()
        return {
            'columns': columns,
            'sessions_by_state': by_state,
            'distinct': distinct,
            'receipts': {'rows': receipts[0], 'distinct_sessions': receipts[1]}
                        if receipts else None,
            'written_between': [str(window[0]), str(window[1])] if window else None,
        }


def _budget() -> dict:
    from sitewise.project1 import budget
    return budget.status()


def _prompts() -> dict:
    from sitewise.project1 import qg_explanation_prompt as qg
    from sitewise.project1 import explanation_prompt as ee
    from sitewise.project1.prompts import PROMPTS
    return {
        'qg': {
            'version': qg.PROMPT_VERSION,
            'instruction_sha256': qg.prompt_sha256(),
            'instruction_sha256_pinned': qg.EXPECTED_PROMPT_SHA256,
            'sha_matches': qg.prompt_sha256() == qg.EXPECTED_PROMPT_SHA256,
            'registry_fingerprint': qg.registry_fingerprint(),
            'registry_fingerprint_pinned': qg.EXPECTED_REGISTRY_FINGERPRINT,
            'fingerprint_matches': qg.registry_fingerprint() == qg.EXPECTED_REGISTRY_FINGERPRINT,
            'registered': qg.is_registered(),
            'intended_stage': qg.INTENDED_STAGE,
        },
        'ee01': {
            'version': ee.PROMPT_VERSION,
            'registry_version': PROMPTS['EXPLANATION'].version if 'EXPLANATION' in PROMPTS else None,
            'registry_fingerprint': (PROMPTS['EXPLANATION'].fingerprint
                                     if 'EXPLANATION' in PROMPTS else None),
        },
        'registered_stages': sorted(PROMPTS),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    connections = _connections()
    report = {
        'report': 'p0-runtime-state/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'git': _git(),
        'actor': ACTOR,
        'connections': connections,
        'budget': _budget(),
        'prompts': _prompts(),
    }
    # The cohort is read through the EE-01 role, not the M2 one. The CQ tables are
    # scoped to the EE-01 runtime's ownership model: ``sitewise_e2e`` returns 0
    # rows even with the actor bound, which is a different policy, not empty data.
    for candidate in sorted(_dsns().get('EE01_DATABASE_URL', ())):
        if 'migrated_tests' in candidate and '5544' in candidate:
            engine = create_engine(candidate)
            try:
                report['cohort'] = _cohort(engine)
                report['cohort']['read_through'] = 'EE01_DATABASE_URL (p1_ee01_runtime)'
            finally:
                engine.dispose()
            break

    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT.parent / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding='utf-8')

    git = report['git']
    print(f"HEAD {git['head']} on {git['branch']} ({git['head_date']}, {git['head_author']})")
    print(f"dirty files: {git['dirty_files']}")
    print(f"budget: {report['budget']['spent']}/{report['budget']['authorized_limit']} "
          f"spent, {report['budget']['remaining']} remaining")
    print(f"QG prompt pins: sha={report['prompts']['qg']['sha_matches']} "
          f"fp={report['prompts']['qg']['fingerprint_matches']} "
          f"registered={report['prompts']['qg']['registered']}")
    if 'cohort' in report:
        print('cohort by state:', report['cohort']['sessions_by_state'])
        print('distinct:', report['cohort']['distinct'])
    print(f"wrote {out}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
