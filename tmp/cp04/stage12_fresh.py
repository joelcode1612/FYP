"""Stage 1-2 for a fresh controlled assessment, through the real API only.

Creates the marketplace assessment, links it to M2 Restored V3, answers the
required declarations, submits the declaration review and confirms. Prints the
ids the later stages need.
"""
import json
import sys
from pathlib import Path

import httpx

BASE = 'http://127.0.0.1:8090'
TOKEN = Path('tmp/cp04/token_ent.txt').read_text(encoding='utf-8').strip()
PROPERTY = sys.argv[1]
INSTRUMENT = '0ec2dd5f-384c-5aae-a3ee-d83bbc885358'
headers = {'Authorization': f'Bearer {TOKEN}'}
client = httpx.Client(base_url=BASE, headers=headers, timeout=120)

# item_key -> option index (or list for MULTI), read from the served item list.
CHOICE = {'F1': 0, 'F2': 0, 'F3': 1, 'F4': 2, 'F5': [0, 1, 2]}

saved = client.post('/api/v1/saved-properties/', json={'property_ref': PROPERTY})
print('save property', saved.status_code)

started = client.post('/api/v1/assessments/', json={'property_id': PROPERTY})
print('start assessment', started.status_code)
market = started.json()['assessment']['assessment_id']
print('marketplace_assessment_id', market)
print('created_new', started.json().get('created'))

link = client.post(f'/api/v1/m2/assessments/by-marketplace/{market}/link')
print('link', link.status_code, link.text[:200])
m2 = link.json()['m2_assessment_id']
print('m2_assessment_id', m2)

state = client.get(f'/api/v1/m2/assessments/{m2}').json()
items = state['items']
Path('tmp/cp04/items_fresh.json').write_text(json.dumps({'items': items}), encoding='utf-8')
revision = state['assessment']['revision']

by_key = {it['item_key']: it for it in items}
for key, choice in CHOICE.items():
    codes = [o['code'] for o in (by_key[key].get('option_values') or {}).get('options') or []]
    value = [codes[i] for i in choice] if isinstance(choice, list) else codes[choice]
    r = client.put(f'/api/v1/m2/assessments/{m2}/answers/{key}',
                   json={'expected_revision': revision, 'answer_state': 'ANSWERED', 'value': value})
    if r.status_code >= 300:
        print('answer failed', key, r.status_code, r.text[:200])
        continue
    revision = r.json()['assessment_revision']
    print(f'{key} -> {value!r} rev {revision}')

review = client.post(f'/api/v1/m2/assessments/{m2}/review',
                     json={'expected_revision': revision, 'marketplace_assessment_id': market})
print('review', review.status_code)

d = client.get('/api/v1/m2/ai-processing-disclosure').json()
dq = client.get('/api/v1/m2/ai-processing-disclosure-qg').json()


def consent(disclosure):
    return {'granted': True, 'disclosure_version': disclosure['contract_version'],
            'provider': disclosure['provider'], 'purpose': disclosure['purpose'],
            'endpoint': disclosure['endpoint'], 'model': disclosure['model']}


confirm = client.post(f'/api/v1/m2/assessments/{m2}/confirm',
                      json={'expected_revision': revision,
                            'marketplace_assessment_id': market,
                            'acknowledged_issue_ids': [],
                            'ai_processing': consent(d),
                            'ai_processing_qg': consent(dq)})
print('confirm', confirm.status_code)
if confirm.status_code < 300:
    cid = confirm.json()['id']
    print('confirmation_id', cid)
    sys.path.insert(0, 'backend/src')
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.project1.qg_v7_input import build_input
    _src, prov = build_input(get_m2_engine(),
                             actor_id='f56fa3fa-6dde-4176-92e5-d8a460aafd01',
                             assessment_id=m2, bank='customer')
    print('context_id', prov['context_id'])
    Path('tmp/cp04/fresh_ids.json').write_text(json.dumps(
        {'marketplace': market, 'm2': m2, 'confirmation': cid,
         'context': str(prov['context_id']), 'revision': revision}), encoding='utf-8')
else:
    print(confirm.text[:400])
