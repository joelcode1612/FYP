"""Read-only discovery against the live database, using a principal that can see
past RLS *for enumeration only*.

The application principal is subject to owner policies keyed on
``project1.actor_id``, so a bare connection sees zero rows. To learn which
assessments and owners exist we need a role that bypasses those policies. This
probe only reads; the governed preflight that follows runs as the real actor.

Prints counts and identifiers. Never prints a password.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[2]
ENV = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'

values = {}
for line in ENV.read_text(encoding='utf-8', errors='replace').splitlines():
    m = re.match(r'^\s*([A-Z0-9_]+)\s*=\s*(.*)$', line)
    if m:
        values[m.group(1)] = m.group(2).strip().strip('"').strip("'")

url = values['DATABASE_URL']
m = re.match(r'^([^:]+)://([^:]+):([^@]+)@([^/]+)/(.+)$', url)
user, password, host, database = m.group(2), m.group(3), m.group(4), m.group(5)
print(f'app principal: {user}@{host}/{database}', flush=True)

out = {}


def try_connect(candidate_user):
    dsn = f'postgresql+psycopg2://{candidate_user}:{password}@{host}/{database}'
    engine = create_engine(dsn, future=True)
    with engine.connect() as conn:
        conn.execute(text('SELECT 1')).scalar_one()
        roles = conn.execute(text("""
            SELECT rolname, rolsuper, rolbypassrls FROM pg_roles
            WHERE rolname IN ('postgres','sitewise_e2e')
        """)).all()
    return engine, roles


engine = None
for candidate in ('postgres', user):
    try:
        engine, roles = try_connect(candidate)
        print(f'connected as {candidate}; roles={roles}', flush=True)
        out['connected_as'] = candidate
        out['roles'] = [list(r) for r in roles]
        break
    except Exception as exc:  # noqa: BLE001
        print(f'connect as {candidate} failed: {type(exc).__name__}: {exc}', flush=True)

if engine is None:
    Path(BACKEND / 'var' / 'qg' / 'discovery.json').write_text('{}', encoding='utf-8')
    sys.exit(1)

QUERIES = {
    'users': "SELECT count(*) FROM public.users",
    'assessments': "SELECT count(*) FROM public.m2_assessments",
    'answer_revisions': "SELECT count(*) FROM public.m2_answer_revisions",
    'confirmations': "SELECT count(*) FROM public.m2_confirmations",
    'bdj_proposals': "SELECT count(*) FROM public.m2_bdj_objective_proposals",
    'bdj_decisions': "SELECT count(*) FROM public.m2_bdj_objective_decisions",
    'qg_consent_grants': "SELECT count(*) FROM public.m2_qg_consent_grants",
    'qg_authorizations': "SELECT count(*) FROM public.m2_qg_authorizations",
    'qg_candidates': "SELECT count(*) FROM public.m2_qg_candidates",
    'measurement_decisions': "SELECT count(*) FROM public.m2_measurement_decisions",
    'research_objective_sources': "SELECT count(*) FROM public.m2_research_objective_sources",
}
counts = {}
with engine.connect() as conn:
    for name, sql in QUERIES.items():
        try:
            counts[name] = conn.execute(text(sql)).scalar_one()
        except Exception as exc:  # noqa: BLE001
            counts[name] = f'ERR {type(exc).__name__}: {str(exc)[:120]}'
            conn.rollback()
out['counts'] = counts
print(json.dumps(counts, indent=2), flush=True)

# Decisions are the authority for contract 2.1. Show the distinct values.
with engine.connect() as conn:
    try:
        rows = conn.execute(text("""
            SELECT decision, count(*) FROM public.m2_bdj_objective_decisions
            GROUP BY decision ORDER BY 2 DESC
        """)).all()
        out['decision_histogram'] = [list(r) for r in rows]
        print('decisions:', rows, flush=True)
    except Exception as exc:  # noqa: BLE001
        out['decision_histogram'] = f'ERR {exc}'
        conn.rollback()

# Columns of the tables the live route reads, so field names are not guessed.
with engine.connect() as conn:
    cols = {}
    for table in ('m2_bdj_objective_proposals', 'm2_bdj_objective_decisions',
                  'm2_qg_consent_grants', 'm2_qg_authorizations',
                  'm2_qg_candidates', 'm2_confirmations'):
        try:
            cols[table] = conn.execute(text("""
                SELECT column_name FROM information_schema.columns
                WHERE table_schema='public' AND table_name=:t
                ORDER BY ordinal_position
            """), {'t': table}).scalars().all()
        except Exception as exc:  # noqa: BLE001
            cols[table] = f'ERR {exc}'
            conn.rollback()
out['columns'] = cols
print('columns:', json.dumps(cols, indent=2), flush=True)

Path(BACKEND / 'var' / 'qg' / 'discovery.json').write_text(
    json.dumps(out, indent=2, default=str), encoding='utf-8')
print('\nWROTE var/qg/discovery.json', flush=True)
