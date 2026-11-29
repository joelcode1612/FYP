import os, json, sys
sys.path.insert(0, 'src')
env = {}
for line in open('var/e2e/pg18/app_pg18.env', encoding='utf-8'):
    line = line.strip()
    if not line or line.startswith('#') or '=' not in line:
        continue
    k, v = line.split('=', 1)
    env[k.strip()] = v.strip()
os.environ.update(env)

from sqlalchemy import create_engine
from sitewise.services.ee01_service import Ee01Service
from uuid import UUID

ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')
engine = create_engine(env['EE01_DATABASE_URL'], poolclass=__import__('sqlalchemy').pool.NullPool)
svc = Ee01Service(engine)

for aid in ['df15adf3-be2c-4751-86aa-78fda663cf93',
            '1ec3e873-265d-4c45-a4ed-1a121bfd66c5',
            '8244699e-36d1-4274-abde-45a6f89c94bc',
            '53ca2f95-004f-4c83-937c-bfb0ddb6d6a3']:
    try:
        b = svc.explanation_binding(ACTOR, UUID(aid))
        print(f"\n{aid}")
        print('  campaign :', b['campaign_id'])
        print('  release  :', b['release_id'])
        print('  created  :', b['campaign_created_at'])
        print('  considered:', b['campaigns_considered'], '|', b['campaign_selection'])
        print('  snapshots:', len(b['snapshots']))
        if b['snapshots']:
            print('  slots    :', sorted({s['slot_id'] for s in b['snapshots']}))
    except Exception as e:
        print(f"\n{aid}\n  REFUSED {type(e).__name__}: {getattr(e,'code','')} {e}")
