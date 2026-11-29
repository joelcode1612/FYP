import json, urllib.request, urllib.error
d = json.load(open('var/e2e/pg18/.owner_session.json'))
tok = json.loads(d['value'])['access_token']
BASE = 'http://127.0.0.1:8093'
ASM = 'df15adf3-be2c-4751-86aa-78fda663cf93'
CAMP = 'de3121ff-8e96-46dc-9330-1cc438b143a5'

def get(path):
    req = urllib.request.Request(BASE + path, headers={'Authorization': 'Bearer ' + tok})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try: body = json.loads(body)
        except Exception: pass
        return e.code, body

s, b = get(f'/api/v1/cq/assessments/{ASM}/explanations/binding')
print('BINDING', s)
print(json.dumps(b, indent=2)[:1200] if s == 200 else b)

s, b = get(f'/api/v1/cq/assessments/{ASM}/campaigns/{CAMP}/chart-previews')
print('\nCHART-PREVIEWS', s)
if s == 200:
    print('top-level keys:', list(b.keys()))
    print(json.dumps({k: v for k, v in b.items() if k != 'slots'}, indent=2)[:900])
    for slot in b.get('slots') or []:
        print('  slot', slot.get('slot_id'), 'eligible=', slot.get('eligible'),
              'code=', slot.get('code'), 'candidates=', slot.get('candidates'))
else:
    print(b)
