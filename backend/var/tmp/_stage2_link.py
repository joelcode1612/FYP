"""Stage 2 setup: resolve the M2 assessment for a marketplace assessment.

Calls the same ``AssessmentLinkService.resolve`` the
``POST /m2/assessments/by-marketplace/{id}/link`` route calls, so the link is the
one the UI would have created. Creates no CQ campaign and no research artefact.
"""
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, 'src')
sys.path.insert(0, 'tools')

from serve_profile import load_environment

load_environment(Path('var/e2e/pg18/app_pg18.env'))

from sqlalchemy import create_engine, text
from sqlmodel import Session

from sitewise.core.config import settings
from sitewise.db.m2_session import get_m2_engine
from sitewise.services.assessment_link_service import AssessmentLinkService

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
MP = UUID('cde6930b-e893-45c1-b153-4d59e0e91667')

engine = create_engine(settings.database_url, hide_parameters=True,
                       pool_pre_ping=True, connect_args={'connect_timeout': 30})

with Session(engine) as s:
    s.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    email = s.execute(text('SELECT email FROM public.users WHERE user_id = :u'),
                      {'u': str(ACTOR)}).scalar()
    print('email:', email)
    result = AssessmentLinkService(
        marketplace_engine=engine, m2_engine=get_m2_engine()).resolve(
        marketplace_assessment_id=MP, user_id=ACTOR,
        verified_email=email, create_if_missing=True)
    for key, value in result.as_dict().items():
        print(f'{key:>26}: {value}')

engine.dispose()
