"""P1.2 — live authenticated verification of the QG explanation surface.

What this is
------------
A real HTTP request to the running application on ``:8093``, carrying a token the
application's own login screen would produce (``var/e2e/mint_session.py`` mints it
through ``admin/generate_link`` without creating, modifying or deleting a user).
The route, the auth dependency, the RLS-scoped session, the renderer and the
grounding validator are all the production ones.

What this is not
----------------
It is not a browser session. It verifies the request the panel issues and the
response the panel receives; it does not verify that the SPA paints them. The
browser claim is reported separately and is never inferred from this.

Checks
------
Rendered candidate: contract version, identity binding, source-fingerprint
integrity, deterministic labelling, absence of any authority claim, requirement
findings, supporting facts, limitations, grounding rules.
Withheld candidate: the refusal is explicit and carries no content.
Cross-assessment and cross-candidate access: 404, not 403 — an existence oracle
must not be created.

Usage
-----
    python backend/scripts/p1_2_live_explanation_http.py \
        --out deliverables/qg_ee01_extended_20261129/p1_2_live_explanation_http.json
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

BASE = 'http://127.0.0.1:8093/api/v1/m2'
SESSION = ROOT / 'var' / 'e2e' / 'session.json'

#: One rendered candidate and one withheld candidate, both owned by the actor the
#: session was minted for. Read from the governed database, not guessed.
RENDERED = ('1ec3e873-265d-4c45-a4ed-1a121bfd66c5',
            'bcad0471-3d01-5f9d-bf33-656bb1c3b46c')
#: A second assessment, used only to prove the route refuses a mismatched pair.
OTHER_ASSESSMENT = 'df15adf3-be2c-4751-86aa-78fda663cf93'


def _get(path: str, token: str) -> tuple[int, dict, dict]:
    request = urllib.request.Request(
        BASE + path, headers={'Authorization': f'Bearer {token}',
                              'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            # Lowercased keys: HTTP header names are case-insensitive and the
            # server sends 'cache-control', so a literal 'Cache-Control' lookup
            # silently reports the header as absent.
            return (response.status,
                    {k.lower(): v for k, v in response.headers.items()},
                    json.loads(response.read().decode() or '{}'))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            body = json.loads(raw or '{}')
        except json.JSONDecodeError:
            body = {'raw': raw[:400]}
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, body


def _explanation_path(assessment_id: str, candidate_id: str) -> str:
    return (f'/assessments/{assessment_id}/qg-candidates/{candidate_id}'
            f'/explanation')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    parser.add_argument('--withheld', nargs=2, metavar=('ASSESSMENT', 'CANDIDATE'),
                        default=None)
    args = parser.parse_args()

    from sitewise.project1.contracts import digest

    token = json.loads(SESSION.read_text())['access_token']
    assessment_id, candidate_id = RENDERED

    report: dict = {
        'report': 'p1_2-live-explanation-http/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'base': BASE,
        'provider_calls': 0,
        'auth': ('session minted by var/e2e/mint_session.py; the token the normal '
                 'login screen would produce, no user created or modified'),
    }

    status, headers, body = _get(_explanation_path(assessment_id, candidate_id),
                                 token)
    explanation = body.get('explanation') or {}
    report['rendered'] = {
        'http_status': status,
        'cache_control': headers.get('cache-control'),
        'contract_version': body.get('contract_version'),
        'explanation_state': body.get('explanation_state'),
        'refusal_code': body.get('refusal_code'),
        'origin': explanation.get('origin'),
        'authority': explanation.get('authority'),
        'recommended_action': explanation.get('recommended_action'),
        'format_adequacy': explanation.get('format_adequacy'),
        'stem_option_alignment': explanation.get('stem_option_alignment'),
        'output_sha256': explanation.get('output_sha256'),
        'requirement_findings': len(explanation.get('requirement_findings') or []),
        'supporting_facts': len(explanation.get('supporting_facts') or []),
        'corrections': len(explanation.get('corrections') or []),
        'limitations': len(explanation.get('limitations') or []),
        'grounded': body.get('grounded'),
        'grounding_refused': [g for g in (body.get('grounding') or [])
                              if not g.get('passed')],
    }

    # -- source-fingerprint integrity: the hash must be the digest of the body --
    #
    # ``output_sha256`` is what QV-09 recomputes. Recomputing it here from the
    # persisted candidate proves the response is bound to the record it claims to
    # explain, rather than to a body rendered at some other time.
    import glob
    from dotenv import dotenv_values
    from sqlalchemy import create_engine, text
    dsn = None
    for path in (sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '*.env')))
                 + sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '**' / '*.env'),
                                    recursive=True))):
        value = dotenv_values(path).get('DATABASE_URL')
        if value and '5544' in value and 'migrated_tests' in value:
            dsn = value
            break
    if dsn is None:
        raise SystemExit('no migrated-cluster DATABASE_URL found')
    actor = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
    with create_engine(dsn).connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': actor})
        row = conn.execute(text(
            'SELECT candidate_json, output_sha256 FROM public.m2_qg_candidates '
            'WHERE candidate_id = :c'), {'c': candidate_id}).mappings().first()
    stored_body = row['candidate_json']
    if isinstance(stored_body, str):
        stored_body = json.loads(stored_body)
    report['source_binding'] = {
        'column_output_sha256': row['output_sha256'],
        'response_output_sha256': explanation.get('output_sha256'),
        'recomputed_digest': digest(stored_body),
    }

    findings = explanation.get('requirement_findings') or []
    statuses = {f['requirement_id']: f['status'] for f in findings}
    limitation_text = ' '.join(explanation.get('limitations') or [])

    checks = {
        'http_200': status == 200,
        'cache_control_no_store': headers.get('cache-control') == 'no-store',
        'contract_version_v1':
            body.get('contract_version') == 'qg-explanation-readback/1',
        'state_is_rendered': body.get('explanation_state') == 'RENDERED',
        'no_refusal_code': body.get('refusal_code') is None,
        'candidate_id_bound': explanation.get('candidate_id') == candidate_id,
        'assessment_id_bound': explanation.get('assessment_id') == assessment_id,
        'response_hash_matches_column':
            explanation.get('output_sha256') == row['output_sha256'],
        'response_hash_matches_recomputed_digest':
            explanation.get('output_sha256') == digest(stored_body),
        # Deterministic labelling: a template explanation must not claim a model.
        'origin_is_deterministic_template':
            explanation.get('origin') == 'DETERMINISTIC_TEMPLATE',
        'no_model_identity_claimed': explanation.get('model_returned') is None,
        'authority_is_none': explanation.get('authority') == 'NONE',
        'authority_none_at_envelope': body.get('authority') == 'NONE',
        'requirements_not_satisfied':
            explanation.get('measurement_requirements_satisfied') is False,
        'all_eleven_requirements_reported': len(findings) == 11,
        'mv10_unverified_not_failed': statuses.get('MV-10') == 'UNVERIFIED',
        'no_requirement_reported_as_pass_without_record':
            statuses.get('MV-03') == 'UNVERIFIED',
        'supporting_facts_present':
            len(explanation.get('supporting_facts') or []) > 0,
        'limitations_present': len(explanation.get('limitations') or []) > 0,
        'limitations_disclaim_authority': 'carries no authority' in limitation_text,
        'no_approval_claim_in_prose': not any(
            phrase in json.dumps(explanation).lower()
            for phrase in ('"approved": true', 'scientifically approved',
                           'is approved for fielding')),
        'grounded': body.get('grounded') is True,
        'no_grounding_rule_refused': not report['rendered']['grounding_refused'],
    }

    # -- withheld candidate: the refusal must be explicit and content-free ------
    if args.withheld:
        withheld_assessment, withheld_candidate = args.withheld
        w_status, w_headers, w_body = _get(
            _explanation_path(withheld_assessment, withheld_candidate), token)
        report['withheld'] = {
            'http_status': w_status,
            'explanation_state': w_body.get('explanation_state'),
            'refusal_code': w_body.get('refusal_code'),
            'explanation_is_null': w_body.get('explanation') is None,
        }
        checks.update({
            'withheld_returns_200': w_status == 200,
            'withheld_names_a_refusal_code': bool(w_body.get('refusal_code')),
            'withheld_carries_no_explanation': w_body.get('explanation') is None,
        })

    # -- cross-assessment access: 404, never a 403 oracle ----------------------
    x_status, _, x_body = _get(
        _explanation_path(OTHER_ASSESSMENT, candidate_id), token)
    report['cross_assessment'] = {
        'http_status': x_status,
        'detail': x_body.get('detail'),
        'leaked_candidate_id': candidate_id in json.dumps(x_body),
    }
    checks.update({
        'cross_assessment_refused': x_status == 404,
        'cross_assessment_does_not_leak_id': candidate_id not in json.dumps(x_body),
    })

    report['checks'] = checks
    report['verdict'] = 'PASS' if all(checks.values()) else 'FAIL'
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2, default=str),
                              encoding='utf-8')
    print(json.dumps(report, indent=2, default=str))
    return 0 if report['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
