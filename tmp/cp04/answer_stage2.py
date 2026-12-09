"""Answer the Stage 2 declarations for one assessment through the real API.

Option codes are taken from the item list the API returned, by index, so no
label is retyped here and no encoding can drift.
"""
import json
import sys
from pathlib import Path

import httpx

BASE = 'http://127.0.0.1:8090'
TOKEN = Path('tmp/cp04/token_ent.txt').read_text(encoding='utf-8').strip()
MID = sys.argv[1]
ITEMS = json.loads(Path('tmp/cp04/m2_assessment.json').read_text(encoding='utf-8'))['items']

# item_key -> option index (or list of indices for MULTI). None = leave unset.
CHOICE = {
    'F1': 0, 'F2': 0, 'F3': 1, 'F4': 2, 'F5': [0, 1, 2],
    'A1': 2, 'A2': 0, 'A3': 1, 'A5': 0, 'A4': 1, 'A6': 1, 'D1': 1,
}

headers = {'Authorization': f'Bearer {TOKEN}', 'Content-Type': 'application/json'}
client = httpx.Client(base_url=BASE, headers=headers, timeout=60)

state = client.get(f'/api/v1/m2/assessments/{MID}').json()
revision = state['assessment']['revision']
print('start revision', revision)

by_key = {it['item_key']: it for it in ITEMS}
for key, choice in CHOICE.items():
    item = by_key.get(key)
    if item is None:
        print('skip missing item', key)
        continue
    codes = [o['code'] for o in (item.get('option_values') or {}).get('options') or []]
    value = [codes[i] for i in choice] if isinstance(choice, list) else codes[choice]
    body = {'expected_revision': revision, 'answer_state': 'ANSWERED', 'value': value}
    r = client.put(f'/api/v1/m2/assessments/{MID}/answers/{key}', json=body)
    if r.status_code >= 300:
        print('FAILED', key, r.status_code, r.text[:300])
        continue
    revision = r.json()['assessment_revision']
    print(f'{key:3} -> {value!r} rev {revision}')

print('final revision', revision)
