"""Production Explanation Engine candidates for the new assessment snapshots.

Uses the actual application's explanation service. Production snapshots cannot
use the synthetic-only technical entrepreneur prompt, so this path is honestly
DETERMINISTIC_ONLY / CANDIDATE_UNVERIFIED and never sets report admission.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

from sitewise.api.v1.customer_questionnaire import get_ee01_service
from sitewise.api.v1.ee01_explanation import get_explanation_service

ROOT = Path(__file__).resolve().parents[1]
OUT = (ROOT / 'reports' / 'cp_report05_20261205' /
       'CPF_STAGE5_EE_PRODUCTION_20261208.json')
EVIDENCE = (ROOT / 'reports' / 'cp_report05_20261205' /
            'CPF_STAGE5_EVIDENCE_20261208.json')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
CAMPAIGN = UUID('45d3f7c4-9485-4c41-8d53-fe292a44cbe2')


def main() -> int:
    evidence = json.loads(EVIDENCE.read_text(encoding='utf-8'))
    ee = get_ee01_service()
    svc = get_explanation_service(SimpleNamespace(
        user_id=OWNER, email='owner@example.test'))
    results = []
    for snap in evidence['snapshots']:
        sid = UUID(snap['snapshot_id'])
        qid = snap['slot_id']
        readback = ee.report_readback(OWNER, AID, CAMPAIGN, sid)
        result = svc.explain(
            OWNER, AID, CAMPAIGN, sid, task_mode='CLAIM_EXPLANATION',
            claim_ids=[], context_hash=readback['context_hash'], question_id=qid)
        results.append({
            'question_id': qid, 'snapshot_id': str(sid),
            'fingerprint': snap['fingerprint'],
            'result_id': str(result.get('result_id')),
            'execution_kind': result.get('execution_kind'),
            'outcome': result.get('outcome'),
            'authority': result.get('authority'),
            'admitted': result.get('admitted'),
            'validation_status': result.get('validation_status'),
            'validation_failures': result.get('validation_failures'),
            'prompt_version': result.get('prompt_version'),
            'run_id': str(result.get('run_id')) if result.get('run_id') else None,
        })
    report = {
        'contract_version': 'cpf-stage5-ee-production/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': str(AID), 'campaign_id': str(CAMPAIGN),
        'results': results,
        'governance': {
            'production_technical_prompt': (
                'EXPLANATION_TECHNICAL_SYNTHETIC_SOURCE_REQUIRED — entrepreneur '
                'technical prompt is restricted to synthetic-test snapshots.'),
            'authentic_cloud_technical_evidence': (
                'Historical Permas Avenue controlled CP02F run: AI_VALIDATED / '
                'LLM / EE01-ENTREPRENEUR-REPORT-2.'),
            'new_assessment_result': 'DETERMINISTIC_ONLY candidate, not a finding.',
        },
        'verification': {
            'five_results': len(results) == 5,
            'all_bound_to_snapshot_fingerprints': all(
                r['fingerprint'] and r['result_id'] for r in results),
            'all_validated': all(r['validation_status'] == 'valid' for r in results),
            'none_admitted': all(r['admitted'] is False for r in results),
            'all_candidate_unverified': all(
                r['authority'] == 'CANDIDATE_UNVERIFIED' for r in results),
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                              default=str), encoding='utf-8')
    print(json.dumps({'verification': report['verification'],
                      'results': results, 'output': str(OUT)},
                     indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
