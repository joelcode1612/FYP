"""Does the composed questionnaire survive a restart, and does reading it cost a call?

What this answers, and how each answer could be wrong
-----------------------------------------------------
The question is not "does the endpoint return 200". It is whether the thing the
owner sees is a **stored artefact** or a **recomputation**, and whether a
recomputation is stable enough to be treated as one.

*Determinism.* Two independent reads must be byte-identical. If they differ, the
document depends on something other than the database — a clock, a random id, an
ordering that is not total.

*Cold start.* The same read must produce the same bytes after the process-level
caches are cleared and a new engine is built. This is what a server restart
actually changes; asserting it by restarting the real server would prove the
deployment, not the property.

*Second session.* The same read from a separately constructed client for the same
owner must match. Nothing may be carried in a process global.

*No provider call.* Reading a composition must not dispatch a model request. The
check is a row count over every table a dispatch would write to, taken before and
after — not an inspection of the route body, because a call could be reached
through a helper.

*No writes at all.* Reading must not persist anything, including a cache row.
Every persistence table's count is compared before and after.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_persistence_architecture.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))

PROFILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
OWNER_EMAIL = 'tabhello1612@gmail.com'
POPULATED = 'TEST-ONLY-ARD-POP'

#: Every table a read of a composition or a design card must not touch. Counted
#: as a whole rather than one at a time, so a write to a table nobody thought of
#: still shows up as a mismatch in the total.
TRACKED = (
    'public.m2_qg_candidates',
    'public.m2_qg_candidate_reviews',
    'public.m2_candidate_owner_reviews',
    'public.m2_qg_active_question',
    'public.m2_review_question_versions',
    'public.m2_item_versions',
    'public.m2_confirmation_snapshots',
    'public.m2_business_contexts',
    'public.m2_assessment_links',
    'public.cq_campaigns',
    'public.cq_manifest_releases',
    'public.cq_question_assignments',
    'public.cq_bank_versions',
    'public.ee01_report_readbacks',
    'public.ee01_measurement_snapshots',
    # Derived state that a deferred trigger maintains. It was omitted from the
    # first version of this list, which meant a write here would have gone
    # unnoticed while the script still reported "persisted nothing".
    'public.assessment_workflow_projection',
    'public.m2_review_events',
    'project1.routing_design_candidates',
    'project1.routing_design_rules',
    'project1.routing_design_events',
)

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _profile_env() -> dict[str, str]:
    values: dict[str, str] = {}
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        values[key.strip()] = value.strip()
    return values


def _admin_connect():
    import psycopg2

    from tests.project1 import _authoritative_db as auth
    conn = psycopg2.connect(host=auth.HOST, port=auth.PORT,
                            dbname=os.environ['M2_EXPECTED_DATABASE'],
                            user=auth.LOGIN, password=auth.password())
    conn.autocommit = True
    # These counts are only meaningful if this principal can see every row.
    # At CP-ARD-40 the same counts were taken as the RLS-subject app role, all
    # returned 0, and were written down as "the tables are empty". They were not.
    from principal_counts import assert_sees_everything
    assert_sees_everything(conn, 'superuser')
    return conn


def _counts(conn) -> dict[str, int]:
    out: dict[str, int] = {}
    with conn.cursor() as cur:
        for table in TRACKED:
            try:
                cur.execute(f'SELECT count(*) FROM {table}')
                out[table] = cur.fetchone()[0]
            except Exception:  # noqa: BLE001 - an absent table is a fact, not an error
                out[table] = -1
    return out


def _fixture(conn) -> dict:
    with conn.cursor() as cur:
        cur.execute('SELECT user_id FROM public.users WHERE lower(email) = lower(%s)',
                    (OWNER_EMAIL,))
        owner = str(cur.fetchone()[0])
        cur.execute("""
            SELECT a.assessment_id, l.m2_assessment_id, m.revision, m.confirmed_revision,
                   c.id AS confirmation_id
              FROM public.assessment a
              JOIN public.m2_assessment_links l
                ON l.marketplace_assessment_id = a.assessment_id AND l.revoked_at IS NULL
              JOIN public.m2_assessments m ON m.id = l.m2_assessment_id
              JOIN public.m2_confirmation_snapshots c
                ON c.assessment_id = m.id AND c.assessment_revision = m.revision
             WHERE a.property_id = %s
        """, (POPULATED,))
        row = cur.fetchone()
    if row is None:
        raise SystemExit(f'no linked fixture for {POPULATED}; run '
                         'prepare_test_only_assessments.py first')
    return {'owner': owner, 'assessment_id': str(row[0]), 'm2_id': str(row[1]),
            'revision': row[2], 'confirmed_revision': row[3],
            'confirmation_id': str(row[4])}


def _client(owner: str):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlmodel import Session

    from sitewise.db.session import get_db
    from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
    from sitewise.main import app

    # A fresh AuthenticatedUser each time: a shared object would let state leak
    # between "sessions" and make the second-session check meaningless.
    user = AuthenticatedUser(
        token=SimpleNamespace(claims={'aal': 'aal1', 'sub': owner}),
        profile=SimpleNamespace(user_id=uuid.UUID(owner), role='entrepreneur',
                                account_status='active', email=OWNER_EMAIL))

    engine_sa = create_engine(os.environ['DATABASE_URL'], future=True)

    def _session():
        with Session(engine_sa) as session:
            yield session

    app.dependency_overrides[require_entrepreneur] = lambda: user
    app.dependency_overrides[get_db] = _session
    return TestClient(app), engine_sa, app


def _read_composed(client, fixture) -> tuple[int, str, dict]:
    # The route is mounted under ``/project1-workflow``, not directly under
    # ``/assessments``. Getting this wrong returns 404 and, if the digest is not
    # guarded, makes two identical empty digests look like a passing determinism
    # check — which is exactly what happened on the first run of this script.
    response = client.get(
        f"/api/v1/project1-workflow/assessments/{fixture['m2_id']}"
        f"/stage5/composed-questionnaire",
        params={'expected_revision': fixture['revision'],
                'confirmation_id': fixture['confirmation_id']})
    if response.status_code != 200:
        return response.status_code, '', {'detail': response.text[:300]}
    body = response.json()
    digest = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return response.status_code, digest, body


def _read_designs(client, fixture) -> tuple[int, str, dict]:
    response = client.get(f"/api/v1/routing-design/assessments/{fixture['m2_id']}/designs")
    if response.status_code != 200:
        return response.status_code, '', {'detail': response.text[:300]}
    body = response.json()
    digest = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return response.status_code, digest, body


def main() -> int:
    for key, value in _profile_env().items():
        os.environ[key] = value

    conn = _admin_connect()
    fixture = _fixture(conn)
    before = _counts(conn)

    # -- first session, first read -----------------------------------------
    client_a, engine_a, app_a = _client(fixture['owner'])
    status_a, digest_a, body_a = _read_composed(client_a, fixture)
    designs_status_a, designs_digest_a, designs_a = _read_designs(client_a, fixture)
    # A second read in the same session: this is what a browser refresh does.
    status_a2, digest_a2, _ = _read_composed(client_a, fixture)
    designs_status_a2, designs_digest_a2, _ = _read_designs(client_a, fixture)
    engine_a.dispose()
    app_a.dependency_overrides.clear()

    record('the composed questionnaire is readable',
           status_a == 200, f'{status_a} {body_a.get("detail", "")}')
    record('the design cards are readable', designs_status_a == 200,
           f'{designs_status_a} {designs_a.get("detail", "")}')
    record('a refresh returns the identical composition',
           status_a == 200 and status_a2 == 200 and digest_a == digest_a2,
           f'{status_a}/{status_a2} {digest_a[:16]} vs {digest_a2[:16]}')
    record('a refresh returns the identical design cards',
           designs_status_a == 200 and designs_status_a2 == 200
           and designs_digest_a == designs_digest_a2,
           f'{designs_digest_a[:16]} vs {designs_digest_a2[:16]}')

    # -- cold start: what a server restart actually changes -----------------
    # The process-level caches are the only in-memory state on this path. Clearing
    # them and building a new engine is a stronger test than restarting the server,
    # because it also removes the cached catalogue the composition reads.
    from sitewise.project1 import adaptive_design_cards as cards_module
    cards_module._contract.cache_clear()
    cards_module._policy.cache_clear()
    client_b, engine_b, app_b = _client(fixture['owner'])
    status_b, digest_b, _ = _read_composed(client_b, fixture)
    designs_status_b, designs_digest_b, _ = _read_designs(client_b, fixture)
    record('a cold process returns the identical composition',
           digest_a == digest_b and status_b == 200,
           f'{digest_a[:16]} vs {digest_b[:16]}')
    record('a cold process returns the identical design cards',
           designs_digest_a == designs_digest_b,
           f'{designs_digest_a[:16]} vs {designs_digest_b[:16]}')

    # -- a second authenticated session -------------------------------------
    # Different client, different engine, different token object, same owner.
    client_c, engine_c, app_c = _client(fixture['owner'])
    status_c, digest_c, _ = _read_composed(client_c, fixture)
    designs_status_c, designs_digest_c, _ = _read_designs(client_c, fixture)
    record('a second session returns the identical composition',
           digest_a == digest_c and status_c == 200,
           f'{digest_a[:16]} vs {digest_c[:16]}')
    record('a second session returns the identical design cards',
           designs_digest_a == designs_digest_c,
           f'{designs_digest_a[:16]} vs {designs_digest_c[:16]}')

    # -- a different owner cannot read it ----------------------------------
    from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
    other = str(uuid.uuid4())
    app_c.dependency_overrides[require_entrepreneur] = lambda: AuthenticatedUser(
        token=SimpleNamespace(claims={'aal': 'aal1', 'sub': other}),
        profile=SimpleNamespace(user_id=uuid.UUID(other), role='entrepreneur',
                                account_status='active', email='nobody@example.invalid'))
    foreign = client_c.get(f"/api/v1/routing-design/assessments/{fixture['m2_id']}/designs")
    record('another account cannot read the same design cards',
           foreign.status_code == 404, str(foreign.status_code))
    engine_b.dispose()
    app_b.dependency_overrides.clear()
    engine_c.dispose()
    app_c.dependency_overrides.clear()

    # -- nothing was written, and no dispatch occurred ---------------------
    after = _counts(conn)
    changed = {t: (before[t], after[t]) for t in TRACKED if before[t] != after[t]}
    record('reading persisted nothing', not changed, str(changed))
    record('no provider evidence row was created',
           before['public.m2_qg_candidates'] == after['public.m2_qg_candidates']
           and before['project1.routing_design_candidates']
           == after['project1.routing_design_candidates'],
           f"candidates {before['public.m2_qg_candidates']} -> "
           f"{after['public.m2_qg_candidates']}")

    # -- what the composed document says about itself ---------------------
    if status_a == 200:
        record('the composed document claims no authority',
               body_a.get('publication_authorized') is False
               and body_a.get('fielding_authorized') is False
               and body_a.get('scientifically_accepted') is False,
               str({k: body_a.get(k) for k in
                    ('publication_authorized', 'fielding_authorized',
                     'scientifically_accepted')}))
        readiness = body_a.get('publication_readiness') or {}
        record('publication readiness is reported as not ready',
               readiness.get('ready') is False, str(readiness.get('ready')))
        counts = body_a.get('counts') or {}
        record('the composed document reports both sections',
               'fixed_core' in counts and 'additional' in counts, str(counts))

    conn.close()
    return _report()


def _report() -> int:
    passed = sum(1 for _n, ok, _d in results if ok)
    print(f'checks {len(results)}  pass {passed}  fail {len(results) - passed}')
    for name, ok, detail in results:
        mark = 'PASS' if ok else 'FAIL'
        print(f'  {mark}  {name}' + (f'  [{detail}]' if detail and not ok else ''))
    return 0 if passed == len(results) else 1


if __name__ == '__main__':
    raise SystemExit(main())
