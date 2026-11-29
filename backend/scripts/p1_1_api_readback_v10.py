"""P1.1 — prove the HTTP readback carries V10 on the governed database.

Why this exists separately from ``v10_governed_persistence.py``
---------------------------------------------------------------
That script proved the *database* records V10: the CHECK admits it, a probe row
round-trips, ``audit_gap`` is empty. It did not touch the API, so it could not
support the acceptance clause "the API readback includes V10".

This one drives the real FastAPI route against the real append-only store on
``project1_pg18_migrated_tests`` and inspects the actual JSON body.

What is real and what is substituted
------------------------------------
Real: the router, the endpoint, the response serialisation, ``ExplanationReadService``,
``PostgresExplanationStore``, the RLS actor, the database, the stored row.

Substituted: the EE-01 upstream (``report_readback`` / ``read``). The real one
refuses at report admission — ``REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE`` is
the only state the read service accepts, and reaching it needs a live authenticated
EE-01 chain. The stub therefore returns the withheld readback and echoes the stored
row's *own* fingerprint and ruleset version back as the snapshot binding. It cannot
manufacture a binding the row does not already satisfy: if the echoed values did not
match, ``staleness_reason`` would refuse and the request would 409.

So this proves the API surface, not a live authenticated session. The live browser
claim is P1.2 and is reported separately; it is not inferred from this.

Usage
-----
    python backend/scripts/p1_1_api_readback_v10.py \
        --out deliverables/qg_ee01_extended_20261129/p1_1_api_readback_v10.json
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from dotenv import dotenv_values  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
ASSESSMENT = 'df15adf3-be2c-4751-86aa-78fda663cf93'
CAMPAIGN = 'de3121ff-8e96-46dc-9330-1cc438b143a5'
SNAPSHOT = 'dc726297-ff85-484c-b9b4-cece27763764'
RESULT_ID = '7226f377-3ce3-571c-8896-498ebd2ecd56'
QUESTION = 'Q01'
DATABASE = 'project1_pg18_migrated_tests'
PORT = 5544


def _dsn(key: str) -> str:
    for path in (sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '*.env')))
                 + sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '**' / '*.env'),
                                    recursive=True))):
        value = dotenv_values(path).get(key)
        if value and DATABASE in value and str(PORT) in value:
            return value
    raise SystemExit(f'no migrated-cluster DSN for {key}')


class StubEe01:
    """Echoes the stored row's own binding back; it cannot widen it."""

    def __init__(self, result):
        self.result = result

    def report_readback(self, actor, assessment_id, campaign_id, snapshot_id):
        return {
            'status': 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE',
            'context_hash': self.result.source_fingerprint,
            'context': {
                'assessment_id': str(assessment_id),
                'campaign_id': str(campaign_id),
                'snapshot_id': str(snapshot_id),
                'authority': 'AUTHORITY_UNVERIFIED',
            },
        }

    def read(self, actor, assessment_id, campaign_id, snapshot_id):
        return {
            'assessment_id': str(assessment_id),
            'campaign_id': str(campaign_id),
            'id': str(snapshot_id),
            'slot_id': QUESTION,
            'fingerprint': self.result.source_fingerprint,
            'question_version': self.result.ruleset_version,
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    from sqlalchemy import create_engine

    from sitewise.api.v1 import ee01_explanation as api
    from sitewise.dependencies import require_entrepreneur
    from sitewise.project1.explanation_store import (
        AUDIT_SCHEMA_RULES, PostgresExplanationStore, audit_gap)
    from sitewise.services.explanation_read_service import ExplanationReadService

    dsn = _dsn('EXPLANATION_STORE_DATABASE_URL')
    store = PostgresExplanationStore(
        create_engine(dsn, hide_parameters=True),
        actor_id=ACTOR, role='p1ai_runtime',
        allowed_databases=frozenset({DATABASE}), allowed_port=PORT)

    result = store.current(assessment_id=ASSESSMENT, snapshot_id=SNAPSHOT,
                           question_id=QUESTION)
    if result is None:
        raise SystemExit('stored result not visible to the runtime actor')

    report = {
        'report': 'p1_1-api-readback-v10/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'database': DATABASE,
        'provider_calls': 0,
        'route': (f'/assessments/{ASSESSMENT}/campaigns/{CAMPAIGN}'
                  f'/measurements/{SNAPSHOT}/explanations/{QUESTION}'),
        'stored_row': {
            'result_id': result.result_id,
            'validation_status': result.validation_status,
            'rules_recorded': list(result.validation_rules),
            'authority': result.authority,
            'admitted': result.admitted,
        },
        'python_audit_schema_rules': sorted(AUDIT_SCHEMA_RULES),
        'audit_gap_for_stored_row': audit_gap(result.validation_rules),
    }

    app = FastAPI()
    app.include_router(api.router)
    service = ExplanationReadService(StubEe01(result), store)
    app.dependency_overrides[api.get_explanation_read_service] = lambda: service
    app.dependency_overrides[require_entrepreneur] = lambda: type(
        'U', (), {'user_id': ACTOR, 'role': 'entrepreneur'})()

    response = TestClient(app).get(report['route'])
    report['http_status'] = response.status_code
    report['cache_control'] = response.headers.get('cache-control')
    body = response.json() if response.headers.get('content-type', '').startswith(
        'application/json') else {}
    report['contract_version'] = body.get('contract_version')
    report['audit_schema_rules'] = body.get('audit_schema_rules')
    report['validation_rules'] = body.get('validation_rules')
    report['audit_gap'] = body.get('audit_gap')
    report['admission_state'] = body.get('admission_state')
    report['admitted'] = body.get('admitted')
    report['authority'] = body.get('authority')
    if response.status_code != 200:
        report['error'] = body.get('detail')
        report['verdict'] = 'FAIL'
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, default=str),
                                  encoding='utf-8')
        print(json.dumps(report, indent=2, default=str))
        return 1

    checks = {
        'http_200': response.status_code == 200,
        'response_is_no_store': response.headers.get('cache-control') == 'no-store',
        'contract_is_v1': body.get('contract_version') == 'ee01-explanation-readback/1',
        # The clause under test: V10 must be visible in the readback.
        'v10_visible_in_readback': 'V10' in (body.get('audit_schema_rules') or []),
        'schema_set_is_ten_rules': body.get('audit_schema_rules') == sorted(
            f'V{n:02d}' for n in range(1, 11)),
        'row_rules_are_the_nine_recorded': body.get('validation_rules') == list(
            result.validation_rules),
        'no_audit_gap_for_recorded_rules': body.get('audit_gap') == [],
        'still_candidate_authority': body.get('authority') == 'CANDIDATE_UNVERIFIED',
        'not_admitted': body.get('admitted') is False,
        'report_release_still_false':
            body.get('report_release_authorized') is False,
        'scientific_acceptance_still_false': body.get('scientific_acceptance') is False,
        'withheld_state_preserved':
            body.get('admission_state') == 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE',
    }
    report['checks'] = checks
    report['verdict'] = 'PASS' if all(checks.values()) else 'FAIL'
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2, default=str),
                              encoding='utf-8')
    print(json.dumps(report, indent=2, default=str))
    return 0 if report['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
