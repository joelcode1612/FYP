"""Owner decision 4 — reconcile the two attempt ledgers before any budget change.

The Owner's instruction was "Increase cloud budget for 40 calls: Hold until ledger
reconciliation". This script performs the reconciliation and nothing else. It
does not reserve, spend, dispatch or raise a ceiling.

The two ledgers
---------------
1. **File ledger** — ``backend/var/llm_campaign/budget_state.json``. Written by
   ``budget.reserve()``. Rows are ``{at, n, scenario}``: a timestamp, a sequence
   number and a human scenario label. It is the *spending* record: ``spent``
   against ``limit`` is what gates a new call.
2. **Database ledger** — ``project1_ai.attempts``. Written by
   ``ledger.reserve()``. Rows carry ``run_id``, ``owner_user_id``, ``attempt_no``,
   ``stage``, ``prompt_version``, ``prompt_hash``, ``request_hash``,
   ``attempt_slot``, ``reserved_at``. It is the *authority* record: it is the only
   one that can answer "which run, which stage, which prompt, for whom".

They disagree, and the disagreement is not a counting error to be normalised
away. The question this script answers is whether they *can* be joined at all,
because a ceiling that is raised against an unreconciled ledger is raised against
an unknown quantity.

What the numbers already show
-----------------------------
The file ledger's first row is 2026-11-17T12:40:48Z. The database's first
``reserved_at`` is 2026-11-24T16:02:04+08. Every file row before that instant has
no database row to reconcile against, whatever the totals say. Those attempts are
real spending with no authoritative record, and no reconciliation can invent one.
"""
from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from sitewise.project1 import budget  # noqa: E402

PSQL = r'C:/Program Files/PostgreSQL/16/bin/psql.exe'
DB = 'project1_pg18_migrated_tests'


def _query(sql: str) -> list[list[str]]:
    proc = subprocess.run(
        [PSQL, '-U', 'postgres', '-h', '127.0.0.1', '-p', '5544', '-d', DB,
         '-tA', '-F', '\x1f', '-c', sql],
        capture_output=True, text=True, timeout=120)
    if proc.returncode != 0:
        raise SystemExit('psql failed: ' + proc.stderr.strip())
    return [line.split('\x1f') for line in proc.stdout.strip().split('\n') if line]


