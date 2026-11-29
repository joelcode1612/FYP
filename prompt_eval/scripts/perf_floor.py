"""CP-PE-PERF -- the floor: what a near-empty request costs, and how often it fails.

P0 established two things that decide the whole assignment:

1. A 33-prompt-token / 29-completion-token request took 3.87 s.
2. Identical requests returned 400 and 200 nondeterministically, six times running.

(1) means the 3.000 s target may be unreachable regardless of prompt wording.
(2) means an "invalid request" 400 from this gateway is not evidence of a bad
request, and any evaluation that counts a 400 as a prompt defect is wrong.

This script measures both properly: up to ``--attempts`` calls per configuration,
every attempt recorded including failures, stopping at ``--successes`` successes.
It never retries *within* an attempt; a retry here is a new numbered attempt and
is recorded as such, so the failure rate stays visible.

Configurations differ only in ``response_format``, so the difference is the
structured-output cost and nothing else.

Usage:
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_floor.py --attempts 10 --successes 6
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

import httpx  # noqa: E402

from sitewise.core.config import settings  # noqa: E402
from sitewise.project1.provider import ENDPOINT, MODEL  # noqa: E402

OUT = ROOT / 'deliverables' / 'PROMPT_PERF_20261128' / 'INDIVIDUAL_CLOUD_EXECUTIONS.jsonl'
TIMEOUT = 90.0
TARGET_S = 3.000
PROMPT = 'Say hello.'

ACK_SCHEMA = {'type': 'object', 'properties': {'ok': {'type': 'boolean'}},
              'required': ['ok'], 'additionalProperties': False}


def _formats() -> dict:
    return {
        'plain': None,
        'json_object': {'type': 'json_object'},
        'json_schema': {'type': 'json_schema',
                        'json_schema': {'name': 'Ack', 'strict': True,
                                        'schema': ACK_SCHEMA}},
    }


def _call(key: str, fmt) -> dict:
    body = {'model': MODEL,
            'messages': [{'role': 'user', 'content': PROMPT}],
            'temperature': 0, 'max_tokens': 4000, 'stream': False}
    if fmt is not None:
        body['response_format'] = fmt
    raw = json.dumps(body).encode()
    record = {'probe': 'FLOOR', 'client': 'DIAGNOSTIC_RAW', 'requested_model': MODEL,
              'request_bytes': len(raw), 'max_tokens': 4000,
              'response_format': (fmt or {}).get('type', 'ABSENT')}
    t0 = time.perf_counter_ns()
    try:
        with httpx.Client(timeout=httpx.Timeout(TIMEOUT, connect=5.0),
                          follow_redirects=False) as client:
            with client.stream('POST', ENDPOINT, headers={
                    'Authorization': 'Bearer ' + key,
                    'Cache-Control': 'no-store', 'Content-Type': 'application/json',
                    'Accept-Encoding': 'identity'}, json=body) as response:
                t_headers = time.perf_counter_ns()
                chunks = bytearray()
                for chunk in response.iter_bytes():
                    chunks.extend(chunk)
                t_body = time.perf_counter_ns()
                record['http_status'] = response.status_code
        record['headers_ns'] = t_headers - t0
        record['body_ns'] = t_body - t_headers
        record['complete_ns'] = t_body - t0
        if record['http_status'] == 200:
            envelope = json.loads(bytes(chunks).decode('utf-8'))
            record['returned_model'] = envelope.get('model')
            record['identity_exact'] = envelope.get('model') == MODEL
            usage = envelope.get('usage') or {}
            record['usage'] = {k: usage.get(k) for k in
                               ('prompt_tokens', 'completion_tokens', 'total_tokens')}
            choice = (envelope.get('choices') or [{}])[0]
            record['finish_reason'] = choice.get('finish_reason')
            message = choice.get('message') or {}
            record['has_reasoning_content'] = bool(message.get('reasoning_content'))
            record['content_chars'] = len(message.get('content') or '')
            record['outcome'] = 'OK'
        else:
            # Error *class* only. The body may echo request content, so only the
            # provider's own error code is kept, never its message.
            try:
                err = json.loads(bytes(chunks).decode('utf-8')).get('error') or {}
                record['error_code'] = err.get('code')
            except ValueError:
                record['error_code'] = None
            record['outcome'] = f'HTTP_{record["http_status"]}'
    except httpx.HTTPError as exc:
        record['outcome'] = 'TRANSPORT_ERROR'
        record['error_class'] = type(exc).__name__
        record['complete_ns'] = time.perf_counter_ns() - t0
    record['seconds'] = round(record['complete_ns'] / 1e9, 6)
    record['meets_target'] = record['seconds'] < TARGET_S
    return record


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--attempts', type=int, default=10)
    parser.add_argument('--successes', type=int, default=6)
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    key = settings.tokenharbor_api_key.get_secret_value()
    if not key:
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2

    path = pathlib.Path(args.out) if args.out else OUT
    path.parent.mkdir(parents=True, exist_ok=True)

    all_records: list[dict] = []
    with io.open(path, 'a', encoding='utf-8', newline='\n') as sink:
        for name, fmt in _formats().items():
            ok = 0
            made = 0
            for attempt in range(1, args.attempts + 1):
                if ok >= args.successes:
                    break
                record = _call(key, fmt)
                made = attempt
                record.update(case_id=f'floor_{name}_a{attempt}', format_under_test=name,
                              attempt_no=attempt)
                sink.write(json.dumps(record, ensure_ascii=False) + '\n')
                sink.flush()
                all_records.append(record)
                ok += record['outcome'] == 'OK'
                print(f"{name:12s} a{attempt:<2d} {record['seconds']:7.3f}s "
                      f"{record['outcome']:8s} "
                      f"in={(record.get('usage') or {}).get('prompt_tokens')} "
                      f"out={(record.get('usage') or {}).get('completion_tokens')} "
                      f"reasoning={record.get('has_reasoning_content')}")
            print(f'  -> {name}: {ok} success in {made} attempts')

    for name in _formats():
        rows = [r for r in all_records if r['format_under_test'] == name]
        good = [r for r in rows if r['outcome'] == 'OK']
        if good:
            d = sorted(r['seconds'] for r in good)
            print(f'{name:12s} success={len(good)}/{len(rows)} '
                  f'min={d[0]:.3f} median={d[len(d) // 2]:.3f} max={d[-1]:.3f} '
                  f'under3s={sum(1 for x in d if x < TARGET_S)}/{len(d)}')
        else:
            print(f'{name:12s} success=0/{len(rows)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
