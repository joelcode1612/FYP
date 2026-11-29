import json, urllib.request
d = json.load(open('var/e2e/pg18/.owner_session.json'))
tok = json.loads(d['value'])['access_token']
ASM = 'df15adf3-be2c-4751-86aa-78fda663cf93'; CAMP = 'de3121ff-8e96-46dc-9330-1cc438b143a5'
req = urllib.request.Request(
    f'http://127.0.0.1:8093/api/v1/cq/assessments/{ASM}/campaigns/{CAMP}/chart-previews',
    headers={'Authorization': 'Bearer ' + tok})
b = json.loads(urllib.request.urlopen(req).read().decode())
for slot in b['slots']:
    if slot['slot_id'] in ('Q01', 'Q02', 'Q08'):
        print('=' * 70)
        print(slot['slot_id'], 'keys:', list(slot.keys()))
        spec = slot.get('spec') or {}
        print('spec keys:', list(spec.keys()))
        print(json.dumps(spec, indent=2)[:2600])
