"""Probe the CQ publication routes against the live pg18 application.

Read-only by default: GET preview writes nothing. ``--publish`` performs the
POST and is intended for a test-owned assessment only.

Prints redacted, actionable output: status, refusal code, and the report fields
that decide eligibility. No token, cookie or connection string is printed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'tools'))

import e2e_objective_progression as harness  # noqa: E402  (sets the profile first)

OWNER = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
OWNER_EMAIL = 'tabhello1612@gmail.com'


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--assessment', default='43ae0db5-8b2a-4693-9d31-684c86c18611')
    parser.add_argument('--as-owner', action='store_true',
                        help='mint a token for the real owner (read-only preview)')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()

    key = harness.install_test_jwks()
    if args.as_owner:
        token = harness.mint(key, subject=OWNER, email=OWNER_EMAIL)
    else:
        token = harness.mint(key, subject=harness.TEST_OWNER,
                             email=harness.TEST_EMAIL)
    client = harness.client_for(token)

    path = f'/api/v1/cq/publication/{args.assessment}'
    preview = client.get(path)
    print('GET ', path, '->', preview.status_code)
    print(json.dumps(_shape(preview), indent=2)[:2500])

    if args.publish:
        published = client.post(path, json={})
        print('\nPOST', path, '->', published.status_code)
        print(json.dumps(_shape(published), indent=2)[:2500])
    return 0


def _shape(response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {'non_json': response.text[:300]}
    detail = body.get('detail') if isinstance(body, dict) else None
    if detail is not None:
        return {'detail': detail}
    return {k: body.get(k) for k in (
        'state', 'release_id', 'manifest_hash', 'question_count',
        'authorized_count', 'excluded_count', 'already_published',
        'source_class', 'principal', 'production_fielding_authorized',
        'runtime_activated', 'release_state', 'assignments', 'campaign',
        'blockers', 'eligible', 'authorized_question_ids') if k in body}


if __name__ == '__main__':
    raise SystemExit(main())