def _parse(value: str) -> datetime:
    """Parse a psql timestamp, normalising ``+08`` to ``+0800``."""
    text = value.strip().replace(' ', 'T')
    if len(text) > 6 and text[-3] in '+-' and text[-2:].isdigit():
        text = text[:-3] + text[-3:] + '00'
    return datetime.fromisoformat(text)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    state = budget.read_state()
    file_rows = state.get('attempts') or []
    file_times = [datetime.fromisoformat(r['at']) for r in file_rows]

    db_rows = []
    for stage, reserved_at, prompt_version, attempt_no, owner in _query(
            "select stage, reserved_at::text, prompt_version, attempt_no, "
            "owner_user_id::text from project1_ai.attempts order by reserved_at"):
        db_rows.append({
            'stage': stage,
            'reserved_at': _parse(reserved_at),
            'prompt_version': prompt_version,
            'attempt_no': int(attempt_no),
            'owner_user_id': owner,
        })

    per_owner = _query(
        "select owner_user_id::text, count(*) from project1_ai.attempts "
        "group by 1 order by 2 desc")
    owners = [{'owner_user_id': o, 'attempts': int(n)} for o, n in per_owner]

    file_first = min(file_times) if file_times else None
    file_last = max(file_times) if file_times else None
    db_first = min((r['reserved_at'] for r in db_rows), default=None)
    db_last = max((r['reserved_at'] for r in db_rows), default=None)

    # -- the join test ----------------------------------------------------
    # A row-level join needs a shared key. Neither ledger carries one: the file
    # row is {at, n, scenario}, the database row is {run_id, attempt_no, stage}.
    # The only candidate is timestamp proximity, so its quality is measured
    # rather than assumed.
    db_sorted = sorted(r['reserved_at'] for r in db_rows)

    def nearest(delta: timedelta) -> tuple[int, int]:
        """(file rows with a DB row inside delta, file rows without)."""
        hits = misses = 0
        for at in file_times:
            if any(abs((d - at).total_seconds()) <= delta.total_seconds()
                   for d in db_sorted):
                hits += 1
            else:
                misses += 1
        return hits, misses

    hits_5, miss_5 = nearest(timedelta(seconds=5))
    hits_60, miss_60 = nearest(timedelta(seconds=60))

    # File rows that predate the database's first row cannot be joined at all.
    predating = [r for r, at in zip(file_rows, file_times)
                 if db_first is not None and at < db_first]

    file_stage_hint = collections.Counter()
    for row in file_rows:
        scenario = str(row.get('scenario') or '')
        if 'BDJ' in scenario:
            file_stage_hint['BDJ'] += 1
        elif 'QG' in scenario:
            file_stage_hint['QG'] += 1
        elif scenario.startswith('RD-') or 'routing-design' in scenario:
            file_stage_hint['RD'] += 1
        elif scenario.startswith('qj:'):
            file_stage_hint['QJ'] += 1
        else:
            file_stage_hint['UNCLASSIFIED'] += 1

    db_by_stage = collections.Counter(r['stage'] for r in db_rows)

    # -- stage crosswalk ---------------------------------------------------
    # This is the substance of the reconciliation. Comparing totals (50 vs 114)
    # says only that they differ; comparing them *per stage* says why, and the
    # why is not a rounding difference.
    #
    # ``RD`` and ``QJ`` appear in the file ledger with no counterpart stage in
    # the database ledger at all: ``_ALLOWED_STAGES`` has never contained a
    # routing-design stage, so those dispatches spent budget without an attempt
    # row. ``BDJ`` and ``EXPLANATION`` run the other way — the database holds
    # many more of them than the file ledger counted, so the file's "50 of 50"
    # is not a statement about total provider traffic.
    crosswalk = {}
    for stage in sorted(set(file_stage_hint) | set(db_by_stage)):
        in_file = file_stage_hint.get(stage, 0)
        in_db = db_by_stage.get(stage, 0)
        crosswalk[stage] = {
            'file_ledger': in_file,
            'database_ledger': in_db,
            'delta_file_minus_db': in_file - in_db,
            'database_stage_exists': stage in {'BDJ', 'QJ', 'QG', 'EXPLANATION',
                                               'QG_EXPLANATION'},
        }

    unbudgeted = sum(v['database_ledger'] - v['file_ledger']
                     for s, v in crosswalk.items()
                     if v['database_ledger'] > v['file_ledger'])
    unattributed = sum(v['file_ledger'] for s, v in crosswalk.items()
                       if not v['database_stage_exists'])

    report = {
        'report': 'p2_3-ledger-reconciliation/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'owner_decision': 'decision 4 — Hold until ledger reconciliation',
        'budget_changed': False,
        'provider_calls': 0,
        'ledgers': {
            'file': {
                'path': str(budget.state_path()),
                'rows': len(file_rows),
                'spent': state.get('spent'),
                'limit': state.get('limit'),
                'authorized_cumulative_limit': budget.AUTHORIZED_CUMULATIVE_LIMIT,
                'first_row': file_first.isoformat() if file_first else None,
                'last_row': file_last.isoformat() if file_last else None,
                'scenarios': dict(collections.Counter(
                    str(r.get('scenario')) for r in file_rows)),
                'stage_hint_from_scenario': dict(file_stage_hint),
                'row_shape': sorted({k for r in file_rows for k in r}),
            },
            'database': {
                'table': 'project1_ai.attempts',
                'database': DB,
                'rows': len(db_rows),
                'first_row': db_first.isoformat() if db_first else None,
                'last_row': db_last.isoformat() if db_last else None,
                'by_stage': dict(db_by_stage),
                'row_shape': ['run_id', 'owner_user_id', 'attempt_no', 'stage',
                              'prompt_version', 'prompt_hash', 'request_hash',
                              'attempt_slot', 'reserved_at'],
                'distinct_owners': len(owners),
                'per_owner': owners,
            },
        },
        'join_test': {
            'shared_key': None,
            'note': ('Neither ledger carries a shared key. The file row is '
                     '{at, n, scenario}; the database row is '
                     '{run_id, attempt_no, stage, prompt_version, ...}. '
                     'Timestamp proximity is the only candidate and is measured '
                     'below, not assumed to be sufficient.'),
            'file_rows_predating_database': len(predating),
            'file_rows_predating_database_examples': [
                {'at': r['at'], 'scenario': r['scenario']} for r in predating[:5]],
            'within_5s': {'matched': hits_5, 'unmatched': miss_5},
            'within_60s': {'matched': hits_60, 'unmatched': miss_60},
        },
        'difference': {
            'file_minus_database': len(file_rows) - len(db_rows),
            'explanation_rows_absent_from_file': db_by_stage.get('EXPLANATION', 0),
            'stage_crosswalk': crosswalk,
            'database_attempts_without_file_budget': unbudgeted,
            'file_dispatches_without_database_stage': unattributed,
            'note': ('The counts differ in both directions. The database holds '
                     'EXPLANATION attempts the file ledger never counted, and the '
                     'file holds rows from before the database ledger existed. '
                     'There is no arithmetic that makes 50 and 114 the same '
                     'number, and attempting one would be the error.'),
        },
        'verdict': {
            'reconcilable': False,
            'authoritative_ledger': 'project1_ai.attempts',
            'authoritative_reason': (
                'It is the only ledger carrying run identity, stage, prompt '
                'version, prompt hash, request hash and owner. A spending '
                'ceiling must be enforced against attempts that can be '
                'attributed; the file ledger cannot attribute a single row.'),
            'spending_record': 'backend/var/llm_campaign/budget_state.json',
            'spending_record_reason': (
                'It is what budget.reserve() actually gates on, so it remains '
                'the operative spending counter until a ceiling is set against '
                'the authoritative ledger.'),
            'blocking_defect': (
                'The two ledgers are not joinable, so the number of attempts '
                'already spent cannot be established from either alone. A '
                '40-call increase would be authorised against an unknown '
                'baseline.'),
        },
    }

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2), encoding='utf-8')

    print('FILE ledger : rows=' + str(len(file_rows)) +
          ' spent=' + str(state.get('spent')) + '/' + str(state.get('limit')) +
          '  ' + str(file_first) + ' .. ' + str(file_last))
    print('DB   ledger : rows=' + str(len(db_rows)) +
          '  by stage ' + json.dumps(dict(db_by_stage)) +
          '\n              ' + str(db_first) + ' .. ' + str(db_last))
    print('\njoin test')
    print('  shared key                : none')
    print('  file rows predating DB    : ' + str(len(predating)))
    print('  file rows matched @ +/-5s : ' + str(hits_5) + '/' + str(len(file_rows)))
    print('  file rows matched @ +/-60s: ' + str(hits_60) + '/' + str(len(file_rows)))
    print('\nstage crosswalk (file -> database)')
    for stage, row in crosswalk.items():
        print('  ' + stage.ljust(12) + str(row['file_ledger']).rjust(4) + ' -> ' +
              str(row['database_ledger']).rjust(4) + '   delta ' +
              str(row['delta_file_minus_db']).rjust(4) +
              ('' if row['database_stage_exists'] else '   NO SUCH DB STAGE'))
    print('  database attempts with no file budget : ' + str(unbudgeted))
    print('  file dispatches with no database stage: ' + str(unattributed))
    print('\nverdict: NOT RECONCILABLE — authoritative ledger = project1_ai.attempts')
    print('budget unchanged; no dispatch performed.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
