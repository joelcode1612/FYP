"""Stage 2 review + confirmation + BCB for the NEW assessment.

Uses application services (ConfirmationService) with explicit owner consents.
No fabricated data; the consents are the owner's advance authorization recorded
through the existing consent mechanism.
"""
from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from uuid import UUID

from sitewise.db.m2_session import m2_session_for
from sitewise.dependencies import get_persisted_business_context_service
from sitewise.project1.ai_processing_consent import (
    CONSENT_VERSION, PROVIDER, PURPOSE, QG_CONSENT_VERSION, QG_PURPOSE,
    build_consent, build_qg_consent)
from sitewise.project1.provider import ENDPOINT, MODEL
from sitewise.repositories.m2_repository import SqlModelM2Repository
from sitewise.services.confirmation_service import ConfirmationService
from sitewise.services.m2_service import M2Service

ROOT = __import__('pathlib').Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CPF_STAGE2_CONFIRM_20261208.json'

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
MK = UUID('90ad22e6-6e87-4da2-9f08-566cd048ae0c')
AID = UUID('be3c6847-9468-4b73-b39f-8214344afca1')


def main() -> int:
    result = {'contract_version': 'cpf-stage2-confirm/1',
              'marketplace_assessment_id': str(MK), 'm2_assessment_id': str(AID)}
    with m2_session_for(OWNER) as session:
        svc = M2Service(repository=SqlModelM2Repository(session))
        conf = ConfirmationService(repository=SqlModelM2Repository(session))
        state = svc.read_assessment(AID, OWNER)
        rev = state['assessment']['revision']
        result['revision'] = rev
        review = conf.record_review(AID, OWNER, rev, marketplace_assessment_id=MK)
        result['review'] = {k: v for k, v in review.items()
                            if k not in ('items', 'snapshot_json')}

        consent = build_consent(
            request=SimpleNamespace(granted=True, disclosure_version=CONSENT_VERSION,
                                    provider=PROVIDER, purpose=PURPOSE,
                                    endpoint=ENDPOINT, model=MODEL),
            endpoint=ENDPOINT, model=MODEL, owner_id=OWNER)
        consent_qg = build_qg_consent(
            request=SimpleNamespace(granted=True, disclosure_version=QG_CONSENT_VERSION,
                                    provider=PROVIDER, purpose=QG_PURPOSE,
                                    endpoint=ENDPOINT, model=MODEL),
            endpoint=ENDPOINT, model=MODEL, owner_id=OWNER)

        issues = [i for i in (review.get('issues') or []) if not i.get('resolved')]
        result['unresolved_issues'] = [i.get('id') or i.get('code') for i in issues]
        confirmed = conf.confirm(AID, OWNER, expected_revision=rev,
                                 acknowledged_issue_ids=[str(i.get('id')) for i in issues if i.get('id')],
                                 marketplace_assessment_id=MK,
                                 ai_processing=consent, ai_processing_qg=consent_qg)
        result['confirmation'] = {k: v for k, v in confirmed.items() if k != 'canonical_snapshot'}
        result['confirmation_id'] = str(confirmed.get('id'))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps({'revision': result['revision'],
                      'confirmation_id': result['confirmation_id'],
                      'unresolved_issues': result['unresolved_issues'],
                      'output': str(OUT)}, indent=2, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
