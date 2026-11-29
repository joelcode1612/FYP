"""CP-PE-PERF -- measure the V7 performance candidate against V6.1, paired.

The comparison is paired on purpose. The same two cases, the same ``ConfirmedFacts``
packet, the same emulated 2.1 schema, the same timeout. The only difference is the
instruction text, so the output-token difference is attributable to it and not to
a different question or a different contract.

V6.1's numbers for these cases already exist in
``PROMPT_ROLE_EVAL_20261128/04c_QG_V61_RECORDS.jsonl`` and are not re-run: the
brief says not to repeat paid executions, and a paired comparison needs the
original measurement, not a replacement.

Usage:
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_qg_v7.py
"""
from __future__ import annotations

import io
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'prompt_eval'))
sys.path.insert(0, str(ROOT / 'prompt_eval' / 'scripts'))

import fixtures  # noqa: E402
from contracts_v6 import FixedOptionCandidateV6  # noqa: E402
from run_cloud_arms import (  # noqa: E402
    CONTRACT_BASIS, POPULATION_BASIS, TIMEOUT_SECONDS, capture_raw, qg_input,
    validate_v6)
from sitewise.core.config import settings  # noqa: E402
from sitewise.project1.contracts import digest  # noqa: E402
from sitewise.project1.prompts import Prompt  # noqa: E402
from sitewise.project1.qg_contract import ConfirmedFacts  # noqa: E402
from sitewise.project1.provider import MODEL, TokenHarbor  # noqa: E402

ARTIFACT = (ROOT / 'deliverables' / 'PROMPT_PERF_20261128'
            / 'OPTIMIZED_PROMPT_ARTIFACTS' / 'QG_FIXED_OPTION_V7_PERF_instruction.txt')
OUT = (ROOT / 'deliverables' / 'PROMPT_PERF_20261128'
       / 'INDIVIDUAL_CLOUD_EXECUTIONS.jsonl')
ROLE = 'Draft an unfieldable fixed-option research question for owner review.'
CASES = ('qg_complete_offer', 'qg_ambiguous_measurement')
REPEAT = 2
TARGET_S = 3.000


def main() -> int:
    key = settings.tokenharbor_api_key
    if not key.get_secret_value():
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2

    instruction = ARTIFACT.read_text(encoding='utf-8').rstrip('\n')
    prompt = Prompt(version='QG-FIXED-OPTION-7-PERF-CAND', role=ROLE,
                    instruction=instruction)

    provider = TokenHarbor(key, enabled=True,
                           structured_mode=settings.tokenharbor_structured_mode,
                           timeout=TIMEOUT_SECONDS, model=MODEL)
    provider.telemetry = {}

    cases = [c for c in fixtures.qg_cases() if c['id'] in CASES]
    if len(cases) != len(CASES):
        print(f'expected {len(CASES)} cases, found {len(cases)}')
        return 2

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with io.open(OUT, 'a', encoding='utf-8', newline='\n') as sink:
        for case in cases:
            facts = ConfirmedFacts.model_validate(case['facts'])
            payload = qg_input(facts)
            schema = FixedOptionCandidateV6.model_json_schema()
            messages = prompt.messages(payload, schema)
            for rep in range(1, REPEAT + 1):
                box = capture_raw()
                t0 = time.perf_counter_ns()
                record = {
                    'probe': 'VERSION', 'role': 'qg',
                    'arm': prompt.version, 'test_case_id': case['id'],
                    'repeat': rep, 'prompt_key': 'QG_FIXED_OPTION',
                    'prompt_version': prompt.version,
                    'prompt_fingerprint': prompt.fingerprint,
                    'prompt_instruction_chars': len(prompt.instruction),
                    'input_packet_fingerprint': facts.fingerprint,
                    'input_packet': payload,
                    'requested_model': MODEL, 'returned_model': None,
                    'settings': {'temperature': 0, 'timeout_seconds': TIMEOUT_SECONDS,
                                 'structured_mode': provider.mode,
                                 'max_tokens': settings.tokenharbor_max_tokens,
                                 'attempts': 1, 'retries': 0,
                                 'population_basis': POPULATION_BASIS,
                                 'output_schema': 'FixedOptionCandidateV6',
                                 'contract_basis': CONTRACT_BASIS['v61']},
                    'request_sha256': digest({'messages': messages, 'model': MODEL,
                                              'schema': schema,
                                              'mode': provider.mode}),
                }
                t_call = time.perf_counter_ns()
                outcome = 'OK'
                try:
                    raw = provider.complete(messages, FixedOptionCandidateV6)
                    record['raw_response'] = box.get('content')
                    record['parsed_response'] = raw
                    record['provider_execution'] = provider.last_execution
                    record['identity'] = provider.last_identity
                except Exception as exc:
                    outcome = f'HELD:{exc}'
                    record['provider_execution'] = provider.last_execution
                t_done = time.perf_counter_ns()
                record['telemetry'] = dict(provider.telemetry or {})

                t_val = time.perf_counter_ns()
                if outcome == 'OK':
                    try:
                        detail = validate_v6(raw, facts)
                        record['validation'] = {'result': 'PASS', 'detail': detail}
                    except Exception as exc:
                        record['validation'] = {'result': 'FAIL', 'detail': str(exc)}
                else:
                    record['validation'] = {'result': 'NOT_REACHED', 'detail': outcome}

                headers = (record['telemetry'] or {}).get('headers_seconds')
                seconds = (t_done - t_call) / 1e9
                record['phase_ms'] = {
                    'provider_total': round(seconds * 1000, 3),
                    'provider_headers': round(headers * 1000, 3)
                    if isinstance(headers, (int, float)) else None,
                    'domain_validate': round((time.perf_counter_ns() - t_val) / 1e6, 3),
                    'total_operation': round((time.perf_counter_ns() - t0) / 1e6, 3),
                }
                record['seconds'] = round(seconds, 6)
                record['meets_target'] = seconds < TARGET_S
                record['outcome'] = outcome

                sink.write(json.dumps(record, ensure_ascii=False) + '\n')
                sink.flush()
                usage = (record.get('provider_execution') or {}).get('usage') or {}
                print(f"{case['id']:26s} r{rep} {seconds:7.3f}s "
                      f"in={usage.get('prompt_tokens')} out={usage.get('completion_tokens')} "
                      f"{record['validation']['result']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
