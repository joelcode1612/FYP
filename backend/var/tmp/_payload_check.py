import sys
from pathlib import Path
from uuid import UUID
sys.path.insert(0, 'src'); sys.path.insert(0, 'tools')
from serve_profile import load_environment
load_environment(Path('var/e2e/pg18/app_pg18.env'))
from sqlalchemy import create_engine, text
from sqlmodel import Session
from sitewise.core.config import settings
from sitewise.services.assessment_service import AssessmentService

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)
with Session(engine) as app, Session(engine) as analytics:
    app.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    analytics.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    svc = AssessmentService(app, analytics)
    for pid in ('MD-04816', 'MD-02817', 'MD-03578'):
        rec = svc.repo.get_by_user_and_property(ACTOR, pid)
        if rec is None:
            print(pid, 'no record'); continue
        p = svc.payload(rec)
        print(f"{pid}: completed={p['completed_stages']} percent={p['progress_percent']} current={p['current_stage']}")
engine.dispose()
