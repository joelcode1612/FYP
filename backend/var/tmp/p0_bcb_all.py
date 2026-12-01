"""§3 check 9 -- every openable report's section-02 state, from the route's own service."""
from __future__ import annotations
import json, os, re, sys
from pathlib import Path
from uuid import UUID
ROOT = Path(__file__).resolve().parents[2]
_ASSIGN = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$')
for line in (ROOT/'var'/'e2e'/'pg18'/'app_pg18.env').read_text(encoding='utf-8').splitlines():
    m=_ASSIGN.match(line.strip())
    if m: os.environ[m.group(1)]=m.group(2)
sys.path.insert(0,str(ROOT/'src'))
from sitewise.api.v1.report_business_description import get_report_business_description_service
from sitewise.dependencies import get_bcb_bindings_resolver_factory, get_persisted_business_context_service
import psycopg2
ACTOR=UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
svc=get_report_business_description_service(
    contexts=get_persisted_business_context_service(get_bcb_bindings_resolver_factory()))
c=psycopg2.connect(os.environ['DATABASE_URL'].replace('+psycopg2','')); c.autocommit=True; k=c.cursor()
k.execute("select email, role from public.users where user_id=%s",(str(ACTOR),))
email,role=k.fetchone()
k.execute("""select assessment_id, property_id from public.assessment
              where user_id=%s and property_selected_at is not null order by property_id""",(str(ACTOR),))
print(f"{'property':30} {'status':32} {'reason_code':34} rows")
for aid,pid in k.fetchall():
    b=svc.for_assessment(marketplace_assessment_id=aid,user_id=ACTOR,role=role,verified_email=email)
    print(f"{pid:30} {b['status']:32} {str(b['reason_code']):34} {len(b['rows'])}")
