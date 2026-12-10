"""Ask the provider what model identities it actually publishes.

Read-only catalogue call: no chat completion, no tokens, no assessment context.
This is the only authoritative source for whether `:free` is a tier marker that
the provider normalises away, or a distinct id it should echo back.
"""
import json
import sys

sys.path.insert(0, 'src')

import httpx

from sitewise.core.config import settings

KEY = settings.tokenharbor_api_key
for path in ('/v1/models', '/models'):
    url = 'https://tokenharbor.ai' + path
    try:
        r = httpx.get(url, headers={'Authorization': f'Bearer {KEY}'}, timeout=30)
    except Exception as exc:  # noqa: BLE001
        print(path, 'transport error:', type(exc).__name__, exc)
        continue
    print(f'GET {path} -> HTTP {r.status_code}')
    if r.status_code != 200:
        print('  body:', r.text[:300])
        continue
    try:
        data = r.json()
    except Exception:
        print('  non-JSON:', r.text[:200])
        continue
    items = data.get('data') if isinstance(data, dict) else data
    ids = []
    for it in items or []:
        if isinstance(it, dict):
            ids.append(it.get('id') or it.get('name') or it.get('model'))
        else:
            ids.append(str(it))
    print(f'  {len(ids)} models')
    hits = [i for i in ids if i and ('deepseek' in i or 'mimo' in i)]
    for i in sorted(hits):
        print('   ', i)
    with_free = [i for i in ids if i and ':free' in i]
    print('  ids containing ":free":', with_free or 'NONE')
    break
