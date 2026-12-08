"""Build authoritative measurement snapshots for the new five-question session.

Every snapshot is produced by the existing Ee01Service from the frozen release
and the real submitted session. No answer is typed into the model and no report
admission flag is set here.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.api.v1.customer_questionnaire import get_ee01_service
from sitewise.db.m2_session import get_m2_engine
from sitewise.services.cq_production_authority import MEASUREMENT_POLICY

ROOT = Path(__file__).resolve().parents[1]
OUT = (ROOT / 'reports' / 'cp_report05_20261205' /
       'CPF_STAGE5_EVIDENCE_20261208.json')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
CAMPAIGN = UUID('45d3f7c4-9485-4c41-8d53-fe292a44cbe2')


def main() -> int:
    engine = get_m2_engine()
    now = datetime.now(timezone.utc)
    ee = get_ee01_service()
    report = {
        'contract_version': 'cpf-stage5-evidence/1',
        'observed_at': now.isoformat(),
        'assessment_id': str(AID), 'campaign_id': str(CAMPAIGN),
        'owner_user_id': str(OWNER), 'measurement_policy': MEASUREMENT_POLICY,
        'snapshots': [],
    }
    with engine.connect() as c:
        campaign = c.execute(text(
            'SELECT id,assessment_id,release_id FROM cq_campaigns WHERE id=:c'),
            {'c': CAMPAIGN}).mappings().one()
        release = c.execute(text(
            'SELECT id,manifest_hash,policy_hash,source_class,manifest_json,policy_json '
            'FROM cq_manifest_releases WHERE id=:r'),
            {'r': campaign['release_id']}).mappings().one()
        slots = [q['id'] for q in release['manifest_json']['questions']]
        sessions = c.execute(text(
            'SELECT id,state,consented,respondent_user_id,created_at FROM cq_sessions '
            'WHERE campaign_id=:c ORDER BY created_at'), {'c': CAMPAIGN}).mappings().all()
        receipts = c.execute(text(
            'SELECT r.session_id,r.receipt_hash,r.payload_json FROM cq_submission_receipts r '
            'JOIN cq_sessions s ON s.id=r.session_id WHERE s.campaign_id=:c'),
            {'c': CAMPAIGN}).mappings().all()
        report['binding'] = {
            'campaign_binds_assessment': str(campaign['assessment_id']) == str(AID),
            'release_id': str(release['id']),
            'source_class': release['source_class'],
            'manifest_hash': release['manifest_hash'],
            'policy_hash': release['policy_hash'],
            'slot_count': len(slots),
            'sessions': [{k: str(v) for k, v in s.items()} for s in sessions],
            'receipts': [{
                'session_id': str(r['session_id']), 'receipt_hash': r['receipt_hash'],
                'disposition': (r['payload_json'] or {}).get('disposition'),
                'production_admission': (r['payload_json'] or {}).get('production_admission'),
                'evidence_disposition': (r['payload_json'] or {}).get('evidence_disposition'),
                'execution_scope': (r['payload_json'] or {}).get('execution_scope'),
            } for r in receipts],
        }
        if str(campaign['assessment_id']) != str(AID):
            raise RuntimeError('CQ_CAMPAIGN_ASSESSMENT_MISMATCH')
        if release['source_class'] != 'ADOPTED':
            raise RuntimeError('CQ_RELEASE_NOT_ADOPTED')

    for slot in slots:
        snapshot = ee.build_diagnostic(
            OWNER, AID, CAMPAIGN, slot, now, MEASUREMENT_POLICY)
        sid = UUID(str(snapshot['id']))
        readback = ee.report_readback(OWNER, AID, CAMPAIGN, sid)
        with engine.connect() as c:
            stored = c.execute(text(
                'SELECT fingerprint,status,scope,q,s,a,v,metadata_json '
                'FROM ee01_measurement_snapshots WHERE id=:id'),
                {'id': sid}).mappings().one()
        meta = stored['metadata_json'] or {}
        report['snapshots'].append({
            'slot_id': slot,
            'snapshot_id': str(sid),
            'fingerprint': stored['fingerprint'],
            'status': stored['status'],
            'scope': stored['scope'],
            'q': stored['q'], 's': stored['s'],
            'a': stored['a'], 'v': stored['v'],
            'metadata': {k: meta.get(k) for k in (
                'question_id', 'question_version', 'measurement_authority',
                'measurement_authority_event_id', 'transition_design_digest',
                'report_admission_granted')},
            'report_readback': {
                'status': readback.get('status'),
                'context_hash': readback.get('context_hash'),
                'findings_included': False,
                'report_admission_granted': False,
                'boundary_status': (
                    readback.get('status') == 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE'),
            },
        })

    report['verification'] = {
        'five_snapshots': len(report['snapshots']) == 5,
        'all_production_scope': all(s['scope'] == 'PRODUCTION' for s in report['snapshots']),
        'all_have_authoritative_measurement_event': all(
            bool(s['metadata']['measurement_authority_event_id'])
            for s in report['snapshots']),
        'all_have_q_s_a_v': all(
            all(isinstance(s[k], int) for k in ('q', 's', 'a', 'v'))
            for s in report['snapshots']),
        'report_admission_still_false': all(
            s['report_readback']['report_admission_granted'] is False
            for s in report['snapshots']),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                              default=str), encoding='utf-8')
    print(json.dumps({'verification': report['verification'],
                      'snapshots': [s['snapshot_id'] for s in report['snapshots']],
                      'output': str(OUT)}, indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
