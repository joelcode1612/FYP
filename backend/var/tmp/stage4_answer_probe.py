"""Which saved answer fails M2 validation? Read-only."""
import os, pathlib, sys, uuid
BACKEND = pathlib.Path(__file__).resolve().parents[2]
for line in (BACKEND/'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line=line.strip()
    if line and not line.startswith('#') and '=' in line:
        k,v=line.split('=',1); os.environ[k.strip()]=v.strip()
sys.path.insert(0, str(BACKEND/'src'))

import sitewise.project1.projection as proj
orig = proj.validate_m2_answer
def traced(item, state, value):
    try:
        return orig(item, state, value)
    except Exception as exc:
        print(f'FAILED item={item.get("item_key")!r} state={state!r} value={value!r}')
        print(f'  options={item.get("options")!r} answer_kind={item.get("answer_kind")!r}')
        raise
proj.validate_m2_answer = traced

from sitewise.db.models.user import User
from sitewise.dependencies import AuthenticatedUser
from sitewise.db.m2_session import m2_session_for
from sitewise.api.v1 import project1_workflow
OWNER = uuid.UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
actor = AuthenticatedUser(token=None, profile=User(user_id=OWNER, email='t@e.com', role='entrepreneur', account_status='active'))
with m2_session_for(OWNER) as s:
    try:
        project1_workflow.source(s, actor, uuid.UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119'), 37)
        print('source OK')
    except Exception as exc:
        print('->', type(exc).__name__, exc)
