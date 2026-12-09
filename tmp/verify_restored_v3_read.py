"""Read-only probe: run the real Restored V3 review service against the live DB.

Selects only. `RestoredV3Review.read()` issues SELECTs and rolls back in a
finally block, so this never writes. It exercises the exact production chain:
context lookup -> integrity/binding checks -> node engine -> projection ->
explanation attachment (the step that used to raise UnboundLocalError).
"""
import json
import sys
import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from sitewise.core.config import settings
from sitewise.services.restored_v3_review import RestoredV3Review, ReviewRefused

ASSESSMENT = uuid.UUID('4b275bd3-1bab-49b7-97af-9eddb4e22581')
OWNER = uuid.UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')

engine = create_engine(settings.database_url)
with Session(engine) as session:
    service = RestoredV3Review(session)
    try:
        review = service.read(ASSESSMENT, OWNER)
    except ReviewRefused as refused:
        print(json.dumps({'outcome': 'REFUSED', 'code': refused.code,
                          'status': refused.status}, indent=2))
        sys.exit(0)

    findings = review.get('findings') or []
    objectives = review.get('objectives') or []
    permanent = [o for o in objectives if o.get('scope') == 'Permanent']
    explanations = review.get('explanations') or {}
    presentation = review.get('presentation') or {}
    print(json.dumps({
        'outcome': 'OK',
        'status': review.get('status'),
        'code': review.get('code'),
        'assessment_revision': review.get('assessment_revision'),
        'explanation_status': review.get('explanation_status', 'GENERATED'),
        'findings': [f.get('id') for f in findings],
        'finding_count': len(findings),
        'objective_count': len(objectives),
        'permanent_ids': [o.get('id') for o in permanent],
        'permanent_count': len(permanent),
        'explanations_generated': sorted(explanations.keys()),
        'presentation_metrics': presentation.get('metrics'),
        'presentation_permanent_ids': [p.get('id') for p in
                                       (presentation.get('permanent_objectives') or [])],
        'why_sample': (explanations.get('BP07') or {}).get('why_paragraphs'),
    }, indent=2, default=str))
