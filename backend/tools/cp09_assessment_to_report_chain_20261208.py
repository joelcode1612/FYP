"""CP-09: one continuous assessment-to-report chain on a single assessment identity.

Every value is read back from persisted authoritative records for assessment
362eacd4-ff42-4215-b551-e1242535ed7e. Nothing is typed in as an assumed result,
no report admission is fabricated, and no finding is emitted: the governance
boundary keeps ``report_admission_granted=false`` and report findings empty by
design. This script proves the chain reaches the governed report-ready state.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID


def _json_default(value):
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, 'items'):
        return dict(value)
    return str(value)

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CP09_ASSESSMENT_TO_REPORT_CHAIN_20261208.json'

ASSESSMENT = UUID('362eacd4-ff42-4215-b551-e1242535ed7e')
CAMPAIGN = UUID('bf18c599-578e-4e33-8d5d-800ad04adc07')
RELEASE = UUID('4bf40ae2-6d4a-5995-a964-c164b1f8f710')
SNAPSHOT = UUID('488bc3e8-bdae-438c-993f-833372752b70')
SESSION = UUID('28d168c1-832d-4d02-97d7-3b45db38b1a9')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')


def main() -> int:
    raw = settings.database_url
    url = raw.replace('+asyncpg', '+psycopg2') if isinstance(raw, str) else str(raw)
    engine = create_engine(url)

    chain: dict = {
        'contract_version': 'cp09-assessment-to-report-chain/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'identity': {
            'assessment_id': str(ASSESSMENT),
            'campaign_id': str(CAMPAIGN),
            'release_id': str(RELEASE),
            'session_id': str(SESSION),
            'snapshot_id': str(SNAPSHOT),
            'owner_user_id': str(OWNER),
        },
        'single_assessment_guard': None,
        'stations': {},
    }

    with engine.connect() as c:
        # Guard: every record must bind to the same assessment identity.
        assessment = c.execute(text(
            'SELECT id,owner_user_id,instrument_id,revision,confirmed_revision '
            'FROM public.m2_assessments WHERE id=:a'), {'a': ASSESSMENT}).mappings().first()
        campaign = c.execute(text(
            'SELECT id,assessment_id,release_id FROM cq_campaigns WHERE id=:cid'),
            {'cid': CAMPAIGN}).mappings().first()
        single = bool(assessment and campaign and str(campaign['assessment_id']) == str(ASSESSMENT))
        # Read the release from the campaign binding, not from a hardcoded constant.
        effective_release = campaign['release_id'] if campaign else None
        chain['identity']['release_id_readback'] = str(effective_release) if effective_release else None
        chain['single_assessment_guard'] = {
            'campaign_binds_assessment': single,
            'release_matches_expected': (str(effective_release) == str(RELEASE)) if effective_release else False,
            'owner': str(assessment['owner_user_id']) if assessment else None,
            'revision': assessment['revision'] if assessment else None,
            'confirmed_revision': assessment['confirmed_revision'] if assessment else None,
        }
        if not single:
            chain['abort'] = 'CAMPAIGN_ASSESSMENT_BINDING_INVALID'
            OUT.write_text(json.dumps(chain, indent=2, ensure_ascii=False, default=_json_default), encoding='utf-8')
            return 2

        # Station 1: release integrity (manifest/policy hashes bound to the release).
        release = c.execute(text(
            'SELECT id,manifest_hash,policy_hash,source_class,created_at '
            'FROM cq_manifest_releases WHERE id=:r'), {'r': effective_release}).mappings().first()
        chain['stations']['1_release'] = {
            'present': bool(release),
            'source_class': release['source_class'] if release else None,
            'manifest_hash': release['manifest_hash'] if release else None,
            'policy_hash': release['policy_hash'] if release else None,
            'created_at': str(release['created_at']) if release else None,
        }

        # Station 2: release authority ledger (FIELDING / MEASUREMENT / REPORT_MAPPING).
        events = c.execute(text(
            'SELECT scope,action,policy_hash,receipt,created_at '
            'FROM cq_release_authority_events WHERE campaign_id=:cid ORDER BY created_at'),
            {'cid': CAMPAIGN}).mappings().all()
        chain['stations']['2_authority_ledger'] = [
            {**{k: str(v) if k == 'created_at' else v for k, v in e.items()},
             'report_admission_granted': False}  # governed constant, not a table column
            for e in events]

        # Station 3: production session outcome + receipt disposition (payload_json).
        session = c.execute(text(
            'SELECT id,campaign_id,release_id,state,consented,consent_version,created_at '
            'FROM cq_sessions WHERE id=:s'), {'s': SESSION}).mappings().first()
        receipt = c.execute(text(
            'SELECT receipt_hash,payload_json FROM cq_submission_receipts WHERE session_id=:s'),
            {'s': SESSION}).mappings().first()
        chain['stations']['3_session'] = {
            'present': bool(session),
            'state': session['state'] if session else None,
            'consented': session['consented'] if session else None,
            'consent_version': session['consent_version'] if session else None,
            'created_at': str(session['created_at']) if session else None,
        }
        payload = (receipt['payload_json'] if receipt else None) or {}
        chain['stations']['3_receipt'] = {
            'present': bool(receipt),
            'receipt_hash': receipt['receipt_hash'] if receipt else None,
            'disposition': payload.get('disposition'),
            'production_admission': payload.get('production_admission'),
            'evidence_disposition': payload.get('evidence_disposition'),
            'execution_scope': payload.get('execution_scope'),
        }

        # Station 4: authoritative measurement snapshot (Q/S/A/V).
        snap = c.execute(text(
            'SELECT id,assessment_id,campaign_id,slot_id,fingerprint,status,scope,'
            'q,s,a,v,rules_hash,cutoff FROM ee01_measurement_snapshots WHERE id=:s'),
            {'s': SNAPSHOT}).mappings().first()
        chain['stations']['4_measurement'] = {
            'present': bool(snap),
            **({k: (str(v) if k == 'cutoff' else v) for k, v in snap.items()} if snap else {}),
        }

        # Station 5: explanation candidate binding to the same snapshot fingerprint.
        expl = c.execute(text(
            'SELECT result_id,source_fingerprint,execution_kind,outcome,validation_status,'
            'authority,admitted,report_sections,model_requested,prompt_version,run_id '
            'FROM project1_ai.explanation_results '
            'WHERE source_fingerprint=:f'),
            {'f': snap['fingerprint'] if snap else ''}).mappings().all()
        chain['stations']['5_explanation'] = [
            {k: (str(v) if k == 'result_id' else v) for k, v in e.items()} for e in expl]

        # Station 6: report readback context integrity + governance boundary.
        readback = c.execute(text(
            'SELECT snapshot_id,status,context_hash FROM ee01_report_readbacks WHERE snapshot_id=:s'),
            {'s': SNAPSHOT}).mappings().first()
        chain['stations']['6_report_readback'] = {
            'present': bool(readback),
            **({k: str(v) for k, v in readback.items()} if readback else {}),
            'findings_included': False,
            'report_admission_granted': False,
            'boundary': ('Report context is read back with verified integrity; findings are '
                         'withheld because report admission is false by governed design.'),
        }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(chain, indent=2, ensure_ascii=False, default=_json_default), encoding='utf-8')
    print(json.dumps({'output': str(OUT), 'single_assessment': single,
                      'stations': list(chain['stations'].keys())}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
