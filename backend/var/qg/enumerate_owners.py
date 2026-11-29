"""Enumerate M2 ownership by binding each candidate actor, read-only.

RLS on the M2 tables is keyed on ``project1.actor_id``, so a bare connection sees
nothing. ``public.users`` is not RLS-protected, so it supplies the candidate
actor ids; binding each one in its own transaction is exactly what the
application does per request. Nothing is written and no setting is changed.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[2]
ENV = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'

values = {}
for line in ENV.read_text(encoding='utf-8', errors='replace').splitlines():
    m = re.match(r'^\s*([A-Z0-9_]+)\s*=\s*(.*)$', line)
    if m:
        values[m.group(1)] = m.group(2).strip().strip('"').strip("'")

engine = create_engine(values['DATABASE_URL'], future=True)
out: dict = {}

with engine.connect() as conn:
    confirm_tables = conn.execute(text("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema='public' AND table_name LIKE '%confirm%'
        ORDER BY table_name
    """)).scalars().all()
    out['confirmation_tables'] = list(confirm_tables)
    print('confirmation tables:', confirm_tables, flush=True)

    users = conn.execute(text("""
        SELECT user_id, role FROM public.users ORDER BY created_at NULLS LAST LIMIT 400
    """)).mappings().all()
    out['user_count'] = len(users)
    print(f'users readable without RLS: {len(users)}', flush=True)

COUNTS = {
    'assessments': "SELECT count(*) FROM public.m2_assessments",
    'proposals': "SELECT count(*) FROM public.m2_bdj_objective_proposals",
    'decisions': "SELECT count(*) FROM public.m2_bdj_objective_decisions",
    'consent_grants': "SELECT count(*) FROM public.m2_qg_consent_grants",
    'authorizations': "SELECT count(*) FROM public.m2_qg_authorizations",
    'candidates': "SELECT count(*) FROM public.m2_qg_candidates",
}

owners = []
for row in users:
    actor = str(row['user_id'])
    found = {}
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text("SELECT set_config('project1.actor_id', :a, true)"),
                         {'a': actor})
            for name, sql in COUNTS.items():
                try:
                    found[name] = conn.execute(text(sql)).scalar_one()
                except Exception:  # noqa: BLE001
                    found[name] = None
                    conn.rollback()
                    trans = conn.begin()
                    conn.execute(text("SELECT set_config('project1.actor_id', :a, true)"),
                                 {'a': actor})
        finally:
            trans.rollback()
    if any((v or 0) for v in found.values()):
        owners.append({'actor': actor, 'role': row['role'], **found})
        print(f"  OWNER {actor} role={row['role']} {found}", flush=True)

out['owners'] = owners
Path(BACKEND / 'var' / 'qg' / 'owners.json').write_text(
    json.dumps(out, indent=2, default=str), encoding='utf-8')
print(f'\nowners with M2 data: {len(owners)}', flush=True)
print('WROTE var/qg/owners.json', flush=True)
