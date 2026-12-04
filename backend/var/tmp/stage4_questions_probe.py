"""How many questions does Stage 4/5 see, and through which read? Read-only."""
import json, os, pathlib, sys, uuid, types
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
A='15ad0136-6b51-4ce7-aeb8-762f7db41119'; R=37; CF='b2fffe21-d77a-4cd5-b54a-c475eee8dd66'
url=f'/api/v1/project1-workflow/assessments/{A}/stage5/composed-questionnaire?expected_revision={R}&confirmation_id={CF}'
r=c.get(url); print('composed-questionnaire HTTP', r.status_code)
b=r.json()
if isinstance(b.get('detail'),dict):
    print(' detail:', json.dumps(b['detail'])[:300])
else:
    for k,v in b.items():
        if isinstance(v,list): print(f' {k}: {len(v)}')
    qs=b.get('questions') or b.get('items') or []
    for q in qs[:12]:
        print('  -', q.get('question_id') or q.get('id'), str(q.get('origin'))[:12], str(q.get('stem'))[:50])
r2=c.get(f'/api/v1/m2/assessments/{A}/qg-candidates'); print('qg-candidates HTTP', r2.status_code)
