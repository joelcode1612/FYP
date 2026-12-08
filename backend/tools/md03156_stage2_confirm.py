"""Stage 2 review + confirmation + BCB construction for the MD-03156 assessment."""
from __future__ import annotations

import json
from types import SimpleNamespace
from uuid import UUID

from sitewise.db.m2_session import get_m2_engine, m2_session_for
from sitewise.dependencies import get_persisted_business_context_service
from sitewise.project1.ai_processing_consent import (
    CONSENT_VERSION, PROVIDER, PURPOSE, QG_CONSENT_VERSION, QG_PURPOSE,
    build_consent, build_qg_consent)
from sitewise.project1.provider import ENDPOINT, MODEL
from sitewise.repositories.m2_repository import SqlModelM2Repository
from sitewise.services.confirmation_service import ConfirmationService
from sitewise.services.m2_service import M2Service

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
MK = UUID('c019c67f-1bb9-4df1-8abe-09caa1b38912')
AID = UUID('58c02b83-a684-4f15-97c4-415c82169ae0')


def main() -> int:
    with m2_session_for(OWNER) as session:
        svc = M2Service(repository=SqlModelM2Repository(session))
        conf = ConfirmationService(repository=SqlModelM2Repository(session))
        state = svc.read_assessment(AID, OWNER)
        rev = state['assessment']['revision']
        print('reviewing revision', rev)
        review = conf.record_review(AID, OWNER, rev, marketplace_assessment_id=MK)
        print('review:', json.dumps({k: v for k, v in review.items()
                                     if k not in ('items', 'snapshot_json')}, default=str)[:600])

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
        print('unresolved issues:', [i.get('id') or i.get('code') for i in issues])
        result = conf.confirm(AID, OWNER, expected_revision=rev,
                              acknowledged_issue_ids=[str(i.get('id')) for i in issues if i.get('id')],
                              marketplace_assessment_id=MK,
                              ai_processing=consent, ai_processing_qg=consent_qg)
        print('confirmation:', json.dumps({k: v for k, v in result.items()
                                           if k != 'canonical_snapshot'}, default=str)[:800])
        print('CONFIRMATION_ID', result.get('id'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
