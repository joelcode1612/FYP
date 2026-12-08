"""Legitimate O01-only replenishment for the NEW assessment.

The initial Candidate C campaign generated O02/O04/O05/O06; O01 failed with
PROVIDER_INCOMPLETE_RESPONSE and O03 was correctly withheld because no exact
named offer exists. Recovery inside that campaign was stopped by the
assessment-binding guard after questions were persisted. This script therefore
starts a NEW prepare -> grant -> generate campaign through the existing QG V7
service for O01 only. No provider output is authored, repaired or substituted,
and the dispatched prompt must still equal the adopted Candidate C fingerprint.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import create_engine, text

from sitewise.core.config import settings
from sitewise.db.m2_session import get_m2_engine
from sitewise.project1.provider import MODEL
from sitewise.services import qg_v7_execution
from sitewise.services.legacy_qg_generation import generate

ROOT = Path(__file__).resolve().parents[1]
OUT = (ROOT / 'reports' / 'cp_report05_20261205' /
       'CPF_STAGE4_QG_O01_REPLENISHMENT_20261208.json')

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
CID = UUID('448f6990-1b2b-4cf7-8dd4-ca5cd23349ba')
CTX = UUID('dd6cf099-28f9-5fef-85cf-f7a1d65b0435')
OBJECTIVE = 'O01'
EXPECTED_FP = '5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30'
EXPECTED_VERSION = 'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1'
BASELINE_RUNS = 6


def _json_default(value):
    if isinstance(value, UUID):
        return str(value)
    if hasattr(value, 'isoformat'):
        return value.isoformat()
    return str(value)


def main() -> int:
    engine = get_m2_engine()
    report = {
        'contract_version': 'cpf-stage4-qg-o01-replenishment/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': str(AID),
        'confirmation_id': str(CID),
        'context_id': str(CTX),
        'owner_user_id': str(OWNER),
        'objective_ids': [OBJECTIVE],
        'reason': 'Initial O01 dispatch failed PROVIDER_INCOMPLETE_RESPONSE; '
                  'in-campaign recovery was stopped by ASSESSMENT_BINDING_CHANGED '
                  'after four questions were persisted.',
        'o03_not_requested': 'O03 Price Acceptability requires a complete exact '
                             'named offer; the confirmed context has only an RM20-29.99 '
                             'range, so a question would be scientifically unsupported.',
        'expected_prompt_fingerprint': EXPECTED_FP,
        'expected_prompt_version': EXPECTED_VERSION,
        'model': MODEL,
        'no_manual_substitution': True,
    }

    preview = qg_v7_execution.prepare(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=[OBJECTIVE],
        quantity=1, question_counts={OBJECTIVE: 1},
        request_purposes={OBJECTIVE: ['EXPLORATION']}, output_token_limit=4000)
    call_fps = {c.get('prompt_sha256') for c in preview['manifest']['calls']}
    call_versions = {c.get('prompt_version') for c in preview['manifest']['calls']}
    report['prepare'] = {
        'manifest_sha256': preview['manifest_sha256'],
        'calls_planned': len(preview['manifest']['calls']),
        'held': preview['manifest']['held'],
        'dispatched_prompt_sha256': sorted(call_fps),
        'dispatched_prompt_version': sorted(call_versions),
        'fingerprint_matches_candidate_c': call_fps == {EXPECTED_FP},
        'version_matches_candidate_c': call_versions == {EXPECTED_VERSION},
    }
    if call_fps != {EXPECTED_FP} or call_versions != {EXPECTED_VERSION}:
        report['abort'] = 'ACTIVE_PROMPT_NO_LONGER_CANDIDATE_C'
        OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                  default=_json_default), encoding='utf-8')
        return 3

    granted = qg_v7_execution.grant(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=[OBJECTIVE],
        quantity=1, model=MODEL, manifest_sha256=preview['manifest_sha256'],
        granted=True, request_id=uuid4(), question_counts={OBJECTIVE: 1},
        request_purposes={OBJECTIVE: ['EXPLORATION']}, output_token_limit=4000)
    report['grant'] = {
        'granted': granted.get('granted'),
        'consent_slots': len(granted.get('consent_ids') or []),
        'consent_ids': granted.get('consent_ids') or [],
    }
    if not granted.get('granted'):
        report['abort'] = 'CONSENT_NOT_GRANTED'
        OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                                  default=_json_default), encoding='utf-8')
        return 2

    from sitewise.services import legacy_qg_generation
    legacy_qg_generation.MAX_CONCURRENCY = 1
    result = generate(
        engine, actor_id=OWNER, assessment_id=AID, confirmation_id=CID,
        context_id=CTX, objective_ids=[OBJECTIVE], quantity=1, model=MODEL,
        consent_id=(granted.get('consent_ids') or [{}])[0].get('consent_id'),
        question_counts={OBJECTIVE: 1},
        request_purposes={OBJECTIVE: ['EXPLORATION']}, output_token_limit=4000)
    report['generation'] = {
        'generated_count': result.get('generated_count'),
        'shortfall': result.get('shortfall'),
        'persisted_question_ids': result.get('persisted_question_ids'),
        'run_id': result.get('run_id'),
        'execution': result.get('execution'),
        'rounds': result.get('rounds'),
        'yield': result.get('yield'),
        'questions': [
            {'objective_id': q.get('objective_id'),
             'question_id': q.get('question_id'),
             'stem': (q.get('stem') or '')[:300],
             'options': q.get('options') or q.get('response_options')}
            for q in (result.get('questions') or [])
        ],
    }

    raw = settings.database_url
    url = raw.replace('+asyncpg', '+psycopg2') if isinstance(raw, str) else str(raw)
    ro = create_engine(url)
    with ro.connect() as conn:
        conn.execution_options(isolation_level='AUTOCOMMIT')
        rows = conn.execute(text(
            'SELECT run_id,prompt_version,prompt_sha256,model_provider,'
            'model_requested,model_returned,execution_mode,contract_version,'
            'context_id,created_at FROM public.m2_qg_v7_runs '
            'WHERE assessment_id=:a AND owner_user_id=:u ORDER BY created_at'),
            {'a': AID, 'u': OWNER}).mappings().all()
    runs = [{k: (str(v) if k == 'created_at' else v) for k, v in r.items()}
            for r in rows]
    new_runs = runs[BASELINE_RUNS:]
    report['authoritative_runs'] = {
        'baseline_count': BASELINE_RUNS,
        'total_count': len(runs),
        'new_runs': new_runs,
    }
    new_fps = sorted({r['prompt_sha256'] for r in new_runs})
    report['verification'] = {
        'new_runs_count': len(new_runs),
        'dispatched_prompt_sha256': new_fps,
        'dispatched_prompt_version': sorted({r['prompt_version'] for r in new_runs}),
        'model_provider': sorted({str(r['model_provider']) for r in new_runs}),
        'model_returned': sorted({str(r['model_returned']) for r in new_runs}),
        'fingerprint_verified': bool(new_runs) and all(
            r['prompt_sha256'] == EXPECTED_FP for r in new_runs),
        'cloud_generation_verified': bool(new_runs) and all(
            str(r['model_returned']).strip() not in ('', 'None') for r in new_runs),
        'generated_one_question': result.get('generated_count') == 1,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                              default=_json_default), encoding='utf-8')
    print(json.dumps({
        'generated': result.get('generated_count'),
        'shortfall': result.get('shortfall'),
        'new_runs_count': len(new_runs),
        'dispatched_prompt_sha256': new_fps,
        'fingerprint_verified': report['verification']['fingerprint_verified'],
        'output': str(OUT),
    }, indent=2, default=_json_default))
    return 0


if __name__ == '__main__':
    sys.exit(main())
