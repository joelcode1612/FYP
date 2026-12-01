"""Complete Stage 2 for one assessment through the application's own services.

Saves every item the form would save (same ``M2Service.update_answer`` the
``PUT /m2/assessments/{id}/answers/{key}`` route calls), records the declaration
review, then confirms. It does NOT grant AI-processing consent: ``build_consent``
is called with ``request=None`` so the snapshot records the *absence* of that
permission, exactly as it would if the owner had left the box unticked.

The answers below are a coherent placeholder concept for this property. They are
not the owner's own facts and are listed back for correction.
"""
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sitewise.core.config import settings
from sitewise.db.m2_session import m2_session_for
from sitewise.project1.ai_processing_consent import build_consent, build_qg_consent
from sitewise.project1.provider import ENDPOINT, MODEL
from sitewise.repositories.m2_repository import SqlModelM2Repository
from sitewise.services.confirmation_service import ConfirmationService
from sitewise.services.m2_service import M2Service

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
MP = UUID('cde6930b-e893-45c1-b153-4d59e0e91667')
M2 = UUID('428df6ab-d82a-4948-b3c5-10c42086f91c')

if 'project1_pg18_migrated_tests' not in settings.database_url:
    raise SystemExit('Refusing: unexpected database')

GEO_KUALA_LUMPUR = {
    'jurisdiction': 'W.P. Kuala Lumpur',
    'area_ref': 'MY-ADM1-14',
    'catalogue_version': 'GEO_V1',
}

ANSWERS = [
    ('M2V2-01', 'ANSWERED', GEO_KUALA_LUMPUR),
    ('M2V2-02', 'ANSWERED', 'HYBRID'),
    ('M2V2-03', 'ANSWERED', ['COFFEE', 'NON_COFFEE', 'BAKED_GOODS', 'LIGHT_MEALS']),
    ('M2V2-04', 'ANSWERED', ['OFFICE_WORKERS', 'VISITORS', 'REMOTE_WORKERS']),
    ('M2V2-05', 'ANSWERED', 'OFFICE_WORKERS'),
    ('M2V2-06', 'ANSWERED', 'QUALITY'),
    ('M2V2-07', 'ANSWERED', 'QUICK_PURCHASE'),
    ('M2V2-08', 'ANSWERED', ['PERSONAL_OBSERVATION', 'INFORMAL_FEEDBACK']),
    ('M2V2-09', 'ANSWERED', ['CONCEPT_INTEREST', 'PRODUCT_PREFERENCE', 'PRICE_ACCEPTABILITY']),
    ('M2V2-10', 'ANSWERED', 'PRICE_ACCEPTABILITY'),
    ('M2V2-11', 'ANSWERED', 'VALIDATE_CHOICE'),
    ('M2V2-12', 'ANSWERED', {'review_status': 'CONFIRMED'}),
    ('M2V2-13', 'ANSWERED', {
        'categories': ['COFFEE', 'BAKED_GOODS', 'LIGHT_MEALS'],
        'products': [
            {'name': 'Flat White', 'category': 'COFFEE'},
            {'name': 'Butter Croissant', 'category': 'BAKED_GOODS'},
            {'name': 'Chicken Mayo Sandwich', 'category': 'LIGHT_MEALS'},
        ],
    }),
    ('M2V2-14', 'ANSWERED', {
        'decision': 'PRICED',
        'product_ref': 'Flat White',
        'size_quantity': '12 oz',
        'amount_myr': '12.00',
    }),
    ('M2V2-15', 'ANSWERED', ['DINE_IN', 'TAKEAWAY']),
    ('M2V2-16', 'ANSWERED', {'features': ['QUIET_WORK_SPACE', 'SOCIAL_SEATING']}),
    ('M2V2-17', 'ANSWERED', {'segments': [
        {'group': 'OFFICE_WORKERS',
         'description': 'Office staff within walking distance wanting a quick mid-morning coffee and a light lunch.'},
        {'group': 'VISITORS',
         'description': 'Shoppers at the mall taking a break between errands.'},
        {'group': 'REMOTE_WORKERS',
         'description': 'Freelancers and students needing a table, power and a quiet hour.'},
    ]}),
    ('M2V2-18', 'ANSWERED', {
        'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
        'hypothesis_text': 'Mall visitors on level 2 will pay RM 12 for a 12 oz flat white '
                           'if it is served within three minutes and seating is available.',
    }),
    ('M2V2-19', 'ANSWERED', {'stage': 'PLANNING'}),
]

with m2_session_for(ACTOR) as session:
    repo = SqlModelM2Repository(session)
    m2 = M2Service(repository=repo)
    confirmation = ConfirmationService(repository=repo)

    for key, state, value in ANSWERS:
        revision = m2.read_assessment(M2, ACTOR)['assessment']['revision']
        m2.update_answer(M2, ACTOR, expected_revision=revision, item_key=key,
                         state=state, value=value, marketplace_assessment_id=MP)
        print(f'  saved {key:<8} at revision {revision}')

    revision = m2.read_assessment(M2, ACTOR)['assessment']['revision']
    confirmation.record_review(M2, ACTOR, revision, marketplace_assessment_id=MP)
    print(f'  reviewed at revision {revision}')

    result = confirmation.confirm(
        M2, ACTOR, expected_revision=revision, acknowledged_issue_ids=[],
        marketplace_assessment_id=MP,
        ai_processing=build_consent(request=None, endpoint=ENDPOINT,
                                    model=MODEL, owner_id=ACTOR),
        ai_processing_qg=build_qg_consent(request=None, endpoint=ENDPOINT,
                                          model=MODEL, owner_id=ACTOR),
    )
    print('  confirmed:', result.get('confirmation_id'))
    print('  revision :', result.get('assessment_revision'))
    print('  ai consent:', (result.get('snapshot') or {}).get('ai_processing', {}).get('decision'))
