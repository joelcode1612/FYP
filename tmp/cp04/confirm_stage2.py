"""Confirm the Stage 2 declarations using the disclosure values the API itself returned."""
import json
import sys
from pathlib import Path

import httpx

BASE = 'http://127.0.0.1:8090'
TOKEN = Path('tmp/cp04/token_ent.txt').read_text(encoding='utf-8').strip()
MID, MKID, REV = sys.argv[1], sys.argv[2], int(sys.argv[3])
headers = {'Authorization': f'Bearer {TOKEN}'}
client = httpx.Client(base_url=BASE, headers=headers, timeout=120)

d = client.get('/api/v1/m2/ai-processing-disclosure').json()
dq = client.get('/api/v1/m2/ai-processing-disclosure-qg').json()


def consent(disclosure, version):
    return {'granted': True, 'disclosure_version': version,
            'provider': disclosure['provider'], 'purpose': disclosure['purpose'],
            'endpoint': disclosure['endpoint'], 'model': disclosure['model']}


body = {'expected_revision': REV, 'marketplace_assessment_id': MKID,
        'acknowledged_issue_ids': [],
        'ai_processing': consent(d, d['contract_version']),
        'ai_processing_qg': consent(dq, dq['contract_version'])}
r = client.post(f'/api/v1/m2/assessments/{MID}/confirm', json=body)
print('HTTP', r.status_code)
print(json.dumps(r.json(), indent=1)[:1200] if r.status_code < 300 else r.text[:600])
