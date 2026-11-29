"""Drive the *real* cloud model through the sequential objective route.

What is real here
-----------------
The same application object, routes, service layer, validation, duplicate check,
cardinality rules, attempt ledger, decision path and PostgreSQL 18 database as
``e2e_objective_progression.py`` -- but ``TokenHarbor`` is **not** replaced. Every
pass in this run is an actual provider dispatch, persisted as ``execution_mode =
'LIVE'``.

What is substituted, and why
----------------------------
Authentication only. The profile server on 8093 verifies tokens against the live
Supabase JWKS, so a locally minted token cannot authenticate there. This runner
follows the existing repository pattern (``e2e_cq_publication.py``): a locally
generated ES256 keypair is served through the JWKS client's existing fetch hook,
so signature, algorithm allow-list, ``kid``, issuer, audience and expiry all still
run. The principal is the existing e2e entrepreneur, never the repository owner.

Cost control
------------
The pass count is hard-capped (``--passes``, default 3) and every call is a single
``evaluate`` POST. ``TOKENHARBOR_COST_CEILING_USD`` from the profile still applies
in the adapter. Nothing is retried automatically: a failed pass is reported, not
re-attempted, because each retry is another paid dispatch.

Usage
-----
    backend/.venv/Scripts/python.exe tools/e2e_objective_real_sequential.py
    backend/.venv/Scripts/python.exe tools/e2e_objective_real_sequential.py --passes 2
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND / 'tools'))

import e2e_objective_progression as harness  # noqa: E402  (loads the profile)

EVIDENCE_DIR = ROOT / 'deliverables' / 'bdj_sequential_retest_20261130'
EVIDENCE = EVIDENCE_DIR / 'REAL_SEQUENTIAL.json'


def sanitized(body) -> dict:
    """The response with anything credential-shaped removed.

    The objective routes carry no secrets, but a run log is a file that outlives
    the session, so the filter is applied unconditionally rather than reasoned
    about per field.
    """
    if not isinstance(body, dict):
        return {'raw': str(body)[:400]}
    out = json.loads(json.dumps(body, default=str))
    for key in list(out):
        if any(s in key.lower() for s in ('token', 'secret', 'password', 'key')):
            out[key] = '<redacted>'
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--passes', type=int, default=3,
                        help='hard cap on paid dispatches (default 3)')
    args = parser.parse_args()

    from sitewise.core.config import settings

    if not getattr(settings, 'tokenharbor_enabled', False):
        print('REFUSED: TOKENHARBOR_ENABLED is false in this profile; '
              'a "real" run would silently be a fixture.')
        return 2
    if not (settings.tokenharbor_api_key.get_secret_value()
            if hasattr(settings.tokenharbor_api_key, 'get_secret_value')
            else settings.tokenharbor_api_key):
        print('REFUSED: no provider credential in this profile.')
        return 2

    from sitewise.project1 import artifact_adoption as aa
    from sitewise.project1.prompts import PROMPTS

    # Prove the gate before spending anything: the route refuses anyway, but a
    # refusal discovered after the assessment is built is a wasted run.
    try:
        adoption = aa.require_objective_artifacts_adopted()
    except Exception as exc:  # noqa: BLE001 - reported, never retried
        print(f'REFUSED: objective adoption gate: {type(exc).__name__}: {exc}')
        return 2

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    key = harness.install_test_jwks()
    client = harness.client_for(harness.mint(key, subject=harness.TEST_OWNER,
                                             email=harness.TEST_EMAIL))

    # The consent echo is built from the server's own constants, not from strings
    # chosen here: ``build_consent`` re-derives every term and refuses a request
    # that disagrees with what this release discloses. Granting it on a synthetic
    # TEST ONLY assessment is the documented flow, not a bypass -- without it the
    # route correctly refuses to send declarations to a cloud model.
    from sitewise.project1.ai_processing_consent import CONSENT_VERSION, PROVIDER, PURPOSE
    from sitewise.project1.provider import ENDPOINT, MODEL

    consent = {
        'granted': True,
        'disclosure_version': CONSENT_VERSION,
        'provider': PROVIDER,
        'purpose': PURPOSE,
        'endpoint': ENDPOINT,
        'model': MODEL,
    }

    # Deliberately NOT calling install_provider(): the real TokenHarbor runs.
    world = harness.Scenario(client, {}, ai_processing=consent)
    print(f'assessment   : {world.fixture["assessment_id"]}')
    print(f'revision     : {world.fixture["revision"]}')
    print(f'context      : {world.fixture["context_id"]}')
    print(f'prompt       : {adoption["prompt_version"]} '
          f'{adoption["prompt_sha256"][:16]}...')

    passes = []
    for index in range(1, args.passes + 1):
        before = world.capacity()
        response = world.pass_()
        body = response.json() if response.status_code < 500 else {}
        fresh = [p for p in (body.get('proposals') or []) if p.get('created')]
        record = {
            'pass': index,
            'http_status': response.status_code,
            'outcome': None,
            'capacity_before': before,
            'proposals_returned': len(body.get('proposals') or []),
            'fresh_proposals': fresh,
            'detail': body.get('detail'),
            'response': sanitized(body),
        }

        if response.status_code != 200:
            record['outcome'] = 'REFUSED_OR_FAILED'
            passes.append(record)
            print(f'pass {index}: HTTP {response.status_code} {body.get("detail")}')
            break

        if not fresh:
            record['outcome'] = 'ZERO_PROPOSAL_OR_DUPLICATE_WITHHELD'
            passes.append(record)
            print(f'pass {index}: no new proposal (complete answer)')
            continue

        if len(fresh) > 1:
            record['outcome'] = 'CONTRACT_VIOLATION_MULTIPLE'
            passes.append(record)
            print(f'pass {index}: {len(fresh)} proposals for a one-per-pass ceiling')
            break

        proposal = fresh[0]
        decided = client.post(
            world.endpoint + f'/{proposal["proposal_id"]}/decision',
            json={**world.query, 'decision': 'APPROVED'})
        after = world.capacity()
        record.update({
            'outcome': 'PROPOSED_AND_APPROVED',
            'proposal': proposal,
            'decision_status': decided.status_code,
            'decision': sanitized(decided.json()),
            'capacity_after': after,
        })
        passes.append(record)
        print(f'pass {index}: proposed + approved -> '
              f'{after["fixed"]}+{after["approved"]} = '
              f'{after["fixed"] + after["approved"]} active')

    ledger = world.ledger()
    persisted = harness.proposal_snapshot(harness.TEST_OWNER,
                                          world.fixture['assessment_id'])
    report = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': world.fixture['assessment_id'],
        'revision': world.fixture['revision'],
        'context_id': world.fixture['context_id'],
        'principal': harness.TEST_OWNER,
        'database': harness.PROFILE['M2_DATABASE_URL'].rsplit('/', 1)[-1],
        'prompt_version': adoption['prompt_version'],
        'prompt_sha256': adoption['prompt_sha256'],
        'prompt_fingerprint_registered': PROMPTS[aa.OBJECTIVE_PROMPT_KEY].fingerprint,
        'real': ['provider dispatch (TokenHarbor)', 'PostgreSQL 18',
                 'route', 'validation', 'duplicate check', 'cardinality',
                 'attempt ledger', 'decision path', 'ES256 JWT verification'],
        'substituted': ['Supabase JWKS document (locally generated keypair)'],
        'passes': passes,
        'ledger': ledger,
        'persisted_proposals': persisted,
        'final_capacity': world.capacity(),
    }
    EVIDENCE.write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    print(f'\nevidence: {EVIDENCE}')
    print(f'final capacity: {report["final_capacity"]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
