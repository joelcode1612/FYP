import os,sys,json,time
from pathlib import Path
import psycopg2
from dotenv import dotenv_values
BACKEND=Path(__file__).resolve().parents[1]
def wait(t=150):
    end=time.time()+t
    while time.time()<end:
        try:
            c=psycopg2.connect('postgresql://postgres@127.0.0.1:5544/project1_pg18_migrated_tests',connect_timeout=3);c.close();return True
        except Exception: time.sleep(2)
    return False
if not wait(): sys.exit(2)
cfg=dotenv_values(str(BACKEND/'var/e2e/pg18/app_pg18.env'))
for raw in (BACKEND/'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line=raw.strip()
    if not line or line.startswith('#') or '=' not in line: continue
    k,v=line.split('=',1); os.environ.setdefault(k.strip(),v.strip().strip('"').strip("'"))
os.environ['SITEWISE_TEST_ISOLATION']='off'
sys.path.insert(0,str(BACKEND/'src')); sys.path.insert(0,str(BACKEND))
from sqlalchemy import create_engine
from sitewise.core.config import settings
from sitewise.project1 import qg_authorization as qa
OWNER='32ef694a-69b0-4863-a77f-b9cf6c056b56'; ASSESS='1ec3e873-265d-4c45-a4ed-1a121bfd66c5'; CONF='55587f34-2ace-4a61-b0a7-df7a9f2bbb61'
O3='971f364f-d280-4b22-8621-6f75bce6ae84'; EEB='4413a84f-b590-4e10-938d-adadbce4da78'
eng=create_engine(settings.m2_database_url.get_secret_value(), future=True)
for label,dec in (('O3',O3),('eeb89e19',EEB)):
    st=qa.recovery_state(eng, actor_id=OWNER, assessment_id=ASSESS, confirmation_id=CONF, assessment_revision=24, objective_decision_id=dec)
    print(label, 'blocked_by=',st['blocked_by'],'can_request=',st['can_request'],'prior=',st['prior_authorization_id'],'exception=',st['recovery_exception_id'])
