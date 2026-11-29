"""CP-PE-PERF -- dispatch named prompt versions with phase-level timing.

``run_role_arms.py`` covers two arms per role because that is what the earlier
comparison needed. This covers an arbitrary list of registry keys, because the
performance brief names versions that were never dispatched: objective V5, V6
and V7 exist in ``prompts.py`` and have no execution record anywhere.

Timing uses ``time.perf_counter_ns`` and the adapter's own ``telemetry``, which
already records ``headers_seconds`` and ``body_seconds``. That split is what
distinguishes provider-side generation from body transfer, and it costs nothing
because the production adapter already maintains it.

``headers_seconds`` is **not** time-to-first-token. The adapter sends
``stream: false``, so the provider sends headers only once the response is ready.
It is reported as "response headers received" and nothing more.

Usage:
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_versions.py \
        --role objective --cases obj_all_definite,obj_stage_unsure \
        --keys BDJ_OBJECTIVE_M2V2,BDJ_OBJECTIVE_M2V2_V6,BDJ_OBJECTIVE_M2V2_V7
"""
from __future__ import annotations

import argparse
import io
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend' / 'src'))
sys.path.insert(0, str(ROOT / 'prompt_eval'))
sys.path.insert(0, str(ROOT / 'prompt_eval' / 'scripts'))

import role_cases  # noqa: E402
from run_role_arms import _catalogue, capture_raw, objective_packet, source_packet  # noqa: E402
from sitewise.core.config import settings  # noqa: E402
from sitewise.project1 import bdj_policy  # noqa: E402
from sitewise.project1.bdj import validate_candidates  # noqa: E402
from sitewise.project1.contracts import (  # noqa: E402
    BDJOutput, POLICY_APPROACH_B, POLICY_RULES_V1, digest)
from sitewise.project1.objective_cardinality import plan  # noqa: E402
from sitewise.project1.objective_proposal import (  # noqa: E402
    ObjectiveProposal, validate_objective_proposal)
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.provider import MODEL, TokenHarbor  # noqa: E402

OUT = ROOT / 'deliverables' / 'PROMPT_PERF_20261128' / 'INDIVIDUAL_CLOUD_EXECUTIONS.jsonl'
TIMEOUT = 90.0          # measurement timeout, above the 3.000 s acceptance threshold
TARGET_S = 3.000


