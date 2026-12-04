"""Why does project1_workflow.source() fail for this assessment? Read-only."""
import os, pathlib, sys, traceback, uuid

BACKEND = pathlib.Path(__file__).resolve().parents[2]
for line in (BACKEND/'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line=line.strip()
    if line and not line.startswith('#') and '=' in line:
        k,v=line.split('=',1); os.environ[k.strip()]=v.strip()
sys.path.insert(0, str(BACKEND/'src'))

from sitewise.db.models.user import User
from sitewise.dependencies import AuthenticatedUser
from sitewise.db.m2_session import m2_session_for
from sitewise.api.v1 import project1_workflow

OWNER = uuid.UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
profile = User(user_id=OWNER, email='tabhello1612@gmail.com', role='entrepreneur', account_status='active')
actor = AuthenticatedUser(token=None, profile=profile)

with m2_session_for(OWNER) as session:
    try:
        packet = project1_workflow.source(session, actor, uuid.UUID('15ad0136-6b51-4ce7-aeb8-762f7db41119'), 37)
        print('OK keys:', sorted(packet)[:15])
        print('confirmed:', packet.get('confirmed'), 'schema:', packet.get('schema_version'))
    except Exception:
        traceback.print_exc()
