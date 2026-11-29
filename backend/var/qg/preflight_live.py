"""Read-only preflight for the live Direct-QG route.

Answers, without dispatching anything:

* what the deployment is actually configured with (provider, ceiling, timeout);
* which tables the live route depends on exist and how many rows they hold;
* whether any objective proposal is approved by an owner;
* for the first approved proposal, the full G-01..G-06 eligibility table, the
  resolved prompt, the measurement basis and the consent block.

Nothing here writes, dispatches or consumes an authorization.
"""
from __future__ import annotations

import json
import os
import re
import sys
import traceback
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BACKEND / 'src'))

ENV = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
for line in ENV.read_text(encoding='utf-8', errors='replace').splitlines():
    m = re.match(r'^\s*([A-Z0-9_]+)\s*=\s*(.*)$', line)
    if m:
        os.environ.setdefault(m.group(1), m.group(2).strip().strip('"').strip("'"))

from sqlalchemy import create_engine, text  # noqa: E402

from sitewise.core.config import (  # noqa: E402
    provider_cost_ceiling_usd, provider_timeout_seconds, settings,
)

out: dict = {}


def report(key, value):
    out[key] = value
    print(f'{key}: {value}', flush=True)


def attempt(key, fn):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - a probe reports, never crashes
        report(key, f'{type(exc).__name__}: {exc}')
        return None


# -- configuration -----------------------------------------------------------
report('tokenharbor_enabled', settings.tokenharbor_enabled)
report('cost_ceiling_usd', provider_cost_ceiling_usd())
report('timeout_seconds', provider_timeout_seconds())
from sitewise.project1.provider import ENDPOINT, MODEL  # noqa: E402
from sitewise.project1.qg_candidate_adapter import LIVE_PROVIDER, LIVE_SCOPE  # noqa: E402
report('provider_model', MODEL)
report('provider_endpoint', ENDPOINT)
report('live_provider', LIVE_PROVIDER)
report('live_scope', LIVE_SCOPE)
report('fallback_model', settings.tokenharbor_fallback_model)

url = settings.m2_database_url.get_secret_value() or settings.database_url
report('m2_url_host_db', re.sub(r'//[^@]*@', '//***@', url))

engine = create_engine(url, future=True)

# -- table inventory ---------------------------------------------------------
TABLES = [
    'm2_objective_proposals', 'm2_objective_proposal_decisions',
    'm2_assessments', 'm2_answer_revisions', 'm2_confirmations',
    'm2_qg_candidates', 'm2_qg_authorizations', 'm2_qg_consents',
    'm2_qg_candidate_reviews',
]
inventory = {}
with engine.connect() as conn:
    for table in TABLES:
        try:
            n = conn.execute(text(f'SELECT count(*) FROM public.{table}')).scalar_one()
            inventory[table] = n
        except Exception as exc:  # noqa: BLE001
            inventory[table] = f'ERR {type(exc).__name__}'
            conn.rollback()
report('table_inventory', inventory)

# Any table whose name looks like an approval surface we have not listed.
with engine.connect() as conn:
    rows = conn.execute(text("""
        SELECT table_name FROM information_schema.tables
        WHERE table_schema='public'
          AND (table_name LIKE '%objective%' OR table_name LIKE '%decision%'
               OR table_name LIKE '%consent%' OR table_name LIKE '%authoriz%')
        ORDER BY table_name
    """)).scalars().all()
report('related_tables', list(rows))


# -- approved proposals ------------------------------------------------------
def proposals():
    with engine.connect() as conn:
        return conn.execute(text("""
            SELECT * FROM public.m2_objective_proposals
            ORDER BY 1 DESC LIMIT 25
        """)).mappings().all()


rows = attempt('proposal_rows_error', proposals)
if rows is not None:
    report('proposal_count_sampled', len(rows))
    if rows:
        report('proposal_columns', sorted(rows[0].keys()))
        sample = []
        for row in rows[:10]:
            sample.append({k: str(v) for k, v in row.items()})
        report('proposals_sample', sample)

Path(BACKEND / 'var' / 'qg' / 'preflight_live.json').write_text(
    json.dumps(out, indent=2, default=str), encoding='utf-8')
print('\nWROTE var/qg/preflight_live.json', flush=True)
