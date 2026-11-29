"""One O3 recovery attempt, idempotent on the authorization and the grant."""
import json, os, sys, time, types, uuid
from pathlib import Path
import psycopg2
from dotenv import dotenv_values
BACKEND=Path(__file__).resolve().parents[1]
cfg=dotenv_values(str(BACKEND/'var/e2e/pg18/app_pg18.env'))
def wait_pg(timeout=150):
    end=time.time()+timeout; last=None
    while time.time()<end:
        try:
            c=psycopg2.connect('postgresql://postgres@127.0.0.1:5544/project1_pg18_migrated_tests', connect_timeout=3); c.close(); return True
        except Exception as e:
            last=e; time.sleep(2)
    print('PG NOT READY:', last); return False
if not wait_pg(): sys.exit(2)
print('PG ready')
for raw in (BACKEND/'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line=raw.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
os.environ['SITEWISE_TEST_ISOLATION']='off'
sys.path.insert(0,str(BACKEND/'src')); sys.path.insert(0,str(BACKEND))
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sitewise.core.config import settings
from sitewise.dependencies import require_entrepreneur
from sitewise.main import app
from sitewise.repositories.m2_context_bindings import bind_restricted_principal
from sitewise.project1 import qg_authorization as qa

ACTOR='32ef694a-69b0-4863-a77f-b9cf6c056b56'
ASSESS='1ec3e873-265d-4c45-a4ed-1a121bfd66c5'; CONF='55587f34-2ace-4a61-b0a7-df7a9f2bbb61'
PROPOSAL='91d9da52-8c49-5c32-871b-3bdab7cf3623'; RECOVERY_OF='64412bbe-477a-4ff1-8200-34e7296a682c'
O3_DECISION='971f364f-d280-4b22-8621-6f75bce6ae84'
eng=create_engine(settings.m2_database_url.get_secret_value(), future=True)
with eng.connect() as c:
    bind_restricted_principal(c, ACTOR)
    CTX=c.execute(text("select context_id::text from public.m2_business_contexts where assessment_id=:a order by created_at desc limit 1"),{'a':ASSESS}).scalar()
    c.rollback()
print('CTX', CTX)
st=qa.recovery_state(eng, actor_id=ACTOR, assessment_id=ASSESS, confirmation_id=CONF,
                     assessment_revision=24, objective_decision_id=O3_DECISION)
print('RECOVERY_STATE', json.dumps({k:str(v) for k,v in st.items()}))
assert st['blocked_by'] in (None, 'QG_RECOVERY_CONSENT_REQUIRED'), st['blocked_by']

user=types.SimpleNamespace(user_id=uuid.UUID(ACTOR), role='ENTREPRENEUR', account_status='ACTIVE', token=None, profile=None)
app.dependency_overrides[require_entrepreneur]=lambda: user
client=TestClient(app)
base=f'/api/v1/m2/assessments/{ASSESS}'

if not st['consent_grant_available']:
    r=client.get(f'{base}/qg-consents/current', params={'proposal_id':PROPOSAL})
    disc=(r.json() or {}).get('disclosure') or {}
    print('disclosure', r.status_code, disc.get('contract_version'), disc.get('model'))
    grant={'proposal_id':PROPOSAL,'context_id':CTX,'prompt_key':'QG_FIXED_OPTION','request_id':str(uuid.uuid4()),
           'granted':True,'disclosure_version':disc.get('contract_version'),'provider':disc.get('provider'),
           'purpose':disc.get('purpose'),'endpoint':disc.get('endpoint'),'model':disc.get('model')}
    r=client.post(f'{base}/qg-consents', json=grant); b=r.json()
    print('grant', r.status_code, 'granted=', b.get('granted'), 'idempotent=', b.get('idempotent'),
          'consent=', ((b.get('consent') or {}).get('consent_id') or '')[:8])
    if not b.get('granted'): print(json.dumps(b)[:800]); sys.exit(3)
else:
    print('grant: reusing an existing unconsumed grant')

payload={'confirmation_id':CONF,'context_id':CTX,'proposal_id':PROPOSAL,'recovery_of':RECOVERY_OF,'response_format':'SINGLE_CHOICE'}
r=client.post(f'{base}/qg-candidates/generate', json=payload)
print('\nGENERATE_STATUS', r.status_code)
out=r.json()
for k in ('outcome','dispatched','candidate_id','candidate_state','candidate_persisted','candidate_already_existed','authorization_id','response_format','authorization_consumed','abstention_reason'):
    if k in out: print(f'{k:24}', out[k])
if out.get('detail'): print('DETAIL', json.dumps(out['detail'])[:1000])
print('QUESTION', out.get('question'))
print('RESPONSE_CODES', out.get('response_codes'))
print('EXECUTION', json.dumps(out.get('execution') or {}))
print('PROVIDER_EXECUTION', json.dumps(out.get('provider_execution') or {})[:500])
print('ENVELOPE_START'); print(json.dumps(out, default=str)[:7000]); print('ENVELOPE_END')
