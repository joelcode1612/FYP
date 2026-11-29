"""CP-PE-PERF -- consolidate every execution into the role/version performance matrix.

Three sources, merged, nothing dropped:

``BASE``      the 102 executions from ``PROMPT_ROLE_EVAL_20261128``. Reused because
              the brief allows reuse where test conditions are equivalent: same
              model, temperature, schema, prompt fingerprint. They differ in one
              respect that is stated rather than hidden -- those runs used a 90 s
              harness timeout, not production's 30 s, which changes no measured
              duration but does mean some would have timed out in production.
``VERSION``   the instrumented runs from ``perf_versions.py``.
``PROBE``     floor, input-sweep and output-sweep diagnostics.

Slow runs, failures and timeouts are all included. A matrix that excluded them
would answer a question nobody asked.

Usage:
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_stats.py
"""
from __future__ import annotations

import json
import pathlib
import statistics
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[2]
PERF = ROOT / 'deliverables' / 'PROMPT_PERF_20261128'
BASE_FILES = [
    ROOT / 'deliverables' / 'PROMPT_ROLE_EVAL_20261128' / '04_CLOUD_EXECUTION_RECORDS.jsonl',
]
NEW = PERF / 'INDIVIDUAL_CLOUD_EXECUTIONS.jsonl'
TARGET_S = 3.000
PRODUCTION_TIMEOUT_S = 30


def _load(path: pathlib.Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding='utf-8') as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _role(record: dict) -> str:
    if record.get('role'):
        return record['role']
    return 'qg' if 'QG' in record.get('prompt_key', '') else '?'


def _version(record: dict) -> str:
    """Group by prompt version, not by arm label.

    The two record sets disagree on what ``arm`` means -- the earlier harness used
    short labels (``rules_v1``) and this one uses the version string. Grouping by
    the version merges them into one row per artifact, which is the unit the brief
    reports on; the arm labels are kept beside the row so nothing is lost.
    """
    return record.get('prompt_version') or record.get('arm') or '?'


def _percentile(sorted_values: list[float], p: float) -> float:
    """Nearest-rank percentile. With n < 20 this is the max for p >= 0.95, which
    the matrix states rather than disguises as an estimate."""
    if not sorted_values:
        return float('nan')
    index = min(len(sorted_values) - 1, max(0, int(round(p * (len(sorted_values) - 1)))))
    return sorted_values[index]


def _stats(records: list[dict]) -> dict:
    durations = sorted(r['seconds'] for r in records)
    n = len(durations)
    return {
        'n': n,
        'min_s': round(durations[0], 3),
        'mean_s': round(statistics.mean(durations), 3),
        'median_s': round(statistics.median(durations), 3),
        'max_s': round(durations[-1], 3),
        'p90_s': round(_percentile(durations, 0.90), 3),
        'p95_s': round(_percentile(durations, 0.95), 3),
        'stdev_s': round(statistics.stdev(durations), 3) if n > 1 else 0.0,
        'under_3s': sum(1 for d in durations if d < TARGET_S),
        'pct_under_3s': round(100.0 * sum(1 for d in durations if d < TARGET_S) / n, 1),
        'over_3s': sum(1 for d in durations if d >= TARGET_S),
        'over_production_timeout': sum(1 for d in durations if d > PRODUCTION_TIMEOUT_S),
    }


def main() -> int:
    base: list[dict] = []
    for path in BASE_FILES:
        base.extend(_load(path))
    new = _load(NEW)
    versions = [r for r in new if r.get('probe') == 'VERSION']
    probes = [r for r in new if r.get('probe') in {'P0', 'P1', 'P2', 'P3', 'FLOOR'}]

    # BASE records carry no 'probe' key; give them one so the split is explicit.
    for record in base:
        record.setdefault('probe', 'BASE')

    executions = base + versions
    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for record in executions:
        grouped[(_role(record), _version(record))].append(record)

    matrix = {}
    for (role, arm), records in sorted(grouped.items()):
        row = _stats(records)
        row['role'] = role
        row['arm'] = arm
        row['arm_labels'] = sorted({r.get('arm') for r in records if r.get('arm')})
        row['prompt_version'] = records[0].get('prompt_version')
        row['prompt_fingerprint'] = records[0].get('prompt_fingerprint')
        # A timeout is an outcome the provider never answered, or an explicit
        # timeout code. Both are counted, neither is dropped.
        row['timeouts'] = sum(
            1 for r in records
            if 'TIMEOUT' in str(r.get('outcome', ''))
            or (r.get('outcome', 'OK') not in {'OK', 'PASS', 'FAIL'}
                and (r.get('provider_execution') or {}).get('http_status') is None))
        valid = [r for r in records
                 if (r.get('validation') or {}).get('result') == 'PASS']
        row['structural_pass'] = len(valid)
        row['structural_rate'] = round(100.0 * len(valid) / len(records), 1)
        row['http_200'] = sum(1 for r in records
                              if (r.get('provider_execution') or {}).get('http_status') == 200
                              or r.get('http_status') == 200)
        matrix[f'{role}/{arm}'] = row

    out = PERF / 'performance_matrix.json'
    out.write_text(json.dumps({'generated_from': {
        'base_records': len(base), 'version_records': len(versions),
        'probe_records': len(probes)}, 'target_seconds': TARGET_S,
        'production_timeout_seconds': PRODUCTION_TIMEOUT_S,
        'matrix': matrix}, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')

    header = (f"{'role':10s} {'version':30s} {'n':>3s} {'min':>7s} {'mean':>7s} "
              f"{'med':>7s} {'max':>7s} {'p90':>7s} {'p95':>7s} {'sd':>6s} "
              f"{'<3s':>4s} {'%<3s':>5s} {'>30s':>4s}")
    print(header)
    print('-' * len(header))
    for key, row in matrix.items():
        print(f"{row['role']:10s} {row['arm']:30s} {row['n']:3d} {row['min_s']:7.3f} "
              f"{row['mean_s']:7.3f} {row['median_s']:7.3f} {row['max_s']:7.3f} "
              f"{row['p90_s']:7.3f} {row['p95_s']:7.3f} {row['stdev_s']:6.3f} "
              f"{row['under_3s']:4d} {row['pct_under_3s']:5.1f} "
              f"{row['over_production_timeout']:4d}")
    print()
    print('base', len(base), 'version', len(versions), 'probe', len(probes))
    all_durations = [r['seconds'] for r in executions]
    print('overall min %.3f  under-3s %d/%d' % (
        min(all_durations), sum(1 for d in all_durations if d < TARGET_S),
        len(all_durations)))
    print('wrote', out)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
