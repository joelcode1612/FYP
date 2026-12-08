"""Stage 4: genuine Candidate C cloud QG for the NEW assessment.

prepare -> grant (owner-authorized) -> generate, through the existing QG v7
service, ledger and disclosure predicate. NO direct SQL insert, NO prompt
override, NO fabricating provider output. Then verify from m2_qg_v7_runs that
the dispatched prompt_sha256 == active Candidate C fingerprint 5d3f3fb2...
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
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CPF_STAGE4_QG_CANDIDATEC_20261208.json'

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
CID = UUID('448f6990-1b2b-4cf7-8dd4-ca5cd23349ba')
CTX = UUID('dd6cf099-28f9-5fef-85cf-f7a1d65b0435')
EXPECTED_FP = '5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30'
EXPECTED_VERSION = 'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1'

OBJS = ['O01', 'O02', 'O03', 'O04', 'O05', 'O06']
COUNTS = {o: 1 for o in OBJS}  # one genuine question per objective = 6 cloud calls
PURPOSES = {o: ['EXPLORATION'] for o in OBJS}
QUANTITY = 6
TOKENS = 4000


def main() -> int:
    engine = get_m2_engine()
    report = {
        'contract_version': 'cpf-stage4-qg-candidatec/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': str(AID), 'confirmation_id': str(CID), 'context_id': str(CTX),
        'owner_user_id': str(OWNER),
        'expected_prompt_fingerprint': EXPECTED_FP,
        'expected_prompt_version': EXPECTED_VERSION,
        'objective_ids': OBJS,
        'requested_questions': QUANTITY,
        'model': MODEL,
        'no_manual_substitution': True,
    }

    # 1. prepare (read-only manifest)
    preview = qg_v7_execution.prepare(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=OBJS,
        quantity=QUANTITY, question_counts=COUNTS, request_purposes=PURPOSES,
        output_token_limit=TOKENS)
    report['prepare'] = {
        'manifest_sha256': preview['manifest_sha256'],
        'schema_adopted': preview['schema_adopted'],
        'ready_for_consent': preview['ready_for_consent'],
        'calls_planned': len(preview['manifest']['calls']),
        'held': preview['manifest']['held'],
    }
    # Verify the manifest binds the expected Candidate C prompt hash
    prompt_hashes = {c.get('prompt_sha256') for c in preview['manifest']['calls']}
    prompt_versions = {c.get('prompt_version') for c in preview['manifest']['calls']}
    report['prepare']['dispatched_prompt_sha256'] = sorted(prompt_hashes)
    report['prepare']['dispatched_prompt_version'] = sorted(prompt_versions)
    report['prepare']['fingerprint_matches_candidate_c'] = (prompt_hashes == {EXPECTED_FP})
    report['prepare']['version_matches_candidate_c'] = (prompt_versions == {EXPECTED_VERSION})

    # 2. grant (owner advance authorization, recorded through existing mechanism)
    granted = qg_v7_execution.grant(
        engine, actor_id=OWNER, assessment_id=AID, objective_ids=OBJS,
        quantity=QUANTITY, model=MODEL, manifest_sha256=preview['manifest_sha256'],
        granted=True, request_id=uuid4(), question_counts=COUNTS,
        request_purposes=PURPOSES, output_token_limit=TOKENS)
    consent_ids = granted.get('consent_ids') or []
    report['grant'] = {'granted': granted.get('granted'),
                       'consent_slots': len(consent_ids),
                       'consent_ids': consent_ids}
    if not granted.get('granted'):
        report['abort'] = 'CONSENT_NOT_GRANTED'
        OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
        return 2

    # 3. generate (REAL configured cloud LLM, one slot at a time for reliability)
    from sitewise.services import legacy_qg_generation
    legacy_qg_generation.MAX_CONCURRENCY = 1
    result = generate(
        engine, actor_id=OWNER, assessment_id=AID, confirmation_id=CID,
        context_id=CTX, objective_ids=OBJS, quantity=QUANTITY, model=MODEL,
        consent_id=consent_ids[0]['consent_id'] if consent_ids else None,
        question_counts=COUNTS, request_purposes=PURPOSES,
        output_token_limit=TOKENS)
    report['generation'] = {
        'generated_count': result.get('generated_count'),
        'shortfall': result.get('shortfall'),
        'persisted_question_ids': result.get('persisted_question_ids'),
        'run_id': result.get('run_id'),
        'execution': result.get('execution'),
        'rounds': result.get('rounds'),
        'yield': result.get('yield'),
        'questions': [
            {'objective_id': q.get('objective_id'), 'question_id': q.get('question_id'),
             'stem': (q.get('stem') or '')[:300],
             'options': q.get('options') or q.get('response_options')}
            for q in (result.get('questions') or [])
        ],
    }

    # 4. Authoritative readback from m2_qg_v7_runs: verify dispatched fingerprint
    raw = settings.database_url
    url = raw.replace('+asyncpg', '+psycopg2') if isinstance(raw, str) else str(raw)
    ro = create_engine(url)
    with ro.connect() as conn:
        conn.execution_options(isolation_level='AUTOCOMMIT')
        rows = conn.execute(text(
            'SELECT run_id,prompt_version,prompt_sha256,model_provider,model_requested,'
            'model_returned,execution_mode,contract_version,context_id,created_at '
            'FROM public.m2_qg_v7_runs WHERE assessment_id=:a AND owner_user_id=:u '
            'ORDER BY created_at'), {'a': AID, 'u': OWNER}).mappings().all()
    runs = [{k: (str(v) if k == 'created_at' else v) for k, v in r.items()} for r in rows]
    report['authoritative_runs'] = runs
    dispatched_fps = sorted({r['prompt_sha256'] for r in runs})
    report['verification'] = {
        'runs_count': len(runs),
        'dispatched_prompt_sha256': dispatched_fps,
        'dispatched_prompt_version': sorted({r['prompt_version'] for r in runs}),
        'model_provider': sorted({str(r['model_provider']) for r in runs}),
        'model_returned': sorted({str(r['model_returned']) for r in runs}),
        'fingerprint_verified': bool(runs) and all(r['prompt_sha256'] == EXPECTED_FP for r in runs),
        'cloud_generation_verified': bool(runs) and all(
            str(r['model_returned']).strip() not in ('', 'None') for r in runs),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps({
        'generated': result.get('generated_count'),
        'shortfall': result.get('shortfall'),
        'runs_count': len(runs),
        'dispatched_prompt_sha256': dispatched_fps,
        'fingerprint_verified': report['verification']['fingerprint_verified'],
        'output': str(OUT),
    }, indent=2, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
