import json, urllib.request, urllib.error, sys
d = json.load(open('var/e2e/pg18/.owner_session.json'))
TOK = json.loads(d['value'])['access_token']
BASE = 'http://127.0.0.1:8093'
def get(path, quiet=False):
    req = urllib.request.Request(BASE + path, headers={'Authorization': 'Bearer ' + TOK})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try: body = json.loads(body)
        except Exception: pass
        return e.code, body
    except Exception as e:
        return 0, {'transport': f'{type(e).__name__}: {e}'}
if __name__ == '__main__':
    for p in sys.argv[1:]:
        s, b = get(p)
        print(f'--- {p} -> {s}')
        print(json.dumps(b, indent=2)[:2500])
