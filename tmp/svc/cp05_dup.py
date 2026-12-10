import json, httpx
from pathlib import Path

tok = Path('tmp/svc/token_respondent.txt').read_text(encoding='utf-8').strip()
S = 'c3519deb-7f37-47d5-9f1f-9bda0665cfe9'
MH = '0722f822da147d28f8daa8792640744fd4a3813cbd502d3c677fa5596d03de17'
h = {'Authorization': f'Bearer {tok}'}
base = f'http://127.0.0.1:8090/api/v1/cq/sessions/{S}'

print('== 1. session read as respondent ==')
r = httpx.get(base, headers=h, timeout=60)
print(r.status_code, json.dumps(r.json(), indent=1, default=str)[:600])

print('\n== 2. replay the ORIGINAL submit (same request_id, revision 10) ==')
r = httpx.post(base + '/submit', headers=h, timeout=60, json={
    'expected_revision': 10, 'manifest_hash': MH,
    'request_id': '895e3c9d-8fd8-46fb-8173-b837066ed8cf'})
print(r.status_code)
print(json.dumps(r.json(), indent=1, default=str)[:700])

print('\n== 3. NEW submit attempt (new request_id, current revision 11) ==')
r = httpx.post(base + '/submit', headers=h, timeout=60, json={
    'expected_revision': 11, 'manifest_hash': MH,
    'request_id': '00000000-0000-4000-8000-0000000000aa'})
print(r.status_code)
print(json.dumps(r.json(), indent=1, default=str)[:700])

print('\n== 4. try to answer again after submission ==')
r = httpx.post(base + '/answers', headers=h, timeout=60, json={
    'expected_revision': 11, 'manifest_hash': MH,
    'request_id': '00000000-0000-4000-8000-0000000000bb',
    'display_id': '00000000-0000-4000-8000-0000000000cc',
    'slot_id': 'v7:03fa7534-9a97-594a-9302-0c8dfbe7c881',
    'value': ['COFFEE_TEA']})
print(r.status_code)
print(json.dumps(r.json(), indent=1, default=str)[:700])
