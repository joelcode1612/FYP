"""Create one assessment and carry it through Stage 1-2 in one run.

Steps, each through the application's own service the corresponding route calls:

  1. save the property        FavouriteRepository.create_or_get
  2. create the assessment    AssessmentService.create_or_resume
  3. resolve the M2 record    AssessmentLinkService.resolve
  4. save the 19 answers      M2Service.update_answer
  5. review + confirm         ConfirmationService.record_review / confirm
  6. build the business ctx   PersistedBusinessContextService.construct_and_save

It grants no AI-processing permission: both consent blocks are built from
``request=None``, so the snapshot records the absence of that grant.

Usage: python var/tmp/_run_assessment.py <PROPERTY_ID>
"""
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sqlalchemy import create_engine, text
from sqlmodel import Session

from sitewise.core.config import settings
from sitewise.db.m2_session import get_m2_engine, m2_session_for
from sitewise.db.models.favourite_property import FavouriteProperty
from sitewise.dependencies import get_persisted_business_context_service
from sitewise.domain import rbac
from sitewise.project1.ai_processing_consent import build_consent, build_qg_consent
from sitewise.project1.provider import ENDPOINT, MODEL
from sitewise.repositories.favourite_repository import FavouriteRepository
from sitewise.repositories.m2_context_bindings import M2ContextBindings
from sitewise.repositories.m2_repository import SqlModelM2Repository
from sitewise.services.assessment_link_service import AssessmentLinkService
from sitewise.services.assessment_service import AssessmentService
from sitewise.services.confirmation_service import ConfirmationService
from sitewise.services.m2_service import M2Service
from sitewise.services.ports.business_context_store_port import ContextActor, ContextSelection

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
PROPERTY = sys.argv[1] if len(sys.argv) > 1 else 'MD-04816'

if 'project1_pg18_migrated_tests' not in settings.database_url:
    raise SystemExit('Refusing: unexpected database')

GEO_BY_STATE = {
    'Johor': ('Johor', 'MY-ADM1-1'),
    'Pulau Pinang': ('Pulau Pinang', 'MY-ADM1-7'),
    'Selangor': ('Selangor', 'MY-ADM1-10'),
    'W.P. Kuala Lumpur': ('W.P. Kuala Lumpur', 'MY-ADM1-14'),
}

engine = create_engine(settings.database_url, hide_parameters=True,
                       pool_pre_ping=True, connect_args={'connect_timeout': 30})

# -- 1-2: property + assessment ---------------------------------------------
with Session(engine) as app, Session(engine) as analytics:
    app.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    analytics.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})

    state = app.execute(text('SELECT state FROM fyp.catalogue_properties WHERE id = :p'),
                        {'p': PROPERTY}).scalar()
    if state not in GEO_BY_STATE:
        raise SystemExit(f'No verified GEO area for state {state!r}')
    jurisdiction, area_ref = GEO_BY_STATE[state]
    print(f'property {PROPERTY} in {state} -> {area_ref}')

    fav_repo = FavouriteRepository(app)
    if fav_repo.get_by_user_and_property(ACTOR, PROPERTY) is None:
        fav_repo.create_or_get(FavouriteProperty(
            user_id=ACTOR, property_id=PROPERTY,
            created_at=datetime.now(timezone.utc)))
    app.commit()

    service = AssessmentService(app, analytics)
    assessment, created = service.create_or_resume(ACTOR, PROPERTY)
    MP = assessment.assessment_id
    print(f'assessment {MP} (created={created})')

# -- 3: M2 record ------------------------------------------------------------
with Session(engine) as s:
    s.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    email = s.execute(text('SELECT email FROM public.users WHERE user_id = :u'),
                      {'u': str(ACTOR)}).scalar()
    link = AssessmentLinkService(marketplace_engine=engine, m2_engine=get_m2_engine()).resolve(
        marketplace_assessment_id=MP, user_id=ACTOR,
        verified_email=email, create_if_missing=True)
    M2 = UUID(str(link.as_dict()['m2_assessment_id']))
    print(f'm2 {M2}')

