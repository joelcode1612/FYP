"""CP-PE-PERF -- probe what the provider costs before optimising any prompt.

Three questions have to be answered before a single prompt is rewritten, because
the answer decides whether rewriting is worth anything at all:

``P0``  What does a request cost when there is almost nothing in it? This is the
        floor: DNS, TLS, gateway queueing, one tiny prefill, sixteen tokens out.
        If the floor is above 3.000 s, no prompt can reach the target.
``P1``  What does input size cost, holding output at sixteen tokens? Separates
        prefill from decode.
``P2``  What does output size cost, holding input fixed? Decode dominates long
        structured answers, and it is the one factor a prompt controls directly.
``P3``  What does ``response_format: json_schema`` itself cost? The production
        adapter hardcodes it, so if the schema costs a second there is a
        configuration finding rather than a prompt finding.

These probes use a raw httpx client rather than ``TokenHarbor`` for one reason:
the adapter fixes ``response_format`` to the configured mode, and P3 exists to
vary it. Everything else that matters is held identical -- endpoint, model,
temperature 0, ``Accept-Encoding: identity``, no retries. Every record says
``client: DIAGNOSTIC_RAW`` so no reader mistakes a probe for a production-adapter
measurement.

Timing is ``time.perf_counter_ns``. Nothing is estimated. Nothing is retried.

Usage (repository root):
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_probe.py --probe P0 --repeat 5
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_probe.py --probe P1
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_probe.py --probe P2
    backend/.venv/Scripts/python.exe prompt_eval/scripts/perf_probe.py --probe P3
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
TIMEOUT = 90.0          # measurement timeout, deliberately above the 3.000 s target
TARGET_S = 3.000

TINY_SCHEMA = {
    'type': 'object',
    'properties': {'ok': {'type': 'boolean'}},
    'required': ['ok'],
    'additionalProperties': False,
}

COUNT_SCHEMA = {
    'type': 'object',
    'properties': {'numbers': {'type': 'array', 'items': {'type': 'integer'}}},
    'required': ['numbers'],
    'additionalProperties': False,
}

PAD_UNIT = ('The entrepreneur sells packaged beverages in a neighbourhood shop. '
            'Reference period is the last full month. ')


def _ack() -> dict:
    """The smallest schema that works. ``json_object`` is not used: the provider
    rejects it 10/10 (``perf_floor.py``), so a probe built on it measures the
    error path rather than the floor."""
    return {'type': 'json_schema',
            'json_schema': {'name': 'Ack', 'strict': True, 'schema': TINY_SCHEMA}}


def _pad(chars: int) -> str:
    if chars <= 0:
        return ''
    reps = (chars // len(PAD_UNIT)) + 1
    return (PAD_UNIT * reps)[:chars]


def _payload(messages, *, max_tokens: int, response_format) -> dict:
    body = {'model': MODEL, 'messages': messages, 'temperature': 0,
            'max_tokens': max_tokens, 'stream': False}
    if response_format is not None:
        body['response_format'] = response_format
    return body


def _dispatch(key: str, payload: dict) -> dict:
    """One POST, timed with a monotonic high-resolution clock. No retry, ever."""
    body = json.dumps(payload).encode()
    record = {'client': 'DIAGNOSTIC_RAW', 'requested_model': MODEL,
              'request_bytes': len(body),
              'max_tokens': payload.get('max_tokens'),
              'response_format': (payload.get('response_format') or {}).get('type', 'ABSENT')}
    t0 = time.perf_counter_ns()
    try:
        with httpx.Client(timeout=httpx.Timeout(TIMEOUT, connect=min(5.0, TIMEOUT)),
                          follow_redirects=False) as client:
            with client.stream('POST', ENDPOINT, headers={
                    'Authorization': 'Bearer ' + key,
                    'Cache-Control': 'no-store', 'Content-Type': 'application/json',
                    'Accept-Encoding': 'identity'}, json=payload) as response:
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
            record['finish_reason'] = (envelope.get('choices') or [{}])[0].get('finish_reason')
            content = ((envelope.get('choices') or [{}])[0].get('message') or {}).get('content')
            record['content_chars'] = len(content) if isinstance(content, str) else None
            record['content_is_json'] = _is_json(content)
        record['outcome'] = 'OK' if record['http_status'] == 200 else 'HTTP_REJECTED'
    except httpx.HTTPError as exc:
        record['outcome'] = 'TRANSPORT_ERROR'
        record['error_class'] = type(exc).__name__
        record['complete_ns'] = time.perf_counter_ns() - t0
    record['seconds'] = round(record['complete_ns'] / 1e9, 6)
    record['meets_target'] = record['seconds'] < TARGET_S
    return record


def _is_json(text) -> bool:
    if not isinstance(text, str):
        return False
    try:
        json.loads(text)
        return True
    except ValueError:
        return False


def probe_p0(key: str, repeat: int) -> list[dict]:
    """Floor: the smallest request the endpoint will accept and answer."""
    messages = [{'role': 'user', 'content': 'Reply with {"ok": true} and nothing else.'}]
    payload = _payload(messages, max_tokens=16,
                       response_format=_ack())
    return [dict(probe='P0', case_id=f'p0_floor_r{i + 1}',
                 **_dispatch(key, payload)) for i in range(repeat)]


def probe_p1(key: str, repeat: int) -> list[dict]:
    """Prefill cost: input size varies, output stays at sixteen tokens."""
    out = []
    for chars in (1_000, 5_000, 15_000, 30_000, 45_000):
        messages = [{'role': 'system', 'content': _pad(chars)},
                    {'role': 'user', 'content': 'Reply with {"ok": true} and nothing else.'}]
        payload = _payload(messages, max_tokens=16,
                           response_format=_ack())
        for i in range(repeat):
            out.append(dict(probe='P1', case_id=f'p1_in{chars}_r{i + 1}',
                            input_chars=chars, **_dispatch(key, payload)))
    return out


def probe_p2(key: str, repeat: int) -> list[dict]:
    """Decode cost: output size varies, input stays tiny."""
    out = []
    for count, budget in ((50, 400), (200, 900), (600, 2000), (1500, 4000)):
        messages = [{'role': 'user', 'content':
                     f'Return a JSON object whose "numbers" array contains the '
                     f'integers 1 to {count} in order. Nothing else.'}]
        payload = _payload(messages, max_tokens=budget,
                           response_format={'type': 'json_schema',
                                            'json_schema': {'name': 'Counts',
                                                            'strict': True,
                                                            'schema': COUNT_SCHEMA}})
        for i in range(repeat):
            out.append(dict(probe='P2', case_id=f'p2_out{count}_r{i + 1}',
                            requested_count=count, **_dispatch(key, payload)))
    return out


def probe_p3(key: str, repeat: int) -> list[dict]:
    """Structured-output cost: identical prompt, three response_format settings."""
    messages = [{'role': 'user', 'content': 'Reply with {"ok": true} and nothing else.'}]
    modes = {
        'json_schema': {'type': 'json_schema',
                        'json_schema': {'name': 'Ack', 'strict': True, 'schema': TINY_SCHEMA}},
        'json_object': {'type': 'json_object'},
        'absent': None,
    }
    out = []
    for name, fmt in modes.items():
        payload = _payload(messages, max_tokens=16, response_format=fmt)
        for i in range(repeat):
            out.append(dict(probe='P3', case_id=f'p3_{name}_r{i + 1}',
                            format_under_test=name, **_dispatch(key, payload)))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', required=True, choices=['P0', 'P1', 'P2', 'P3'])
    parser.add_argument('--repeat', type=int, default=2)
    parser.add_argument('--out', default='')
    args = parser.parse_args()

    key = settings.tokenharbor_api_key.get_secret_value()
    if not key:
        print('TOKENHARBOR_API_KEY is not configured; nothing dispatched.')
        return 2

    table = {'P0': probe_p0, 'P1': probe_p1, 'P2': probe_p2, 'P3': probe_p3}
    records = table[args.probe](key, args.repeat)

    path = pathlib.Path(args.out) if args.out else OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    with io.open(path, 'a', encoding='utf-8', newline='\n') as sink:
        for record in records:
            sink.write(json.dumps(record, ensure_ascii=False) + '\n')

    for r in records:
        print(f"{r['probe']} {r['case_id']:22s} {r['seconds']:7.3f}s "
              f"headers={r.get('headers_ns', 0) / 1e9:6.3f} body={r.get('body_ns', 0) / 1e9:5.3f} "
              f"in={r.get('usage', {}).get('prompt_tokens')} "
              f"out={r.get('usage', {}).get('completion_tokens')} "
              f"{r['outcome']} target={'PASS' if r['meets_target'] else 'FAIL'}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
