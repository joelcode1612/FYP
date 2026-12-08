"""Publish the new Candidate C assessment and record its release authority.

Uses the existing publication and release-authority services only. REPORT_MAPPING
is deliberately not recorded: the objective registry has no report section for
O04 (service preference) or O06 (unverified segment classification), so mapping
all five released questions would be a scientific overclaim.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from sqlalchemy import text

from sitewise.api.v1.customer_questionnaire import (
    get_cq_authority, get_cq_service, get_publication_service,
    get_release_authority_service,
)
from sitewise.db.m2_session import get_m2_engine
from sitewise.services import cq_production_authority as authority

ROOT = Path(__file__).resolve().parents[1]
OUT = (ROOT / 'reports' / 'cp_report05_20261205' /
       'CPF_STAGE5_PUBLICATION_20261208.json')
OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')
RESPONDENT_EMAIL = 'tabhello1612@gmail.com'
REVISION = 12
TERMS = {
    'retention_period': 24,
    'retention_unit': 'MONTHS',
    'retention_start': 'When the response is submitted',
    'purpose': 'To measure customer demand for the assessed property use.',
    'withdrawal': 'A respondent may withdraw before submission from the questionnaire screen.',
    'deletion': 'Responses are deleted when the retention period ends.',
    'aggregates': 'Only aggregate figures are reported; individual responses are not published.',
    'access': 'Only the assessment owner and authorised research staff can read responses.',
    'disclosure': 'Responses are not sold or disclosed to third parties.',
}
FIELDING_RECEIPT = (
    'Owner authorised customer participation for the adopted new Candidate C '
    'five-question release; consent remains the respondent decision.')
MEASUREMENT_RECEIPT = (
    'Owner authorised the server-computed measurement policy for the adopted '
    'new Candidate C release; report admission remains held.')


def main() -> int:
    publication = get_publication_service()
    preview = publication.preview(str(AID), str(OWNER))
    if not preview['publication_eligible'] or preview['publication_blockers']:
        raise RuntimeError('CQ_PUBLICATION_NOT_ELIGIBLE: '
                           + json.dumps(preview['publication_blockers'], default=str))
    report = {
        'contract_version': 'cpf-stage5-publication/1',
        'observed_at': datetime.now(timezone.utc).isoformat(),
        'assessment_id': str(AID), 'owner_user_id': str(OWNER),
        'revision': REVISION,
        'preview': {k: preview[k] for k in (
            'state', 'manifest_hash', 'question_count', 'source_class',
            'publication_eligible', 'publication_blockers',
            'fielding_blockers', 'report_admission_granted')},
    }
    published = publication.publish(
        str(AID), str(OWNER), expected_revision=REVISION,
        expected_manifest_hash=preview['manifest_hash'])
    report['published'] = {k: published.get(k) for k in (
        'state', 'manifest_hash', 'release_id', 'assessment_revision',
        'question_count', 'assignments', 'source_class', 'publication_blockers',
        'fielding_blockers', 'report_admission_granted', 'campaign')}
    campaign_id = UUID(str(published['campaign']['campaign_id']))
    if str(published['manifest_hash']) != str(preview['manifest_hash']):
        raise RuntimeError('CQ_PUBLISHED_MANIFEST_CHANGED')

    authority_service = get_release_authority_service()
    draft = authority_service.privacy_draft(OWNER, AID, campaign_id, terms=TERMS)
    notice = authority.owner_notice(campaign_id)
    report['consent'] = {
        'privacy_draft_state': draft['approval_state'],
        'notice_hash': notice['notice_hash'],
        'notice_scope': notice['scope'],
        'notice_approved_for_scope': notice['approved_for_scope'],
        'production_fielding_authorized_by_notice': notice['approved_for_scope'],
    }
    decisions = []
    current = authority_service.read(OWNER, AID, campaign_id)
    for scope, receipt in (('FIELDING', FIELDING_RECEIPT),
                           ('MEASUREMENT', MEASUREMENT_RECEIPT)):
        existing = current['scopes'][scope]
        if existing['authorized']:
            decisions.append({'event_id': existing['event_id'], 'scope': scope,
                              'action': 'AUTHORIZE', 'policy_hash': existing['policy_hash'],
                              'already_authorized': True,
                              'report_admission_granted': False,
                              'cloud_execution_authorized': False})
            continue
        decision = authority_service.decide(
            OWNER, AID, campaign_id, scope=scope, action='AUTHORIZE',
            receipt=receipt, expected_manifest_hash=published['manifest_hash'],
            expected_notice_hash=notice['notice_hash'])
        decisions.append({**{k: decision[k] for k in (
            'event_id', 'scope', 'action', 'policy_hash',
            'report_admission_granted', 'cloud_execution_authorized')},
            'already_authorized': False})
    report['release_authority_decisions'] = decisions
    readback = authority_service.read(OWNER, AID, campaign_id)
    report['authority_readback'] = {
        k: readback[k] for k in (
            'manifest_hash', 'fielding_authorized', 'fielding_ready_for_owner_approval',
            'fielding_blockers', 'report_admission_granted',
            'notice_matches_published_release', 'owner_approval_required')}

    with get_m2_engine().connect() as conn:
        respondent = conn.execute(text(
            "SELECT user_id FROM public.users WHERE lower(email)=lower(:e) "
            "AND account_status='active'"), {'e': RESPONDENT_EMAIL}).scalar()
    if respondent is None:
        raise RuntimeError('CQ_PRETEST_RESPONDENT_NOT_ACTIVE')
    invitation = get_cq_service(get_cq_authority()).invite(
        campaign_id, respondent, OWNER)
    report['invitation'] = {**invitation, 'respondent_email': RESPONDENT_EMAIL}

    report['report_mapping'] = {
        'recorded': False,
        'reason': ('Objective registry has no report section for O04 service '
                   'preference or O06 unverified segment classification; mapping '
                   'all five released questions would overclaim.'),
        'mappable': {'O01': 'R03', 'O02': 'R04', 'O05': 'R07'},
    }
    report['verification'] = {
        'manifest_hash_matches_preview': (
            report['published']['manifest_hash'] == preview['manifest_hash']),
        'published_from_adopted_source': report['published']['source_class'] == 'ADOPTED',
        'five_questions_assigned': published['assignments'] == 5,
        'fielding_and_measurement_authorized': all(
            d['scope'] in ('FIELDING', 'MEASUREMENT') for d in decisions)
            and len(decisions) == 2,
        'fielding_effective': readback['fielding_authorized'] is True,
        'report_admission_not_granted': readback['report_admission_granted'] is False,
        'respondent_invited': bool(invitation.get('respondent_id')),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2, ensure_ascii=False,
                              default=str), encoding='utf-8')
    print(json.dumps({'verification': report['verification'],
                      'campaign_id': str(campaign_id),
                      'release_id': published['release_id'],
                      'output': str(OUT)}, indent=2, default=str))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
