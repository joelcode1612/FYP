import json
import sys

sys.path.insert(0, 'src')

from sqlalchemy import create_engine, text

from sitewise.core.config import settings

A = '696d4b6c-f035-4c95-a2b4-d41aecdf5d40'
e = create_engine(settings.database_url)

with e.connect() as c:
    rows = c.execute(text("""
        select a.authorization_id, a.objective_id,
               r.receipt_json->>'reason' reason,
               r.receipt_json->'execution' execution,
               r.receipt_json->>'validation_result' validation
        from public.m2_qg_authorizations a
        join public.m2_qg_v7_runs r on r.qg_authorization_id=a.authorization_id
        where a.assessment_id=:a
          and coalesce(r.receipt_json->>'reason','') like '%MODEL_MISMATCH%'
        """), {'a': A}).mappings().all()

print(f'{len(rows)} model-mismatch runs\n')
for r in rows:
    ex = r['execution']
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except Exception:
            pass
    print(f"auth {str(r['authorization_id'])[:8]}  {r['objective_id']}  reason={r['reason']}")
    if isinstance(ex, dict):
        for k in ('model', 'requested_model', 'reported_model', 'provider_model',
                  'endpoint', 'http_status', 'error', 'detail'):
            if k in ex:
                print(f'    {k}: {str(ex[k])[:200]}')
    print(f"    validation: {r['validation']}")
    print()

# What model identity is configured now?
from sitewise.services.qg_v7_generation import ALLOWED_MODELS, default_qg_model
print('ALLOWED_MODELS  :', ALLOWED_MODELS)
print('default_qg_model:', default_qg_model())
from sitewise.core.config import settings as s
print('identity exception flag:', getattr(s, 'tokenharbor_model_identity_exception', 'n/a'))
