import os, sys, time, json
from pathlib import Path
import psycopg2
from dotenv import dotenv_values
BACKEND=Path(__file__).resolve().parents[1]
cfg=dotenv_values(str(BACKEND/'var/e2e/pg18/app_pg18.env'))
ADMIN='postgresql://postgres@127.0.0.1:5544/project1_pg18_migrated_tests'

def wait_pg(timeout=150):
    end=time.time()+timeout
    last=None
    while time.time()<end:
        try:
            c=psycopg2.connect(ADMIN, connect_timeout=3); c.close(); return True
        except Exception as e:
            last=e; time.sleep(2)
    print('PG NOT READY:', last); return False

if not wait_pg():
    sys.exit(2)
print('PG ready')

# 1. apply migration (idempotent)
sql=(BACKEND/'migrations/m2/20261126_01_qg_recovery_exception.sql').read_text(encoding='utf-8')
c=psycopg2.connect(ADMIN); c.autocommit=False; cur=c.cursor()
try:
    cur.execute(sql); c.commit(); print('MIGRATION APPLIED')
    for n in c.notices: print('NOTICE:', n.strip())
except Exception as e:
    c.rollback(); print('MIGRATION FAILED:', type(e).__name__, e); raise
finally:
    c.close()

# 2. verify as the owner-bound M2 principal
for raw in (BACKEND/'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line=raw.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
os.environ['SITEWISE_TEST_ISOLATION']='off'
sys.path.insert(0,str(BACKEND/'src')); sys.path.insert(0,str(BACKEND))
from sqlalchemy import create_engine, text
from sitewise.core.config import settings
from sitewise.repositories.m2_context_bindings import bind_restricted_principal
from sitewise.project1 import qg_authorization as qa

OWNER='32ef694a-69b0-4863-a77f-b9cf6c056b56'
ASSESS='1ec3e873-265d-4c45-a4ed-1a121bfd66c5'; CONF='55587f34-2ace-4a61-b0a7-df7a9f2bbb61'
O3_PRIOR='64412bbe-477a-4ff1-8200-34e7296a682c'; O3_DECISION='971f364f-d280-4b22-8621-6f75bce6ae84'
EEB_PRIOR='b77852d8-9aea-4dba-992e-5fec85bcc8e1'; EEB_DECISION='4413a84f-b590-4e10-938d-adadbce4da78'
eng=create_engine(settings.m2_database_url.get_secret_value(), future=True)
print('\n== exception rows visible to owner (RLS) ==')
with eng.connect() as cn:
    bind_restricted_principal(cn, OWNER)
    rs=cn.execute(text("""select exception_id, objective_id, prior_authorization_id,
        max_additional_attempts, authorized_by, revoked_at, left(reason,50) reason
        from public.m2_qg_recovery_exceptions order by created_at""")).mappings().all()
    for r in rs: print(dict(r))
    print('count', len(rs))
    ex=qa._recovery_exception(cn, assessment_id=ASSESS, objective_id='O3',
        objective_decision_id=O3_DECISION, prior_authorization_id=O3_PRIOR)
    print('helper O3 ->', ('FOUND '+str(ex['exception_id'])) if ex else 'NONE')
    ex2=qa._recovery_exception(cn, assessment_id=ASSESS,
        objective_id='proposal:eeb89e19-2a2a-5ea0-95c7-bb90840eddf5',
        objective_decision_id=EEB_DECISION, prior_authorization_id=EEB_PRIOR)
    print('helper eeb89e19 ->', 'FOUND' if ex2 else 'NONE (correct: no exception)')
    cn.rollback()

print('\n== recovery_state O3 (no fresh grant yet) ==')
print(json.dumps({k:str(v) for k,v in qa.recovery_state(eng, actor_id=OWNER, assessment_id=ASSESS,
    confirmation_id=CONF, assessment_revision=24, objective_decision_id=O3_DECISION).items()}, indent=2))
print('\n== recovery_state eeb89e19 (general policy must refuse chain) ==')
print(json.dumps({k:str(v) for k,v in qa.recovery_state(eng, actor_id=OWNER, assessment_id=ASSESS,
    confirmation_id=CONF, assessment_revision=24, objective_decision_id=EEB_DECISION).items()}, indent=2))
