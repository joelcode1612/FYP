import json, os, pathlib, sys, uuid
BACKEND = pathlib.Path(__file__).resolve().parents[2]
for line in (BACKEND/'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8', errors='replace').splitlines():
    line=line.strip()
    if line and not line.startswith('#') and '=' in line:
        k,v=line.split('=',1); os.environ[k.strip()]=v.strip()
sys.path.insert(0, str(BACKEND/'src'))
from fastapi.testclient import TestClient
from sitewise.db.models.user import User
from sitewise.dependencies import AuthenticatedUser, get_active_user, get_current_user
from sitewise.main import app
OWNER=uuid.UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
actor=AuthenticatedUser(token=None, profile=User(user_id=OWNER,email='t@e.com',role='entrepreneur',account_status='active'))
app.dependency_overrides[get_active_user]=lambda: actor
app.dependency_overrides[get_current_user]=lambda: actor
c=TestClient(app)
A='15ad0136-6b51-4ce7-aeb8-762f7db41119'
b=c.get(f'/api/v1/project1-workflow/assessments/{A}/stage5/composed-questionnaire?expected_revision=37&confirmation_id=b2fffe21-d77a-4cd5-b54a-c475eee8dd66').json()
print('item keys:', sorted(b['items'][0]))
for i,it in enumerate(b['items'],1):
    print(i, '|', it.get('section'), '|', it.get('item_id') or it.get('question_id') or it.get('key'), '|', str(it.get('stem') or it.get('question'))[:60])
