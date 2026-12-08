"""Prepare 60 governed synthetic sessions for the published MD-03156 release.

Creates the import run, the preview/execution grants, the campaign binding and
60 participant + session + control + case rows, all bound to the release that is
already published. Creates no accounts, reactivates nothing, and inserts no
answers.

The accounts are the existing suspended nonhuman fixtures recorded in
ACCOUNT_INVENTORY_ORIGINAL_STATE.csv. Their status is left exactly as found.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from uuid import UUID, uuid5

from sqlalchemy import text

from sitewise.db.m2_session import bind_m2_actor, get_m2_engine
from sitewise.db.models import cq_runtime_schema as db
from sitewise.domain.customer_questionnaire import digest
from sitewise.services.cq_synthetic_binding import record_campaign_binding

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports/md03156_eval_20261206'

RUN = UUID('6628d8a6-fe4e-4057-b1b2-fe0f62f0d33b')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')
CAMPAIGN = UUID('8914840a-95de-49f6-a6b0-3e77ddc69500')
RELEASE = UUID('9b920bf0-29cd-56a2-8715-ec3be93184b4')
TOTAL = 60

RECEIPT = ('Owner-authorized MD-03156 exact60 synthetic development on the frozen '
           'Revision 2 respondent design; existing suspended nonhuman fixtures, separate '
           'sessions, no account reactivation, no production research.')


def accounts():
    rows = list(csv.reader((OUT / 'ACCOUNT_INVENTORY_ORIGINAL_STATE.csv').open(encoding='utf-8')))
    ids = [UUID(r[0]) for r in rows if r]
    assert len(ids) == TOTAL, f'expected {TOTAL} existing nonhuman accounts, found {len(ids)}'
    assert len(set(ids)) == TOTAL, 'duplicate account id in inventory'
    return ids


def main() -> int:
    ids = accounts()
    with get_m2_engine().begin() as c:
        assert c.execute(text('SELECT current_database(),inet_server_port()')).one() == (
            'Final_Location_Analysis', 5432)
        bind_m2_actor(c, OWNER)
        campaign = c.execute(text('SELECT * FROM cq_campaigns WHERE id=:c AND assessment_id=:a'),
                             {'c': CAMPAIGN, 'a': ASSESSMENT}).mappings().one()
        release = c.execute(text('SELECT * FROM cq_manifest_releases WHERE id=:r'),
                            {'r': campaign['release_id']}).mappings().one()
        assert str(release['id']) == str(RELEASE), release['id']
        assert release['source_class'] == 'SYNTHETIC_FIXTURE', release['source_class']
        m = release['manifest_json']
        assert digest(m) == release['manifest_hash'], 'manifest hash mismatch'

        # Every account must still be the suspended nonhuman fixture it was.
        status = dict(c.execute(text('SELECT user_id,account_status FROM users WHERE user_id=ANY(:ids)'),
                                {'ids': ids}).all())
        assert len(status) == TOTAL, f'missing accounts: {TOTAL - len(status)}'
        assert all(status[i] == 'suspended' for i in ids), 'an account is no longer suspended'

        plan = {'release_id': str(RELEASE), 'campaign_id': str(CAMPAIGN),
                'account_ids': [str(i) for i in ids], 'design': 'REV2_60'}

        if not c.scalar(text('SELECT 1 FROM cq_synthetic_import_runs WHERE run_id=:r'), {'r': RUN}):
            c.execute(text('INSERT INTO cq_synthetic_import_runs(run_id,owner_user_id,package_sha256,'
                           'plan_sha256,operator_receipt,manifest_json) '
                           'VALUES(:r,:u,:h,:h,:receipt,CAST(:m AS jsonb))'),
                      {'r': RUN, 'u': OWNER, 'h': digest(plan), 'receipt': RECEIPT,
                       'm': json.dumps(plan)})
        if not c.scalar(text('SELECT 1 FROM cq_synthetic_preview_grants WHERE run_id=:r AND developer_user_id=:u'),
                        {'r': RUN, 'u': OWNER}):
            c.execute(text("INSERT INTO cq_synthetic_preview_grants(run_id,developer_user_id,principal_source,"
                           "profile_anchor_sha256,operator_receipt) VALUES(:r,:u,'EXISTING_VERIFIED_APP_PROFILE',:h,:receipt)"),
                      {'r': RUN, 'u': OWNER, 'h': digest(str(OWNER)), 'receipt': RECEIPT})
        if not c.scalar(text('SELECT 1 FROM cq_synthetic_execution_grants WHERE run_id=:r AND developer_user_id=:u'),
                        {'r': RUN, 'u': OWNER}):
            c.execute(text('INSERT INTO cq_synthetic_execution_grants(run_id,developer_user_id,operator_receipt) '
                           'VALUES(:r,:u,:receipt)'), {'r': RUN, 'u': OWNER, 'receipt': RECEIPT})
        record_campaign_binding(c, run_id=RUN, campaign=campaign,
                                release_id=RELEASE, manifest_hash=release['manifest_hash'])

        created = 0
        for uid in ids:
            sid = uuid5(RUN, str(uid))
            if c.scalar(text('SELECT 1 FROM cq_sessions WHERE id=:s'), {'s': sid}):
                continue
            assert not c.scalar(text('SELECT 1 FROM cq_sessions WHERE campaign_id=:c AND respondent_user_id=:u'),
                                {'c': CAMPAIGN, 'u': uid}), f'session already exists for {uid}'
            c.execute(db.participants.insert().values(campaign_id=CAMPAIGN, respondent_user_id=uid))
            c.execute(db.sessions.insert().values(
                id=sid, campaign_id=CAMPAIGN, release_id=RELEASE, respondent_user_id=uid,
                locale='EN', revision=0, state='ACTIVE', consented=False, consent_version=None))
            source = {'run_id': str(RUN), 'case_key': f'md03156-r2-{str(uid)[:8]}', 'scenario': 'NORMAL',
                      'release_id': str(RELEASE), 'manifest_hash': release['manifest_hash'],
                      'origin': 'SYNTHETIC_TEST', 'real_reportable': False,
                      'profile': 'VARIED_SUBSTANTIVE', 'operator_receipt': RECEIPT,
                      'consent_semantics': 'SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT'}
            c.execute(text("INSERT INTO cq_synthetic_cases(session_id,run_id,case_key,scenario,"
                           "source_json,source_sha256) VALUES(:s,:r,:k,'NORMAL',CAST(:j AS jsonb),:h)"),
                      {'s': sid, 'r': RUN, 'k': source['case_key'], 'j': json.dumps(source),
                       'h': digest(source)})
            control = {**source, 'source_class': 'SYNTHETIC_FIXTURE', 'synthetic_run_id': str(RUN),
                       'session_id': str(sid), 'assessment_id': str(ASSESSMENT),
                       'campaign_id': str(CAMPAIGN), 'owner_user_id': str(OWNER),
                       'respondent_user_id': str(uid), 'bank_version': m['bank_version'],
                       'instrument_version': m['version'], 'routing_version': m['policy_version'],
                       'consent_version': m['consent_version'],
                       'consent_hash': digest(m['consent_text']['EN']),
                       'research_mode': 'DEVELOPER_PREVIEW', 'eligibility': 'ELIGIBLE',
                       'qualification_version': 'AUTHORIZED_SYNTHETIC_EXISTING_ACCOUNT_V1'}
            c.execute(db.controls.insert().values(
                session_id=sid, research_mode='DEVELOPER_PREVIEW', eligibility='ELIGIBLE',
                qualification_version=control['qualification_version'],
                source_json=control, source_hash=digest(control)))
            created += 1

    print(json.dumps({'run_id': str(RUN), 'campaign_id': str(CAMPAIGN), 'release_id': str(RELEASE),
                      'sessions_created': created, 'accounts_created': 0, 'answers_inserted': 0,
                      'accounts_reactivated': 0}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
