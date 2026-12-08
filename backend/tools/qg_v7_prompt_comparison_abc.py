"""Bounded genuine-cloud A/B/C comparison for QG V7 prompts.

This is read-only with respect to assessments. It replays captured, already
consented QG inputs through the governed ``TokenHarbor`` adapter and records
genuine provider outputs. It never persists a question, changes a decision,
publishes a questionnaire, or mutates active execution prompt keys.

The run uses 4 cases x 3 prompt versions = 12 calls, with rotated version order
so a single prompt is not always first or last. Conditions are otherwise
identical: same provider, model, temperature, max_tokens, structured mode,
output schema and captured user input; only the system instruction differs.

Usage::

    .venv/Scripts/python.exe tools/qg_v7_prompt_comparison_abc.py --dry-run
    .venv/Scripts/python.exe tools/qg_v7_prompt_comparison_abc.py \
        --live --owner-authorized
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'backend' / 'tools'))

from sitewise.core import config as core_config  # noqa: E402
from sitewise.project1.provider import TokenHarbor  # noqa: E402
from sitewise.project1.qg_prompt_v7_candidate import CANDIDATE_PROMPT  # noqa: E402
from sitewise.project1.qg_v7_prompt_p05_candidate import (  # noqa: E402
    CANDIDATE_C_PROMPT,
)
from sitewise.project1.prompts import PROMPTS  # noqa: E402

import qg_v7_prompt_reliability_experiment as base  # noqa: E402

OUT = base.OUT / 'comparison_abc'
MAX_CALLS = 12
MODEL = base.MODEL
MAX_TOKENS = base.MAX_TOKENS

# `slot` is the artifact directory, not the campaign request number. See the
# CP-01 terminology correction in FINAL_REPORT.md and PROMPT_COMPARISON.md.
CASES = [
    {
        'name': 'low_yield/O02_VALIDATION',
        'root': base.LOW_ROOT, 'slot': 3,
        'assessment': '362eacd4-ff42-4215-b551-e1242535ed7e',
        'objective': 'O02', 'purpose': 'VALIDATION',
        'order': ['A_original', 'B_reliability', 'C_p05_quality'],
    },
    {
        'name': 'low_yield/O02_EXPLORATION',
        'root': base.LOW_ROOT, 'slot': 4,
        'assessment': '362eacd4-ff42-4215-b551-e1242535ed7e',
        'objective': 'O02', 'purpose': 'EXPLORATION',
        'order': ['B_reliability', 'C_p05_quality', 'A_original'],
    },
    {
        'name': 'low_yield/O05_VALIDATION',
        'root': base.LOW_ROOT, 'slot': 7,
        'assessment': '362eacd4-ff42-4215-b551-e1242535ed7e',
        'objective': 'O05', 'purpose': 'VALIDATION',
        'order': ['C_p05_quality', 'A_original', 'B_reliability'],
    },
    {
        'name': 'second_config/O01_VALIDATION',
        'root': base.SECOND_ROOT, 'slot': 1,
        'assessment': '58c02b83-a684-4f15-97c4-415c82169ae0',
        'objective': 'O01', 'purpose': 'VALIDATION',
        'order': ['C_p05_quality', 'B_reliability', 'A_original'],
    },
]

VERSIONS = {
    'A_original': PROMPTS['QG_FIXED_OPTION_COMPACT'],
    'B_reliability': CANDIDATE_PROMPT,
    'C_p05_quality': CANDIDATE_C_PROMPT,
}


def _summaries(records: list[dict]) -> dict:
    by_version = defaultdict(lambda: {
        'calls': 0, 'complete': 0, 'validated': 0, 'rejected': 0,
        'provider_failures': 0, 'finish_reasons': Counter(),
        'durations': [], 'completion_tokens': [], 'reasoning_chars': [],
        'final_json_chars': [],
    })
    for record in records:
        row = by_version[record['version']]
        row['calls'] += 1
        if record.get('outcome') == 'COMPLETE':
            row['complete'] += 1
            validation = record.get('validation') or {}
            if validation.get('status') == 'VALID':
                row['validated'] += 1
            else:
                row['rejected'] += 1
            evidence = record.get('provider_evidence') or {}
            usage = evidence.get('usage') or {}
            finish = evidence.get('finish_reason')
            if finish:
                row['finish_reasons'][finish] += 1
            completion = usage.get('completion_tokens')
            if isinstance(completion, int):
                row['completion_tokens'].append(completion)
            row['reasoning_chars'].append(evidence.get('reasoning_chars') or 0)
            raw = record.get('raw') or {}
            row['final_json_chars'].append(len(str(raw)))
        elif record.get('outcome') == 'FAILED':
            row['provider_failures'] += 1
        if isinstance(record.get('duration_seconds'), (int, float)):
            row['durations'].append(record['duration_seconds'])
    result = {}
    for name, row in by_version.items():
        result[name] = {
            **row,
            'finish_reasons': dict(row['finish_reasons']),
            'average_duration_seconds': round(
                sum(row['durations']) / len(row['durations']), 3
            ) if row['durations'] else None,
            'average_completion_tokens': round(
                sum(row['completion_tokens']) / len(row['completion_tokens']), 1
            ) if row['completion_tokens'] else None,
            'average_reasoning_chars': round(
                sum(row['reasoning_chars']) / len(row['reasoning_chars']), 1
            ) if row['reasoning_chars'] else None,
            'average_final_json_chars': round(
                sum(row['final_json_chars']) / len(row['final_json_chars']), 1
            ) if row['final_json_chars'] else None,
        }
    return result


def run(*, live: bool, out: Path) -> dict:
    if not core_config.tokenharbor_available():
        raise SystemExit('TOKENHARBOR_API_KEY is not configured')
    out.mkdir(parents=True, exist_ok=True)
    engine = base.create_engine(base._database_url())
    adapter = TokenHarbor(
        core_config.settings.tokenharbor_api_key,
        enabled=live, model=MODEL,
        structured_mode=core_config.settings.tokenharbor_structured_mode,
        timeout=core_config.provider_timeout_seconds(),
        max_tokens=MAX_TOKENS,
        identity_exception=core_config.settings.tokenharbor_model_identity_exception)
    records = []
    calls = 0
    for case in CASES:
        actor_id = base._owner(engine, case['assessment'])
        payload = base._load_case(case)
        source = payload['input']
        facts = base._facts(engine, actor_id, case)
        for version_name in case['order']:
            prompt = VERSIONS[version_name]
            messages = base._messages(prompt, source)
            record = {
                'case': case['name'],
                'artifact_directory_slot': case['slot'],
                'objective': case['objective'],
                'purpose': case['purpose'],
                'order_in_case': case['order'].index(version_name) + 1,
                'version': version_name,
                'prompt_version': prompt.version,
                'prompt_sha256': prompt.fingerprint,
                'model': MODEL,
                'max_tokens': MAX_TOKENS,
                'timeout_seconds': core_config.provider_timeout_seconds(),
                'structured_mode': adapter.mode,
                'schema_sha256': base._sha(
                    base.CompactFixedOptionCandidate.model_json_schema()),
                'user_message_sha256': base._sha(messages[-1]['content']),
                'system_message_sha256': base._sha(messages[0]['content']),
                'source_path': payload['source_path'],
                'facts_fingerprint': facts.fingerprint,
            }
            if calls >= MAX_CALLS:
                record['outcome'] = 'BUDGET_CAP_REACHED'
                records.append(record)
                continue
            evidence = out / (
                f"{case['name'].replace('/', '_')}__{version_name}")
            if not live:
                record['outcome'] = 'DRY_RUN_NOT_DISPATCHED'
                records.append(record)
                continue
            calls += 1
            adapter.evidence_path = evidence / 'provider_response.json'
            evidence.mkdir(parents=True, exist_ok=True)
            started = datetime.now(timezone.utc)
            try:
                raw = adapter.complete(
                    messages, base.CompactFixedOptionCandidate)
                execution = dict(adapter.last_execution or {})
                record.update(
                    outcome='COMPLETE', raw=raw,
                    validation=base._validate(raw, facts),
                    execution=execution,
                    provider_evidence=base._provider_evidence(
                        adapter.evidence_path))
            except base.WorkflowHeld as exc:
                record.update(
                    outcome='FAILED', reason=str(exc),
                    execution=dict(adapter.last_execution or {}),
                    provider_evidence=base._provider_evidence(
                        adapter.evidence_path))
            except Exception as exc:  # noqa: BLE001 - keep the run deterministic
                record.update(
                    outcome='FAILED', reason=type(exc).__name__,
                    execution=dict(adapter.last_execution or {}))
            record['duration_seconds'] = round(
                (datetime.now(timezone.utc) - started).total_seconds(), 3)
            records.append(record)
            (evidence / 'result.json').write_text(
                base.json.dumps(record, ensure_ascii=False, indent=2,
                                default=str), encoding='utf-8')
    report = {
        'contract': 'QG-V7-PROMPT-COMPARISON-ABC/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'live': live,
        'provider_calls': calls,
        'maximum_provider_calls': MAX_CALLS,
        'model': MODEL,
        'max_tokens': MAX_TOKENS,
        'order_rotation': {case['name']: case['order'] for case in CASES},
        'versions': {
            name: {'version': prompt.version, 'sha256': prompt.fingerprint}
            for name, prompt in VERSIONS.items()
        },
        'cases': records,
        'summary': _summaries(records),
    }
    (out / 'comparison.json').write_text(
        base.json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding='utf-8')
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--owner-authorized', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.live and not args.owner_authorized:
        raise SystemExit('--live requires --owner-authorized')
    if args.dry_run and args.live:
        raise SystemExit('choose --dry-run or --live')
    report = run(live=args.live, out=OUT)
    print(base.json.dumps({
        'live': report['live'],
        'provider_calls': report['provider_calls'],
        'summary': report['summary'],
        'outcomes': {
            r['case'] + '|' + r['version']: r['outcome']
            for r in report['cases']
        },
        'evidence': str(OUT / 'comparison.json'),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