def _ms(ns: int) -> float:
    return round(ns / 1e6, 3)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--role', required=True, choices=['source', 'objective'])
    parser.add_argument('--keys', required=True)
    parser.add_argument('--cases', required=True)
    parser.add_argument('--repeat', type=int, default=1)
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    key = settings.tokenharbor_api_key
    if not key.get_secret_value():
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2

    cases = (role_cases.source_cases() if args.role == 'source'
             else role_cases.objective_cases())
    wanted_cases = {c.strip() for c in args.cases.split(',') if c.strip()}
    cases = [c for c in cases if c['id'] in wanted_cases]
    if not cases:
        print('no matching cases')
        return 2

    provider = TokenHarbor(key, enabled=True,
                           structured_mode=settings.tokenharbor_structured_mode,
                           timeout=TIMEOUT, model=MODEL)
    # Content-free timing surface: phases and sizes only. Never prompt text.
    provider.telemetry = {}

    path = pathlib.Path(args.out) if args.out else OUT
    path.parent.mkdir(parents=True, exist_ok=True)

    with io.open(path, 'a', encoding='utf-8', newline='\n') as sink:
        for prompt_key in [k.strip() for k in args.keys.split(',') if k.strip()]:
            if prompt_key not in PROMPTS:
                print(f'{prompt_key}: NOT IN REGISTRY -- skipped, not reconstructed')
                continue
            prompt = PROMPTS[prompt_key]
            # The policy is a property of the artifact, not of the role: V4 is the
            # Approach B prompt and V3 is the RULES_V1 prompt. Deriving it from the
            # key keeps a mislabelled dispatch impossible.
            if args.role != 'source':
                policy = None
            elif 'APPROACH_B' in prompt_key:
                policy = POLICY_APPROACH_B
            else:
                policy = POLICY_RULES_V1
            for case in cases:
                packet = case['packet']
                for rep in range(1, args.repeat + 1):
                    t0 = time.perf_counter_ns()
                    if args.role == 'source':
                        payload, coverage_ids = source_packet(packet, policy)
                        output_type = BDJOutput
                    else:
                        payload = objective_packet(packet, case['existing'])
                        coverage_ids = frozenset()
                        output_type = ObjectiveProposal
                    schema = output_type.model_json_schema()
                    messages = prompt.messages(payload, schema)
                    t_ready = time.perf_counter_ns()

                    box = capture_raw()
                    record = {
                        'probe': 'VERSION', 'role': args.role,
                        'arm': prompt.version, 'test_case_id': case['id'],
                        'intent': case['intent'], 'repeat': rep,
                        'prompt_key': prompt_key, 'prompt_version': prompt.version,
                        'prompt_fingerprint': prompt.fingerprint,
                        'prompt_instruction_chars': len(prompt.instruction),
                        'input_packet_fingerprint': packet['source_fingerprint'],
                        'model_packet_sha256': digest(payload),
                        'requested_model': MODEL, 'returned_model': None,
                        'settings': {'temperature': 0, 'timeout_seconds': TIMEOUT,
                                     'structured_mode': provider.mode,
                                     'max_tokens': settings.tokenharbor_max_tokens,
                                     'attempts': 1, 'retries': 0,
                                     'output_schema': output_type.__name__},
                        'request_sha256': digest({'messages': messages, 'model': MODEL,
                                                  'schema': schema,
                                                  'mode': provider.mode}),
                        'expected': case['expect'],
                        'phase_ms': {'build_and_serialize': _ms(t_ready - t0)},
                    }
                    t_call = time.perf_counter_ns()
                    outcome = 'OK'
                    try:
                        raw = provider.complete(messages, output_type)
                        record['raw_response'] = box.get('content')
                        record['parsed_response'] = raw
                        record['provider_execution'] = provider.last_execution
                        record['identity'] = provider.last_identity
                        record['telemetry'] = dict(provider.telemetry or {})
                    except Exception as exc:  # WorkflowHeld and anything else
                        outcome = f'HELD:{exc}'
                        record['provider_execution'] = provider.last_execution
                        record['telemetry'] = dict(provider.telemetry or {})
                    t_done = time.perf_counter_ns()

                    telemetry = record['telemetry'] or {}
                    headers = telemetry.get('headers_seconds')
                    body = telemetry.get('body_seconds')
                    record['phase_ms'].update({
                        'provider_total': _ms(t_done - t_call),
                        'provider_headers': round(headers * 1000, 3) if isinstance(headers, (int, float)) else None,
                        'provider_body': (round((body - headers) * 1000, 3)
                                          if isinstance(body, (int, float))
                                          and isinstance(headers, (int, float)) else None),
                        'provider_post_body': (round((t_done - t_call) / 1e6 - body * 1000, 3)
                                               if isinstance(body, (int, float)) else None),
                    })

                    # Domain validation is timed separately from provider work.
                    t_val = time.perf_counter_ns()
                    if outcome == 'OK':
                        try:
                            if args.role == 'source':
                                validated = validate_candidates(
                                    raw, packet, set(_catalogue(packet)),
                                    policy=policy, coverage_ids=coverage_ids)
                                record['validation'] = {
                                    'result': 'PASS',
                                    'detail': {'issue_count': len(validated.issues)}}
                            else:
                                # The pass ceiling is re-applied to the output,
                                # exactly as bdj.propose_objectives does: the model
                                # may ignore the request, so the request cannot be
                                # the only enforcement.
                                validated = validate_objective_proposal(
                                    raw, packet,
                                    max_recommendations=plan(0)['propose'])
                                record['validation'] = {
                                    'result': 'PASS',
                                    'detail': {'count': len(validated.recommendations)}}
                        except Exception as exc:
                            record['validation'] = {'result': 'FAIL', 'detail': str(exc)}
                    else:
                        record['validation'] = {'result': 'NOT_REACHED',
                                                'detail': outcome}
                    record['phase_ms']['domain_validate'] = _ms(
                        time.perf_counter_ns() - t_val)
                    record['phase_ms']['total_operation'] = _ms(
                        time.perf_counter_ns() - t0)

                    seconds = record['phase_ms']['provider_total'] / 1000.0
                    record['seconds'] = round(seconds, 6)
                    record['meets_target'] = seconds < TARGET_S
                    record['outcome'] = outcome

                    sink.write(json.dumps(record, ensure_ascii=False) + '\n')
                    sink.flush()
                    usage = (record.get('provider_execution') or {}).get('usage') or {}
                    print(f"{prompt.version:32s} {case['id']:20s} r{rep} "
                          f"{seconds:7.3f}s in={usage.get('prompt_tokens')} "
                          f"out={usage.get('completion_tokens')} "
                          f"{record['validation']['result']:12s} {outcome[:28]}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
