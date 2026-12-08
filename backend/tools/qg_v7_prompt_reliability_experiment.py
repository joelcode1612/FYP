"""Controlled A/B cloud experiment for the isolated QG V7 reliability prompt.

The script is read-only with respect to the assessment database. It replays
previously consented, rendered QG inputs from campaign evidence through the
governed ``TokenHarbor`` adapter and records genuine provider outputs. It never
calls ``qg_v7_store.persist``, never changes a question decision, never publishes
a questionnaire and never mutates ``PROMPTS`` globally.

Usage::

    .venv/Scripts/python.exe tools/qg_v7_prompt_reliability_experiment.py --dry-run
    .venv/Scripts/python.exe tools/qg_v7_prompt_reliability_experiment.py \
        --live --owner-authorized

The live run is capped at 12 provider calls. Both arms use the same provider,
model, temperature, max_tokens, structured mode, output schema and captured
business input; only the system instruction differs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'backend' / 'tools'))

from sitewise.core import config as core_config  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.provider import TokenHarbor  # noqa: E402
from sitewise.project1.qg_fixed_options import (  # noqa: E402
    CompactFixedOptionCandidate, validate_fixed_candidate,
)
from sitewise.project1.qg_prompt_v7_candidate import (  # noqa: E402
    CANDIDATE_PROMPT, CANDIDATE_VERSION,
)
from sitewise.services.legacy_qg_generation import prepare_requests  # noqa: E402
from sitewise.project1.qg_v7_input import build_input  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

PROMPT_KEY = 'QG_FIXED_OPTION_COMPACT'
ORIGINAL_PROMPT = PROMPTS[PROMPT_KEY]
LOW_ROOT = (ROOT / 'backend' / 'var' / 'legacy_qg_individual'
            / '362eacd4-ff42-4215-b551-e1242535ed7e'
            / 'e85e3a1d-611b-453a-98db-3cfa3800c0aa')
SECOND_ROOT = (ROOT / 'backend' / 'var' / 'legacy_qg_individual'
               / '58c02b83-a684-4f15-97c4-415c82169ae0'
               / '2528d001-d926-4d0c-8bb2-c7f177ee4d0b')
OUT = (ROOT / 'backend' / 'reports' / 'qg_v7_prompt_reliability_20261207')
MAX_CALLS = 12
MODEL = 'deepseek-v4.1-flash-1017'
MAX_TOKENS = 4000

CASES = [
    # `slot` below is the ARTIFACT DIRECTORY, not the campaign request number.
    # Because campaign request 6 was held before dispatch, artifact directory
    # 6 = request 7 (O04), directory 7 = request 8 (O05), directory 8 = request 9.
    # primary business configuration, including the three original `length`
    # failures and one original successful call as a paired control
    {'name': 'low_yield/O02_VALIDATION', 'root': LOW_ROOT, 'slot': 3,
     'assessment': '362eacd4-ff42-4215-b551-e1242535ed7e',
     'objective': 'O02', 'purpose': 'VALIDATION'},
    {'name': 'low_yield/O02_EXPLORATION', 'root': LOW_ROOT, 'slot': 4,
     'assessment': '362eacd4-ff42-4215-b551-e1242535ed7e',
     'objective': 'O02', 'purpose': 'EXPLORATION'},
    {'name': 'low_yield/O03_EXPLORATION', 'root': LOW_ROOT, 'slot': 5,
     'assessment': '362eacd4-ff42-4215-b551-e1242535ed7e',
     'objective': 'O03', 'purpose': 'EXPLORATION'},
    {'name': 'low_yield/O05_VALIDATION', 'root': LOW_ROOT, 'slot': 7,
     'assessment': '362eacd4-ff42-4215-b551-e1242535ed7e',
     'objective': 'O05', 'purpose': 'VALIDATION'},
    # second representative business configuration
    {'name': 'second_config/O01_VALIDATION', 'root': SECOND_ROOT, 'slot': 1,
     'assessment': '58c02b83-a684-4f15-97c4-415c82169ae0',
     'objective': 'O01', 'purpose': 'VALIDATION'},
    {'name': 'second_config/O06_EXPLORATION', 'root': SECOND_ROOT, 'slot': 5,
     'assessment': '58c02b83-a684-4f15-97c4-415c82169ae0',
     'objective': 'O06', 'purpose': 'EXPLORATION'},
]

VERSIONS = {
    'A_original': ORIGINAL_PROMPT,
    'B_candidate': CANDIDATE_PROMPT,
}


def _database_url() -> str:
    for line in (ROOT / 'backend' / '.env').read_text(encoding='utf-8').splitlines():
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def _owner(engine, assessment_id: str) -> str:
    with engine.connect() as conn:
        return str(conn.exec_driver_sql(
            'SELECT owner_user_id FROM public.m2_assessments WHERE id=%s',
            (assessment_id,)).scalar_one())


def _facts(engine, actor_id: str, case: dict):
    """Read-only reconstruction of the validated facts projection."""
    requests, held = prepare_requests(
        engine, actor_id=actor_id, assessment_id=case['assessment'],
        objective_ids=[case['objective']], quantity=1,
        request_purposes={case['objective']: [case['purpose']]})
    if not requests:
        raise WorkflowHeld((held or [{}])[0].get('reason', 'QG_NO_REQUEST'))
    return requests[0][0].facts


def _load_case(case: dict) -> dict:
    path = case['root'] / str(case['slot']) / 'request.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    return {'input': data['input'], 'source_path': str(path)}


def _messages(prompt, source: dict) -> list[dict]:
    return prompt.messages(source, CompactFixedOptionCandidate.model_json_schema())


def _sha(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     default=str).encode()).hexdigest()


def _validate(raw: dict, facts) -> dict:
    try:
        candidate = validate_fixed_candidate(
            raw, facts,
            supported_formats=frozenset({'SINGLE_CHOICE', 'BINARY_CHOICE',
                                         'ORDERED_SCALE', 'NUMERIC_RANGE_OPTIONS',
                                         'MULTIPLE_CHOICE'}),
            approved_population=None, period_required=False,
            population_basis='PROPOSED_NOT_CONFIRMED')
        return {'status': 'VALID', 'decision': candidate.decision}
    except WorkflowHeld as exc:
        return {'status': 'REJECTED', 'code': str(exc)}
    except Exception as exc:  # noqa: BLE001 - report unexpected local failures
        return {'status': 'REJECTED', 'code': type(exc).__name__}


def _provider_evidence(path: Path) -> dict:
    if not path.exists():
        return {}
    envelope = json.loads(path.read_text(encoding='utf-8'))
    choice = (envelope.get('choices') or [{}])[0]
    message = choice.get('message') or {}
    return {
        'provider_model': envelope.get('model'),
        'finish_reason': choice.get('finish_reason'),
        'content_chars': len(message.get('content') or ''),
        'reasoning_chars': len(message.get('reasoning_content') or ''),
        'usage': envelope.get('usage') or {},
    }


def run(*, live: bool, out: Path) -> dict:
    if not core_config.tokenharbor_available():
        raise SystemExit('TOKENHARBOR_API_KEY is not configured')
    out.mkdir(parents=True, exist_ok=True)
    engine = create_engine(_database_url(), future=True)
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
        actor_id = _owner(engine, case['assessment'])
        payload = _load_case(case)
        source = payload['input']
        facts = _facts(engine, actor_id, case)
        for version_name, prompt in VERSIONS.items():
            messages = _messages(prompt, source)
            record = {
                'case': case['name'], 'version': version_name,
                'prompt_version': prompt.version, 'prompt_sha256': prompt.fingerprint,
                'model': MODEL, 'max_tokens': MAX_TOKENS,
                'timeout_seconds': core_config.provider_timeout_seconds(),
                'structured_mode': adapter.mode,
                'schema_sha256': _sha(CompactFixedOptionCandidate.model_json_schema()),
                'user_message_sha256': _sha(messages[-1]['content']),
                'system_message_sha256': _sha(messages[0]['content']),
                'source_path': payload['source_path'],
            }
            if calls >= MAX_CALLS:
                record['outcome'] = 'BUDGET_CAP_REACHED'
                records.append(record)
                continue
            evidence = out / f"{case['name'].replace('/', '_')}__{version_name}"
            if not live:
                record['outcome'] = 'DRY_RUN_NOT_DISPATCHED'
                records.append(record)
                continue
            calls += 1
            adapter.evidence_path = evidence / 'provider_response.json'
            evidence.mkdir(parents=True, exist_ok=True)
            started = datetime.now(timezone.utc)
            try:
                raw = adapter.complete(messages, CompactFixedOptionCandidate)
                execution = dict(adapter.last_execution or {})
                record.update(outcome='COMPLETE', raw=raw,
                              validation=_validate(raw, facts),
                              execution=execution,
                              provider_evidence=_provider_evidence(adapter.evidence_path))
            except WorkflowHeld as exc:
                record.update(outcome='FAILED', reason=str(exc),
                              execution=dict(adapter.last_execution or {}),
                              provider_evidence=_provider_evidence(adapter.evidence_path))
            except Exception as exc:  # noqa: BLE001 - keep the experiment deterministic
                record.update(outcome='FAILED', reason=type(exc).__name__,
                              execution=dict(adapter.last_execution or {}))
            record['duration_seconds'] = round(
                (datetime.now(timezone.utc) - started).total_seconds(), 3)
            records.append(record)
            (evidence / 'result.json').write_text(
                json.dumps(record, ensure_ascii=False, indent=2, default=str),
                encoding='utf-8')
    report = {
        'contract': 'QG-V7-PROMPT-RELIABILITY-AB/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'live': live, 'provider_calls': calls, 'maximum_provider_calls': MAX_CALLS,
        'model': MODEL, 'max_tokens': MAX_TOKENS,
        'original_prompt': {'version': ORIGINAL_PROMPT.version,
                            'sha256': ORIGINAL_PROMPT.fingerprint},
        'candidate_prompt': {'version': CANDIDATE_VERSION,
                             'sha256': CANDIDATE_PROMPT.fingerprint},
        'cases': records,
    }
    (out / 'experiment.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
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
    print(json.dumps({
        'live': report['live'], 'provider_calls': report['provider_calls'],
        'outcomes': {r['case'] + '|' + r['version']: r['outcome'] for r in report['cases']},
        'evidence': str(OUT / 'experiment.json'),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
