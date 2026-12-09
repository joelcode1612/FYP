"""Mint a Supabase session for an EXISTING account via the admin API.

Reuses the already-registered account without changing its password and without
touching the device's own session. Writes only the access token to a local file;
never prints it.
"""
import json
import sys
from pathlib import Path

import httpx

BACKEND = Path(__file__).resolve().parents[2] / 'backend'
ENV = {}


def load_env():
    for line in (BACKEND / '.env').read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        ENV[key.strip()] = value.strip().strip('"').strip("'")


def mint(email, out):
    url = ENV['SUPABASE_URL'].rstrip('/')
    key = ENV['SUPABASE_SECRET_KEY']
    headers = {'apikey': key, 'Authorization': f'Bearer {key}',
               'Content-Type': 'application/json'}
    with httpx.Client(timeout=30) as client:
        link = client.post(f'{url}/auth/v1/admin/generate_link',
                           headers=headers,
                           json={'type': 'magiclink', 'email': email})
        print('generate_link', link.status_code)
        if link.status_code >= 300:
            print(link.text[:400])
            return 1
        body = link.json()
        token_hash = body.get('hashed_token')
        action = body.get('action_link') or ''
        if not token_hash and 'token_hash=' in action:
            token_hash = action.split('token_hash=')[1].split('&')[0]
        if not token_hash:
            print('no token_hash in response; keys:', sorted(body))
            return 1
        verified = client.post(f'{url}/auth/v1/verify',
                               headers={'apikey': key, 'Content-Type': 'application/json'},
                               json={'token_hash': token_hash, 'type': 'magiclink'})
        print('verify', verified.status_code)
        if verified.status_code >= 300:
            print(verified.text[:400])
            return 1
        session = verified.json()
        access = session.get('access_token')
        if not access:
            print('no access_token; keys:', sorted(session))
            return 1
        Path(out).write_text(access, encoding='utf-8')
        print('user_id', session.get('user', {}).get('id'))
        print('token_written', out, 'len', len(access))
    return 0


if __name__ == '__main__':
    load_env()
    sys.exit(mint(sys.argv[1], sys.argv[2]))
