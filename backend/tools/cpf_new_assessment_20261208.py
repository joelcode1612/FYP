"""Create a brand-new assessment through the actual SiteWise application services.

Uses the same in-process services the HTTP routes use:
  - FavouriteRepository.create_or_get  (shortlist the property)
  - AssessmentService.create_or_resume (POST /assessments/)

This is NOT a direct SQL insert and NOT a reused historical assessment. The
property/assessment identity is fresh, so the Stage 4 Candidate C cloud
generation that follows can be proven against a new question pool.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from sqlmodel import Session

from sitewise.core.config import settings
from sitewise.db.analytics_session import analytics_engine
from sitewise.db.session import engine as app_engine
from sitewise.db.models.favourite_property import FavouriteProperty
from sitewise.repositories.favourite_repository import FavouriteRepository
from sitewise.services.assessment_service import AssessmentService

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'reports' / 'cp_report05_20261205' / 'CPF_NEW_ASSESSMENT_20261208.json'

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')  # jedthj-wm23
PROPERTY = 'EP-01051'  # Uptown Damansara Corner Mezzanine Shop Office, not previously assessed


def main() -> int:
    with Session(app_engine) as session, Session(analytics_engine) as analytics:
        fav_repo = FavouriteRepository(session)
        fav = FavouriteProperty(user_id=OWNER, property_id=PROPERTY)
        _, fav_created = fav_repo.create_or_get(fav)

        svc = AssessmentService(session, analytics)
        assessment, created = svc.create_or_resume(OWNER, PROPERTY)
        payload = svc.payload(assessment)

    result = {
        'contract_version': 'cpf-new-assessment/1',
        'created_at': datetime.now(timezone.utc).isoformat(),
        'entry_point': 'Application services: FavouriteRepository.create_or_get + AssessmentService.create_or_resume (POST /assessments/)',
        'owner_user_id': str(OWNER),
        'property_id': PROPERTY,
        'favourite_created': fav_created,
        'assessment_created': created,
        'assessment_id': str(assessment.assessment_id),
        'status': assessment.status,
        'payload': payload,
        'next': 'Stage 2 answer persistence -> confirmation/BCB -> Stage 4 Candidate C cloud QG with fingerprint verification',
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, ensure_ascii=False, default=str), encoding='utf-8')
    print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == '__main__':
    sys.exit(main())
