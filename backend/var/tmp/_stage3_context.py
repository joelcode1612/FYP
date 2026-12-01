"""Stage 3 prep: build the business context for a confirmed declaration.

Calls the same ``PersistedBusinessContextService.construct_and_save`` the
``POST /m2/assessments/{id}/business-context`` route calls, with the same actor
derivation. The packet is derived from the confirmed declaration; nothing here
decides anything.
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
from sitewise.dependencies import get_persisted_business_context_service
from sitewise.repositories.m2_context_bindings import M2ContextBindings
from sitewise.services.ports.business_context_store_port import ContextActor, ContextSelection

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
M2 = UUID('428df6ab-d82a-4948-b3c5-10c42086f91c')
CONFIRMATION = UUID('35a658ff-68b6-4675-8cb7-b9e631dc3504')
REVISION = 19

if 'project1_pg18_migrated_tests' not in settings.database_url:
    raise SystemExit('Refusing: unexpected database')

engine = create_engine(settings.database_url, hide_parameters=True, pool_pre_ping=True)
with Session(engine) as s:
    s.execute(text('SET project1.actor_id = :a'), {'a': str(ACTOR)})
    role = s.execute(text('SELECT role FROM public.users WHERE user_id = :u'),
                     {'u': str(ACTOR)}).scalar()
print('role:', role)

from sitewise.domain import rbac

service = get_persisted_business_context_service(resolver_factory=M2ContextBindings)
result = service.construct_and_save(
    ContextSelection(M2, CONFIRMATION, REVISION, None),
    ContextActor(ACTOR, rbac.canonical_role(role)),
    None,
)
for key in ('context_id', 'contract_version', 'replayed', 'packet_hash',
            'confirmation_id', 'assessment_revision', 'lifecycle_status'):
    if key in result:
        print(f'{key:>22}: {result[key]}')

engine.dispose()