# -- 4-5: answers, review, confirm ------------------------------------------
ANSWERS = [
    ('M2V2-01', {'jurisdiction': jurisdiction, 'area_ref': area_ref,
                 'catalogue_version': 'GEO_V1'}),
    ('M2V2-02', 'HYBRID'),
    ('M2V2-03', ['COFFEE', 'NON_COFFEE', 'BAKED_GOODS', 'LIGHT_MEALS']),
    ('M2V2-04', ['OFFICE_WORKERS', 'VISITORS', 'REMOTE_WORKERS']),
    ('M2V2-05', 'OFFICE_WORKERS'),
    ('M2V2-06', 'QUALITY'),
    ('M2V2-07', 'QUICK_PURCHASE'),
    ('M2V2-08', ['PERSONAL_OBSERVATION', 'INFORMAL_FEEDBACK']),
    ('M2V2-09', ['CONCEPT_INTEREST', 'PRODUCT_PREFERENCE', 'PRICE_ACCEPTABILITY']),
    ('M2V2-10', 'PRICE_ACCEPTABILITY'),
    ('M2V2-11', 'VALIDATE_CHOICE'),
    ('M2V2-12', {'review_status': 'CONFIRMED'}),
    ('M2V2-13', {
        'categories': ['COFFEE', 'BAKED_GOODS', 'LIGHT_MEALS'],
        'products': [
            {'name': 'Flat White', 'category': 'COFFEE'},
            {'name': 'Butter Croissant', 'category': 'BAKED_GOODS'},
            {'name': 'Chicken Mayo Sandwich', 'category': 'LIGHT_MEALS'},
        ]}),
    ('M2V2-14', {'decision': 'PRICED', 'product_ref': 'Flat White',
                 'size_quantity': '12 oz', 'amount_myr': '12.00'}),
    ('M2V2-15', ['DINE_IN', 'TAKEAWAY']),
    ('M2V2-16', {'features': ['QUIET_WORK_SPACE', 'SOCIAL_SEATING']}),
    ('M2V2-17', {'segments': [
        {'group': 'OFFICE_WORKERS',
         'description': 'Office staff within walking distance wanting a quick coffee and a light lunch.'},
        {'group': 'VISITORS',
         'description': 'Shoppers passing the unit who take a break between errands.'},
        {'group': 'REMOTE_WORKERS',
         'description': 'Freelancers and students needing a table, power and a quiet hour.'},
    ]}),
    ('M2V2-18', {'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
                 'hypothesis_text': 'Nearby visitors will pay RM 12 for a 12 oz flat white '
                                    'if it is served within three minutes with seating available.'}),
    ('M2V2-19', {'stage': 'PLANNING'}),
]

with m2_session_for(ACTOR) as session:
    repo = SqlModelM2Repository(session)
    m2 = M2Service(repository=repo)
    confirmation = ConfirmationService(repository=repo)

    for key, value in ANSWERS:
        revision = m2.read_assessment(M2, ACTOR)['assessment']['revision']
        m2.update_answer(M2, ACTOR, expected_revision=revision, item_key=key,
                         state='ANSWERED', value=value,
                         marketplace_assessment_id=MP)

    revision = m2.read_assessment(M2, ACTOR)['assessment']['revision']
    confirmation.record_review(M2, ACTOR, revision, marketplace_assessment_id=MP)
    result = confirmation.confirm(
        M2, ACTOR, expected_revision=revision, acknowledged_issue_ids=[],
        marketplace_assessment_id=MP,
        ai_processing=build_consent(request=None, endpoint=ENDPOINT,
                                    model=MODEL, owner_id=ACTOR),
        ai_processing_qg=build_qg_consent(request=None, endpoint=ENDPOINT,
                                          model=MODEL, owner_id=ACTOR))
    print(f'confirmed at revision {revision}')

# -- 6: business context -----------------------------------------------------
with Session(engine) as s:
    s.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    role = s.execute(text('SELECT role FROM public.users WHERE user_id = :u'),
                     {'u': str(ACTOR)}).scalar()
    conf_id = s.execute(text(
        'SELECT id FROM public.m2_confirmation_snapshots WHERE assessment_id = :m '
        'ORDER BY created_at DESC LIMIT 1'), {'m': str(M2)}).scalar()

ctx = get_persisted_business_context_service(
    resolver_factory=M2ContextBindings).construct_and_save(
    ContextSelection(M2, conf_id, revision, None),
    ContextActor(ACTOR, rbac.canonical_role(role)), None)
print(f'context {ctx.get("context_id")} ({ctx.get("lifecycle_status")})')

print(f'\nRESULT property={PROPERTY} marketplace={MP} m2={M2} '
      f'confirmation={conf_id} revision={revision}')
engine.dispose()
