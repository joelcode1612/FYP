"""Consolidate new-assessment QG/AR genuine-cloud evidence from authoritative records."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.db.m2_session import get_m2_engine

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / 'reports' / 'cp_report05_20261205'
OUT = REPORTS / 'CPF06_A_CLOUD_EVIDENCE_20261208.json'
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
QG_CANDIDATE_FP = '5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30'
AR_FP = '4a32a14254b26e9e364c5cebd92dfc34c0cf39037e0243abd5f0e6a6cd7887f1'


def main() -> int:
    qg = json.loads((REPORTS / 'CPF_STAGE4_QG_CANDIDATEC_20261208.json').read_text(encoding='utf-8'))
    replenish = json.loads((REPORTS / 'CPF_STAGE4_QG_O01_REPLENISHMENT_20261208.json').read_text(encoding='utf-8'))
    ar = json.loads((REPORTS / 'CPF_STAGE4_AR_CLOUD_20261208.json').read_text(encoding='utf-8'))
    ar_result = json.loads((ROOT / 'var/llm_campaign/confirmed_pool/'
                            '181edd3d-b9dc-500b-97f5-c30e81fc1126.result.json').read_text(encoding='utf-8'))
    with get_m2_engine().connect() as c:
        runs = c.execute(text(
            'SELECT run_id,input_sha256,output_sha256,prompt_version,prompt_sha256,'
            'model_provider,model_returned,execution_mode,receipt_json,created_at '
            'FROM m2_qg_v7_runs WHERE assessment_id=:a ORDER BY created_at'),
            {'a': AID}).mappings().all()
    qg_runs = []
    for r in runs:
        receipt = r['receipt_json'] or {}
        execution = receipt.get('execution') or {}
        qg_runs.append({
            'run_id': str(r['run_id']),
            'input_sha256': r['input_sha256'], 'output_sha256': r['output_sha256'],
            'prompt_version': r['prompt_version'], 'prompt_sha256': r['prompt_sha256'],
            'provider': r['model_provider'], 'model_returned': r['model_returned'],
            'execution_mode': r['execution_mode'],
            'identity_verified': execution.get('identity_verified'),
            'http_status': execution.get('http_status'),
            'finish_reason': execution.get('finish_reason'),
            'failure_code': execution.get('failure_code'),
            'response_sha256': execution.get('response_sha256'),
            'usage': execution.get('usage'),
            'validation_result': receipt.get('validation_result'),
            'created_at': str(r['created_at']),
        })
    qg_artifacts = sorted(str(p.relative_to(ROOT)) for p in (
        ROOT / 'var/legacy_qg_individual' / str(AID)).rglob('*') if p.is_file())
    report = {
        'contract_version': 'cpf06-cloud-evidence/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': str(AID),
        'qg_v7_candidate_c': {
            'genuine_cloud': qg['verification']['cloud_generation_verified'],
            'fingerprint_verified': qg['verification']['fingerprint_verified'],
            'expected_fingerprint': QG_CANDIDATE_FP,
            'prompt_version': qg['expected_prompt_version'],
            'provider': sorted(set(qg['verification']['model_provider'])),
            'model': sorted(set(qg['verification']['model_returned'])),
            'requested_questions': qg['requested_questions'],
            'generated_count': qg['generation']['generated_count'],
            'shortfall': qg['generation']['shortfall'],
            'budget': qg['generation']['execution']['budget'],
            'runs': qg_runs,
            'artifact_paths': qg_artifacts,
            'replenishment': {
                'genuine_cloud': replenish['verification']['cloud_generation_verified'],
                'fingerprint_verified': replenish['verification']['fingerprint_verified'],
                'generated_one_question': replenish['verification']['generated_one_question'],
            },
        },
        'adaptive_routing': {
            'genuine_cloud': ar['verification']['genuine_provider_result'],
            'prompt_version': ar['preview']['prompt_version'],
            'prompt_sha256': ar['preview']['prompt_sha256'],
            'provider_execution': ar_result['provider_execution'],
            'identity': ar_result['identity'],
            'answer_origin': ar_result['answer_origin'],
            'attempts': ar_result['attempts'], 'retries': ar_result['retries'],
            'request_sha256': ar_result['request_sha256'],
            'validation': ar_result['validation'],
            'structural_validation': ar['cloud_result']['structural_validation'],
            'persisted_candidate_ids': ar['persistence']['persisted_candidate_ids'],
            'artifact_paths': sorted(str(p.relative_to(ROOT)) for p in (
                ROOT / 'var/llm_campaign/confirmed_pool').glob('181edd3d*')),
        },
    }
    report['verification'] = {
        'qg_fingerprint_matches_candidate_c': all(
            r['prompt_sha256'] == QG_CANDIDATE_FP for r in qg_runs),
        'all_qg_runs_identity_verified': all(
            r['identity_verified'] is True for r in qg_runs),
        'ar_fingerprint_matches_adopted': ar_result['prompt_sha256'] == AR_FP,
        'ar_identity_verified': ar_result['identity']['identity_verified'] is True,
        'ar_provider_dispatched': ar_result['provider_execution']['dispatched'] is True,
        'ar_five_candidates_persisted': len(ar['persistence']['persisted_candidate_ids']) == 5,
        'new_assessment_only': all(str(r['run_id']) for r in qg_runs)
            and ar['assessment_id'] == str(AID),
    }
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps({'verification': report['verification'],
                      'qg_runs': len(qg_runs), 'output': str(OUT)}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
