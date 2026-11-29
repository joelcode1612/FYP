"""P4: can the persisted explanation legally be read through the production service?"""
import os, sys, json
from pathlib import Path

env_file = Path('var/e2e/pg18/app_pg18.env')
for line in env_file.read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    os.environ.setdefault(k.strip(), v.strip())
sys.path.insert(0, 'src')

from uuid import UUID
from sqlalchemy import create_engine
from sitewise.core.config import settings
from sitewise.api.v1.customer_questionnaire import build_ee01_service
from sitewise.project1.explanation_store import PostgresExplanationStore
from sitewise.services.explanation_read_service import ExplanationReadService

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
M2    = UUID('df15adf3-be2c-4751-86aa-78fda663cf93')
CAMP  = UUID('de3121ff-8e96-46dc-9330-1cc438b143a5')
SNAP  = UUID('dc726297-ff85-484c-b9b4-cece27763764')

print('ee01_explanation_enabled =', getattr(settings, 'ee01_explanation_enabled', 'n/a'))
ee01 = build_ee01_service(None)
store = PostgresExplanationStore(create_engine(settings.explanation_store_database_url.get_secret_value()))
svc = ExplanationReadService(ee01, store)

for q in ('Q01', 'Q02'):
    try:
        out = svc.read(ACTOR, M2, CAMP, SNAP, q)
        print(f'{q}: OK  result_id={out["result_id"]}')
        print('   validation_status =', out['validation_status'])
        print('   validation_rules  =', out['validation_rules'])
        print('   authority         =', out.get('authority'))
        print('   headline          =', (out.get('headline') or '')[:90])
        print('   insufficient      =', out.get('insufficient_evidence'))
    except Exception as exc:
        print(f'{q}: REFUSED  {type(exc).__name__}: {exc}')
