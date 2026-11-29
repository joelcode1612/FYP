"""Compare the four QG arms on the same seventeen cases.

The v4/v5/v6 records were produced earlier (51 calls) and are re-read here rather
than re-executed: the brief says not to repeat paid executions, and the records
carry the full packet and raw response, so a comparison from them is exact.

Prints one row per (case, arm) and a summary per arm. Also measures the two
things V6.1 was changed to fix: justification length and the presence of a
narrowing disclosure.
"""
from __future__ import annotations

import collections
import io
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))

OLD = ROOT / 'deliverables' / 'PROMPT_UPDATE_20261128' / '04_CLOUD_EXECUTION_RECORDS.jsonl'
NEW = ROOT / 'deliverables' / 'PROMPT_ROLE_EVAL_20261128' / '04c_QG_V61_RECORDS.jsonl'
ARMS = ('v4', 'v5', 'v6', 'v61')

FIXTURE = ('qg_complete_offer', 'qg_missing_price', 'qg_ambiguous_measurement',
           'qg_binary_format', 'qg_unsourced_offer_component')
#: Cases where the correct outcome is a drafted item, from V6_TEST_MATRIX.json.
COVERAGE = ('v6_d_general_when_thin', 'v6_d_broad_objective', 'v6_m_bundled_objective')


def load():
    rows = []
    for path in (OLD, NEW):
        if not path.exists():
            continue
        for line in io.open(path, encoding='utf-8'):
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def decision(record):
    body = record.get('parsed_response') or {}
    if not body:
        raw = record.get('raw_response')
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = {}
    return body.get('decision'), body.get('abstention_code'), body


def main() -> int:
    rows = load()
    by = {(r['arm'], r['test_case_id']): r for r in rows}
    cases = [c for c in
             [f for f in FIXTURE] + sorted({r['test_case_id'] for r in rows
                                            if r['test_case_id'].startswith('v6_')})
             if any((a, c) in by for a in ARMS)]

    print(f'{"case":<32}' + ''.join(f'{a:>12}' for a in ARMS))
    tally = collections.defaultdict(collections.Counter)
    for case in cases:
        cells = []
        for arm in ARMS:
            record = by.get((arm, case))
            if record is None:
                cells.append('—')
                continue
            verdict = (record.get('validation') or {}).get('result', '?')
            code = (record.get('validation') or {}).get('code') or ''
            mark = 'PASS' if verdict == 'PASS' else ('TRUNC' if 'INCOMPLETE' in code
                                                    else 'FAIL')
            tally[arm][mark] += 1
            cells.append(mark)
        print(f'{case:<32}' + ''.join(f'{c:>12}' for c in cells))

    print('\n-- structural validity --')
    for arm in ARMS:
        total = sum(tally[arm].values())
        if not total:
            continue
        print(f'  {arm:<4} n={total:<3} ' +
              '  '.join(f'{k}={v}' for k, v in sorted(tally[arm].items())) +
              f'   pass rate {tally[arm]["PASS"] / total:.0%}')

    print('\n-- coverage on the three draft-required cases --')
    for arm in ARMS:
        drafted = 0
        for case in COVERAGE:
            record = by.get((arm, case))
            if record is None:
                continue
            decision_value, _, _ = decision(record)
            if decision_value == 'DRAFT':
                drafted += 1
        print(f'  {arm:<4} {drafted}/{len(COVERAGE)} drafted')

    print('\n-- justification length and narrowing disclosure --')
    for arm in ARMS:
        lengths = []
        narrowed = 0
        for case in cases:
            record = by.get((arm, case))
            if record is None:
                continue
            _, _, body = decision(record)
            text = body.get('justification') or ''
            if text:
                lengths.append(len(text))
            if 'NARROWED CONSTRUCT' in (body.get('limitations') or ''):
                narrowed += 1
        if lengths:
            print(f'  {arm:<4} n={len(lengths):<3} median={statistics.median(lengths):.0f} '
                  f'max={max(lengths)} over-1000={sum(1 for x in lengths if x > 1000)} '
                  f'narrowed-disclosed={narrowed}')

    print('\n-- duration --')
    for arm in ARMS:
        d = [r['seconds'] for r in rows if r['arm'] == arm]
        if not d:
            continue
        ds = sorted(d)
        p95 = ds[min(len(ds) - 1, int(round(0.95 * (len(ds) - 1))))]
        print(f'  {arm:<4} n={len(d):<3} mean={statistics.mean(d):.1f} '
              f'median={statistics.median(d):.1f} max={max(d):.1f} p95={p95:.1f}')

    print('\n-- abstention codes emitted --')
    for arm in ARMS:
        codes = collections.Counter()
        for case in cases:
            record = by.get((arm, case))
            if record is None:
                continue
            _, code, body = decision(record)
            if body.get('decision') == 'ABSTAIN_NEEDS_REVIEW':
                codes[str(code)] += 1
        if codes:
            print(f'  {arm}: {dict(codes)}')

    out = ROOT / 'deliverables' / 'PROMPT_ROLE_EVAL_20261128' / 'compare_qg.json'
    out.write_text(json.dumps({a: dict(tally[a]) for a in ARMS},
                              indent=2) + '\n', encoding='utf-8')
    print(f'\nwrote {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
