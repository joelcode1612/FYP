"""Stage 1 through the application's own services: save the property, start it.

Mirrors ``POST /saved-properties`` and ``POST /assessments`` exactly -- the same
``FavouriteRepository.create_or_get`` and ``AssessmentService.create_or_resume``
the routes call -- so the record this produces is indistinguishable from one the
UI would have created. It does not touch any stage-completion table.
"""
import sys
from pathlib import Path
from datetime import datetime, timezone
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sqlalchemy import create_engine, text
from sqlmodel import Session

from sitewise.core.config import settings
from sitewise.db.models.favourite_property import FavouriteProperty
from sitewise.repositories.favourite_repository import FavouriteRepository
from sitewise.services.assessment_service import AssessmentService

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
PROPERTY = 'MD-02817'

if 'project1_pg18_migrated_tests' not in settings.database_url:
    raise SystemExit('Refusing: unexpected database')

engine = create_engine(settings.database_url, hide_parameters=True,
                       pool_pre_ping=True, connect_args={'connect_timeout': 30})

with Session(engine) as app, Session(engine) as analytics:
    app.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    analytics.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})

    fav_repo = FavouriteRepository(app)
    already = fav_repo.get_by_user_and_property(ACTOR, PROPERTY)
    print('saved before:', already is not None)
    if already is None:
        fav, created = fav_repo.create_or_get(
            FavouriteProperty(user_id=ACTOR, property_id=PROPERTY,
                                  created_at=datetime.now(timezone.utc)))
        print('saved now   :', created, fav.favorite_id)
    app.commit()

    service = AssessmentService(app, analytics)
    assessment, created = service.create_or_resume(ACTOR, PROPERTY)
    print('assessment  :', assessment.assessment_id)
    print('created     :', created)
    print('property    :', assessment.property_id)
    print('selected_at :', assessment.property_selected_at)

engine.dispose()
