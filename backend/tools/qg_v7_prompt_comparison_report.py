"""Generate the mandatory side-by-side question and rubric reports.

Reads the bounded A/B/C cloud-comparison evidence and writes two auditable
Markdown files. No provider call and no database write is made.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT = (ROOT / 'backend' / 'reports' / 'qg_v7_prompt_reliability_20261207')
EVIDENCE = REPORT / 'comparison_abc' / 'comparison.json'

WEIGHTS = [
    ('Objective alignment', 20),
    ('Construct correctness', 15),
    ('Clarity / readability', 15),
    ('Option quality', 15),
    ('Grounding', 10),
    ('Neutrality', 10),
    ('Non-redundancy', 5),
    ('Denominator consistency', 5),
    ('Validation / exploration alignment', 5),
]

# Scores are 0-5. A provider failure has no question to score. A production
# validator rejection is a hard reject and receives 0 in every dimension.
SCORES = {
    ('low_yield/O02_VALIDATION', 'A_original'):
        [5, 4, 4, 3, 5, 5, 3, 4, 5],
    ('low_yield/O02_VALIDATION', 'C_p05_quality'):
        [5, 5, 4, 5, 5, 5, 4, 5, 5],
    ('low_yield/O02_EXPLORATION', 'C_p05_quality'):
        [5, 5, 4, 5, 5, 5, 4, 5, 5],
    ('low_yield/O05_VALIDATION', 'C_p05_quality'):
        [5, 4, 5, 5, 5, 5, 4, 5, 5],
    ('low_yield/O05_VALIDATION', 'B_reliability'):
        [5, 4, 4, 3, 5, 5, 4, 5, 5],
}


def _cell(value) -> str:
    if value is None or value == '':
        return '—'
    if isinstance(value, (list, tuple)):
        value = '; '.join(str(v) for v in value)
    return str(value).replace('|', '\\|').replace('\n', '<br>')


def _validation(record: dict) -> str:
    if record.get('outcome') != 'COMPLETE':
        return 'No usable response'
    validation = record.get('validation') or {}
    if validation.get('status') == 'VALID':
        return f"VALID — {validation.get('decision', 'DRAFT')}"
    return f"REJECTED — {validation.get('code', 'UNKNOWN')}"


def _rejection(record: dict) -> str:
    if record.get('outcome') == 'FAILED':
        return _cell(record.get('reason'))
    validation = record.get('validation') or {}
    return _cell(validation.get('code'))


def _weighted(scores: list[int]) -> float:
    return round(sum(weight * score / 5 for (_, weight), score in zip(WEIGHTS, scores)), 2)


def main() -> None:
    data = json.loads(EVIDENCE.read_text(encoding='utf-8'))
    records = data['cases']

    question_lines = [
        '# QG V7 — actual generated question comparison (A/B/C)',
        '',
        'Evidence: `comparison_abc/comparison.json`, 12 genuine TokenHarbor calls, '
        '2026-12-07. Read-only replay; no question was persisted.',
        '',
        'The table reports the actual provider JSON, not a hypothetical example. '
        '`No usable response` means the provider did not return a complete JSON object. '
        'Complete option lists are shown as `code=label` in emitted order.',
        '',
        '| Case | Version | Objective / purpose | Stem | Complete options | Response format | Construct | Population | Denominator | Source refs | Interpretation and limitations | Validation | Rejection reason |',
        '|---|---|---|---|---|---|---|---|---|---|---|---|---|',
    ]
    for record in records:
        raw = record.get('raw') or {}
        measurement = raw.get('fixed_measurement') or {}
        options = '; '.join(
            f"{option.get('code')}={option.get('label')}"
            for option in measurement.get('options') or []) or 'No usable response'
        interpretation = measurement.get('interpretation')
        limitations = measurement.get('limitations')
        interpretation_cell = _cell(interpretation)
        if limitations:
            interpretation_cell += f'<br>Limitations: {_cell(limitations)}'
        question_lines.append(
            '| {case} | {version} | {objective} / {purpose} | {stem} | {options} | '
            '{format} | {construct} | {population} | {denominator} | {sources} | '
            '{interpretation} | {validation} | {reason} |'.format(
                case=_cell(record['case']),
                version=_cell(record['version']),
                objective=_cell(record.get('objective')),
                purpose=_cell(record.get('purpose')),
                stem=_cell(raw.get('question') or 'No usable response'),
                options=_cell(options),
                format=_cell(measurement.get('response_format')),
                construct=_cell(measurement.get('construct')),
                population=_cell(measurement.get('population')),
                denominator=_cell(raw.get('denominator_specification')),
                sources=_cell(raw.get('used_confirmed_facts')),
                interpretation=interpretation_cell,
                validation=_validation(record),
                reason=_rejection(record),
            ))
    (REPORT / 'QUESTION_COMPARISON.md').write_text(
        '\n'.join(question_lines) + '\n', encoding='utf-8')

    rubric_lines = [
        '# QG V7 — questionnaire quality rubric scores (A/B/C)',
        '',
        'Each dimension is scored 0–5 and weighted by the owner-specified percentage. '
        'A provider failure has no question to score. A production validator rejection '
        'is a hard reject: the final score is 0 even when the prose appears strong.',
        '',
        '| Dimension | Weight |',
        '|---|---:|',
    ]
    for name, weight in WEIGHTS:
        rubric_lines.append(f'| {name} | {weight}% |')
    rubric_lines += [
        '',
        '| Case | Version | ' + ' | '.join(name for name, _ in WEIGHTS) +
        ' | Weighted score | Hard reject reason |',
        '|---|---|' + '---:|' * len(WEIGHTS) + '---:|---|',
    ]
    by_version = {}
    for record in records:
        key = (record['case'], record['version'])
        scores = SCORES.get(key, [0] * len(WEIGHTS))
        validation = record.get('validation') or {}
        hard = ''
        if record.get('outcome') == 'FAILED':
            hard = record.get('reason', 'PROVIDER_FAILURE')
        elif validation.get('status') == 'REJECTED':
            hard = validation.get('code', 'VALIDATION_REJECTED')
        weighted = _weighted(scores)
        by_version.setdefault(record['version'], []).append(weighted)
        rubric_lines.append(
            '| {case} | {version} | {scores} | {weighted} | {hard} |'.format(
                case=_cell(record['case']),
                version=_cell(record['version']),
                scores=' | '.join(str(score) for score in scores),
                weighted=weighted,
                hard=_cell(hard),
            ))
    rubric_lines += ['', '## Aggregate', '', '| Version | Cases | Mean score | Mean on non-rejected cases |', '|---|---:|---:|---:|']
    for version, values in by_version.items():
        non_rejected = [value for value in values if value > 0]
        rubric_lines.append(
            f'| {version} | {len(values)} | '
            f'{round(sum(values) / len(values), 2)} | '
            f'{round(sum(non_rejected) / len(non_rejected), 2) if non_rejected else "—"} |')
    (REPORT / 'RUBRIC_SCORES.md').write_text(
        '\n'.join(rubric_lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
