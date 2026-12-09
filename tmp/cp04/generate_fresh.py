"""Preview, consent and dispatch question generation for one assessment.

Bounded by the manifest the server itself produces: this script never asks for
more calls than the preview authorises, and it prints the dispatch accounting so
the cost is auditable.
"""
import json
import sys
import uuid
from pathlib import Path

import httpx

BASE = 'http://127.0.0.1:8090'
TOKEN = Path('tmp/cp04/token_ent.txt').read_text(encoding='utf-8').strip()
ids = json.loads(Path('tmp/cp04/fresh_ids.json').read_text(encoding='utf-8'))
M = ids['m2']
OBJ = ['O01', 'O04', 'O05', 'O06']
QTY = 8
headers = {'Authorization': f'Bearer {TOKEN}'}
client = httpx.Client(base_url=BASE, headers=headers, timeout=900)

preview = client.post(f'/api/v1/m2/assessments/{M}/qg-v7/execution-preview',
                      json={'objective_ids': OBJ, 'quantity': QTY})
print('preview', preview.status_code)
if preview.status_code >= 300:
    print(preview.text[:400])
    sys.exit(1)
pv = preview.json()
man = pv['manifest']
print('model', man['calls'][0]['model'], '| calls', len(man['calls']),
      '| max_questions', man['maximum_questions'])

consent = client.post(f'/api/v1/m2/assessments/{M}/qg-v7/execution-consent',
                      json={'objective_ids': OBJ, 'quantity': QTY,
                            'manifest_sha256': pv['manifest_sha256'],
                            'granted': True, 'request_id': str(uuid.uuid4())})
print('consent', consent.status_code)
if consent.status_code >= 300:
    print(consent.text[:400])
    sys.exit(1)

gen = client.post(f'/api/v1/m2/assessments/{M}/qg-v7/generate',
                  json={'confirmation_id': ids['confirmation'],
                        'context_id': ids['context'], 'objective_ids': OBJ,
                        'quantity': QTY})
print('generate', gen.status_code)
Path('tmp/cp04/generate2.json').write_text(gen.text, encoding='utf-8')
if gen.status_code >= 300:
    print(gen.text[:600])
    sys.exit(1)
d = gen.json()
print('generated', d.get('generated_count'), 'shortfall', d.get('shortfall'),
      'run', d.get('run_id'), 'campaign', d.get('campaign_id'))
for r in d.get('results', []):
    if r.get('status') != 'OK':
        print('  fail', r.get('request_number'), r.get('objective_id'),
              r.get('reason') or r.get('failure_code'), r.get('detail') or '')
