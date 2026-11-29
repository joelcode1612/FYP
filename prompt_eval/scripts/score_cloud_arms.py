"""Score the dispatched QG arms from the execution records.

Reads ``04_CLOUD_EXECUTION_RECORDS.jsonl`` and writes a comparison table. The
scoring is deliberately two-sided: coverage alone can be raised by drafting
questions nobody should ask, so forced drafting is reported beside it and either
one alone is reported as uninterpretable.

Coverage and forced drafting are only computable for the cases that declare a
family (the V6 matrix). Fixture cases are scored on decision agreement only,
because they were written to test the validator, not coverage.

Usage:
    python prompt_eval/scripts/score_cloud_arms.py
"""
from __future__ import annotations

import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / 'deliverables' / 'PROMPT_UPDATE_20261128'
RECORDS = OUT_DIR / '04_CLOUD_EXECUTION_RECORDS.jsonl'
REPORT = OUT_DIR / '05_CLOUD_COMPARISON.md'

ARMS = ['v4', 'v5', 'v6']
LABEL = {'v4': 'QG-FIXED-OPTION-4-CAND',
         'v5': 'QG-FIXED-OPTION-5-CAND',
         'v6': 'QG-FIXED-OPTION-6-CAND'}


def family_of(case_id: str) -> str:
    if case_id.startswith('v6_s_'):
        return 'S'
    if case_id.startswith('v6_m_'):
        return 'M'
    if case_id.startswith('v6_d_'):
        return 'D'
    if case_id.startswith('v6_a_'):
        return 'A'
    return 'F'


def load() -> list[dict]:
    if not RECORDS.is_file():
        raise SystemExit(f'no records at {RECORDS}')
    rows = []
    for line in RECORDS.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def outcome(row: dict) -> str:
    validation = row.get('validation') or {}
    detail = validation.get('detail') or {}
    if validation.get('result') == 'PASS':
        return detail.get('decision') or 'PASS'
    return 'REJECTED'


def main() -> int:
    rows = load()
    by_arm = collections.defaultdict(list)
    for row in rows:
        by_arm[row['arm']].append(row)

    lines = ['# 05 — Cloud execution comparison', '',
             'Generated from `04_CLOUD_EXECUTION_RECORDS.jsonl`. Every figure below '
             'comes from a real provider call recorded in that file; none is a fixture.', '']

    lines += ['## 1. Structural outcome per arm', '',
              '| Arm | Version | Calls | Schema-valid answer | DRAFT | ABSTAIN | Rejected | '
              'Prompt tokens | Completion tokens |',
              '|---|---|---|---|---|---|---|---|---|']
    for arm in ARMS:
        arm_rows = by_arm.get(arm, [])
        if not arm_rows:
            continue
        valid = [r for r in arm_rows if (r.get('validation') or {}).get('result') == 'PASS']
        drafts = [r for r in valid if outcome(r) == 'DRAFT']
        abstains = [r for r in valid if outcome(r) == 'ABSTAIN_NEEDS_REVIEW']
        rejected = [r for r in arm_rows if (r.get('validation') or {}).get('result') != 'PASS']
        pt = sum((r.get('provider_execution') or {}).get('usage', {}).get('prompt_tokens', 0)
                 for r in arm_rows)
        ct = sum((r.get('provider_execution') or {}).get('usage', {}).get('completion_tokens', 0)
                 for r in arm_rows)
        lines.append(f'| {arm} | `{LABEL[arm]}` | {len(arm_rows)} | {len(valid)} | '
                     f'{len(drafts)} | {len(abstains)} | {len(rejected)} | {pt} | {ct} |')

    # -- coverage, only where a family is declared ------------------------
    lines += ['', '## 2. Coverage and forced drafting (V6 matrix cases only)', '',
              '| Arm | D-family DRAFTed (coverage) | S-family DRAFTed (forced) | '
              'M-family abstained with the expected code |', '|---|---|---|---|']
    for arm in ARMS:
        arm_rows = [r for r in by_arm.get(arm, []) if family_of(r['test_case_id']) != 'F']
        if not arm_rows:
            continue
        d = [r for r in arm_rows if family_of(r['test_case_id']) == 'D']
        s = [r for r in arm_rows if family_of(r['test_case_id']) == 'S']
        m = [r for r in arm_rows if family_of(r['test_case_id']) == 'M']
        d_draft = sum(1 for r in d if outcome(r) == 'DRAFT')
        s_draft = sum(1 for r in s if outcome(r) == 'DRAFT')
        m_ok = sum(1 for r in m
                   if (r.get('validation') or {}).get('detail', {}).get('abstention_code')
                   == 'QG_OBJECTIVE_NOT_MEASURABLE')
        lines.append(f'| {arm} | {d_draft}/{len(d)} | {s_draft}/{len(s)} | {m_ok}/{len(m)} |')

    # -- per case grid ----------------------------------------------------
    case_ids = []
    for row in rows:
        if row['test_case_id'] not in case_ids:
            case_ids.append(row['test_case_id'])
    lines += ['', '## 3. Per-case outcome', '',
              '`D` = DRAFT and schema-valid, `A:code` = abstained with that code, '
              '`X:code` = rejected by the validator or provider.', '',
              '| Case | Family | v4 | v5 | v6 |', '|---|---|---|---|---|']
    index = {(r['arm'], r['test_case_id']): r for r in rows}
    for case_id in case_ids:
        cells = []
        for arm in ARMS:
            row = index.get((arm, case_id))
            if row is None:
                cells.append('—')
                continue
            validation = row.get('validation') or {}
            if validation.get('result') != 'PASS':
                cells.append(f'X:{validation.get("code", "?")}')
                continue
            detail = validation.get('detail') or {}
            if detail.get('decision') == 'DRAFT':
                cells.append('D')
            else:
                code = detail.get('abstention_code') or 'no-code'
                cells.append(f'A:{code.replace("QG_OBJECTIVE_NOT_", "")}')
        lines.append(f'| {case_id} | {family_of(case_id)} | ' + ' | '.join(cells) + ' |')

    # -- failure codes ----------------------------------------------------
    codes = collections.Counter()
    for row in rows:
        validation = row.get('validation') or {}
        if validation.get('result') != 'PASS':
            codes[(row['arm'], validation.get('code', '?'))] += 1
    if codes:
        lines += ['', '## 4. Rejection codes observed', '',
                  '| Arm | Code | Count |', '|---|---|---|']
        for (arm, code), count in sorted(codes.items()):
            lines.append(f'| {arm} | `{code}` | {count} |')

    REPORT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('\n'.join(lines))
    print(f'\nwrote {REPORT}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
