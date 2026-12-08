"""Final local operator readback; does not authenticate a Chrome session or write DB."""
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/src'))
from dotenv import load_dotenv
load_dotenv(ROOT / 'backend/.env')
from sqlalchemy import text
from sitewise.db.m2_session import get_m2_engine
from sitewise.api.v1.customer_questionnaire import build_question_charts, get_ee01_service
from sitewise.domain.customer_questionnaire import digest

OUT = ROOT / 'backend/reports/cp_report05_20261205'
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('5d961aa4-a1af-4425-b21e-7c7b7cbdf60a')
RELEASE = UUID('889cb1ae-4628-5365-b968-6db9aa35f96d')

def main():
    result = {'verification_kind': 'LOCAL_OPERATOR_READBACK_NOT_CHROME_AUTHENTICATION',
              'cloud_calls': 0, 'database_writes': 0}
    with get_m2_engine().connect() as c:
        c.execute(text('SET TRANSACTION READ ONLY'))
        result['database'] = list(c.execute(text('select current_database(),inet_server_port()')).one())
        assert result['database'] == ['Final_Location_Analysis', 5432]
        release = dict(c.execute(text('select * from cq_manifest_releases where id=:r'), {'r': RELEASE}).mappings().one())
        assert digest(release['manifest_json']) == release['manifest_hash']
        assert digest(release['policy_json']) == release['policy_hash']
        result['release'] = {'id': str(RELEASE), 'manifest_hash': release['manifest_hash'],
                             'policy_hash': release['policy_hash'], 'hashes_valid': True,
                             'question_count': len(release['manifest_json']['questions'])}
        result['barrier'] = {'gate_acquired': 'gate_key()' in c.scalar(text("select pg_get_functiondef('cp12.write_barrier()'::regprocedure)")),
                             'operations': [dict(x) for x in c.execute(text('select phase,count(*) from cp12.operations group by phase')).mappings()]}
        receipts = [dict(x) for x in c.execute(text('select receipt_hash,payload_json from cq_submission_receipts where session_id=:s'), {'s': UUID('36ad314b-aeab-4b3b-b7e7-ae4764da49dc')}).mappings()]
        for receipt in receipts:
            payload = dict(receipt['payload_json'])
            assert payload.pop('receipt_hash') == receipt['receipt_hash'] == digest(payload)
        result['owner_receipt'] = {'count': len(receipts), 'hashes_valid': True,
                                   'hashes': [r['receipt_hash'] for r in receipts]}
    report = build_question_charts(get_ee01_service(), SimpleNamespace(user_id=OWNER),
        UUID('25f6e217-4b00-476c-85ef-69ac2eb5c523'), resolve_m2=lambda: AID)
    (OUT / 'FINAL_QUESTION_CHART_OPERATOR_READBACK.json').write_text(json.dumps(report, default=str, indent=2), encoding='utf-8')
    rows = report['questions']
    assert len(rows) == 11, 'REPORT_QUESTION_INVENTORY_INCOMPLETE'
    for row in rows:
        explanation = row.get('context_aware_explanation') or {}
        assert explanation.get('source_label') == 'SYNTHETIC_CONTEXT_AWARE_DEMONSTRATION'
        assert explanation.get('llm_execution') == 'NOT_ATTEMPTED'
        assert explanation.get('admitted') is False and explanation.get('real_reportable') is False
        assert explanation['bindings']['question_id'] == row['question_id']
        assert explanation['bindings']['release_id'] == str(RELEASE)
    result['report_context_checks'] = 'PASS_11_OF_11'
    result['report'] = {'question_count': len(rows), 'rows': []}
    for row in rows:
        explanation = row.get('context_aware_explanation') or {}
        result['report']['rows'].append({'question_id': row['question_id'],
            'objective_id': row.get('objective_id'), 'state': row.get('state'),
            'expected_comparison': explanation.get('comparison'),
            'source_label': explanation.get('source_label'),
            'context_state': explanation.get('state'), 'context_reason': explanation.get('reason_code'),
            'admitted': explanation.get('admitted'), 'real_reportable': explanation.get('real_reportable')})
    with urlopen('http://127.0.0.1:8090/health', timeout=10) as r:
        result['health'] = json.load(r)
    with urlopen('http://127.0.0.1:8090/main.client.dart.js', timeout=20) as r:
        served = hashlib.sha256(r.read()).hexdigest()
    built = hashlib.sha256((ROOT / 'fyp_jaspr_web/build/jaspr/main.client.dart.js').read_bytes()).hexdigest()
    result['frontend'] = {'served_sha256': served, 'build_sha256': built, 'matches': served == built}
    (OUT / 'FINAL_DEPLOYMENT_AND_INTEGRITY_READBACK.json').write_text(json.dumps(result, default=str, indent=2), encoding='utf-8')
    print(json.dumps(result, default=str))

if __name__ == '__main__':
    main()
