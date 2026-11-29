"""P0 §3 -- the authorised backend response for GET /assessments/{id}/business-description.

Calls the *same* service object the FastAPI route builds (report_business_description
.get_report_business_description_service), so the printed JSON is byte-for-byte what
the browser receives. No HTTP needed: the route is a thin wrapper over this call.

Prints one JSON document per assessment so the rendered DOM can be diffed against it.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
ENV = ROOT / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
_ASSIGN = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$')

for line in ENV.read_text(encoding='utf-8').splitlines():
    m = _ASSIGN.match(line.strip())
    if m:
        os.environ[m.group(1)] = m.group(2)

sys.path.insert(0, str(ROOT / 'src'))

from sitewise.api.v1.report_business_description import (  # noqa: E402
    get_report_business_description_service,
)
from sitewise.dependencies import (  # noqa: E402
    get_bcb_bindings_resolver_factory, get_persisted_business_context_service,
)

TARGETS = {
    'MD-03209 (r25)': '7807c154-c945-442e-8c18-b59af65e0be4',
    'MD-03578 (r37)': 'ce6a2e15-8c0f-40dd-8fa6-5bc2481bb137',
}
ACTOR = UUID('32ef694a-69b0-4863-a77f-b9cf6c056b56')

contexts = get_persisted_business_context_service(get_bcb_bindings_resolver_factory())
service = get_report_business_description_service(contexts=contexts)

# The caller identity the browser session carries: look it up rather than assume.
import psycopg2  # noqa: E402

conn = psycopg2.connect(os.environ['DATABASE_URL'].replace('+psycopg2', ''))
conn.autocommit = True
cur = conn.cursor()
cur.execute("select email, role from public.users where user_id = %s", (str(ACTOR),))
email, role = cur.fetchone()
print(f"# caller: {ACTOR} role={role} email={email}")

for label, aid in TARGETS.items():
    body = service.for_assessment(
        marketplace_assessment_id=UUID(aid),
        user_id=ACTOR,
        role=role,
        verified_email=email,
    )
    print(f"\n===== {label}  {aid} =====")
    print(json.dumps(body, indent=2, default=str))
