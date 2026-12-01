"""Shared test fixtures.

Strategy
--------
* Supabase is NOT contacted: a real ES256 keypair is generated with
  ``cryptography`` and the JWKS client's ``_fetch`` is monkeypatched to serve
  the public key. This exercises the full verification path (signature,
  alg allow-list, iss, aud, exp, kid handling) without network access.
* The application database is the authoritative PROJECT1 cluster
  (``project1_pg18_migrated_tests`` on 127.0.0.1:5544, PostgreSQL 18). Port 5433
  is retired. Because that database holds real records, the guard blocks
  record-destroying statements there and confines anything destructive to a
  per-run ``project1_pg18_test_*`` database. It refuses any other target, because
  these tests write rows and previously ran against the
  protected ``Final_Location_Analysis`` database by accident.
* Tests that write rows clean up after themselves via the ``cleanup_users``
  fixture; subprocess outputs are redirected to a temporary directory via
  ``SITEWISE_ML_EVAL_DIR`` so tracked reference artifacts are never rewritten.
"""

from __future__ import annotations

import os

# --- the live model provider is denied by default for regression runs -------
#
# ``backend/var/tmp/run_with_pg18_env.py`` adopts
# ``backend/var/e2e/pg18/app_pg18.env`` verbatim, and that file arms the
# production provider (``TOKENHARBOR_ENABLED=true``) together with a live API
# key. Every ordinary regression test therefore ran with the provider armed, and
# any test that reached the dispatch boundary issued a real request to
# ``tokenharbor.ai`` — which is why a sweep reported ``PROVIDER_MODEL_MISMATCH``
# failures that had nothing to do with the code under test.
#
# ``sitewise.core.config`` builds ``Settings()`` at import time, so an autouse
# fixture would be too late; the flag has to be rewritten before ``sitewise`` is
# imported below. This narrows the test harness, not the production gate: the
# route-level authorization is untouched, and a test that genuinely needs a live
# dispatch must say so explicitly by exporting
# ``PROJECT1_TEST_ALLOW_LIVE_PROVIDER=1``.
if os.environ.get('PROJECT1_TEST_ALLOW_LIVE_PROVIDER') != '1':
    # ``TOKENHARBOR_ENABLED`` was removed and is now refused at startup by
    # ``config.REMOVED_SETTINGS``, so the harness cannot disarm the provider with
    # it any more. The provider is armed by the presence of the credential
    # (``tokenharbor_available()``), so withdrawing the key is the equivalent —
    # and still harness-only: a test that needs a live dispatch sets
    # ``PROJECT1_TEST_ALLOW_LIVE_PROVIDER=1``.
    os.environ.pop('TOKENHARBOR_ENABLED', None)
    os.environ.pop('TOKENHARBOR_API_KEY', None)

import uuid
import warnings
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from sitewise.core.security import JWKSClient
from sitewise.main import app


TEST_KID = "test-es256-key"
TEST_ISSUER = "https://lzdpjwmcjbhtkzkqudyt.supabase.co/auth/v1"
TEST_AUDIENCE = "authenticated"
TEST_EMAIL_DOMAIN = "jwks-test.example"

#: The authoritative PROJECT1 cluster (PostgreSQL 18). Port 5433 is retired: the
#: application, the integration harness and every connection string standardise
#: here. ``project1_pg18_baseline_tests`` is not a test target -- it is a
#: restoration baseline, and pointing tests at it would test a schema that no
#: longer matches what runs.
AUTHORITATIVE_PORT = 5544
AUTHORITATIVE_DATABASE = "project1_pg18_migrated_tests"

#: Prefix for a per-run temporary database created when a test genuinely needs
#: destructive operations (truncate, drop-and-recreate, a clean migration
#: install). These are created for one run and dropped after it; they are never
#: a persistent environment.
TEMPORARY_DATABASE_PREFIX = "project1_pg18_test_"

#: Databases that must never receive a test write, whatever the port.
NEVER_TEST_DATABASES = frozenset(
    {
        "Final_Location_Analysis",
        "Dss",
        "dss",
        "sitesense",
        "postgres",
        # Not a target: it is the pre-migration restoration baseline.
        "project1_pg18_baseline_tests",
    }
)
ISOLATION_OVERRIDE_ENV = "SITEWISE_TEST_ISOLATION"

#: Statements the harness refuses to send to the authoritative database. The
#: owner's instruction is explicit about what must survive automated testing:
#: assessments, execution ledgers, spent authorizations, historical objectives,
#: generated questions and questionnaire responses. A blanket "the suite is
#: read-only" claim would be untrue -- tests do insert rows -- so the guard
#: blocks the operations that destroy records rather than pretending none occur.
#:
#: ``DELETE`` is included because a row removed from an append-only ledger cannot
#: be restored, and the ledger's own triggers are not a licence to try.
DESTRUCTIVE_STATEMENTS = (
    r"^\s*DROP\s+(TABLE|SCHEMA|DATABASE|INDEX|VIEW|MATERIALIZED\s+VIEW|TYPE|FUNCTION)\b",
    r"^\s*TRUNCATE\b",
    r"^\s*DELETE\s+FROM\b",
    r"^\s*ALTER\s+TABLE\b.*\bDROP\b",
    r"^\s*ALTER\s+ROLE\b",
    r"^\s*DROP\s+OWNED\b",
    r"^\s*REASSIGN\s+OWNED\b",
)

_private_key = ec.generate_private_key(ec.SECP256R1())
_pub_coords = jwt.algorithms.ECAlgorithm.to_jwk(_private_key.public_key(), as_dict=True)
_public_jwk = {
    "kid": TEST_KID,
    "kty": "EC",
    "alg": "ES256",
    "use": "sig",
    "crv": "P-256",
    "x": _pub_coords["x"],
    "y": _pub_coords["y"],
}


@pytest.fixture(autouse=True)
def fake_jwks(monkeypatch):
    """Serve the generated public key instead of contacting Supabase."""

    def _fake_fetch(self: JWKSClient):
        self._keys = {TEST_KID: dict(_public_jwk)}
        self._fetched_at = __import__("time").monotonic()
        return self._keys

    monkeypatch.setattr(JWKSClient, "_fetch", _fake_fetch)
    # Reset the cached verifier so every test builds it fresh.
    import sitewise.dependencies as deps

    monkeypatch.setattr(deps, "_verifier", None)
    yield


@pytest.fixture(autouse=True)
def hermetic_bdj_policy(monkeypatch):
    """Do not inherit the deployment's BDJ evaluation policy.

    ``app_pg18.env`` sets ``PROJECT1_BDJ_POLICY=APPROACH_B`` because every one
    of the served deployment's 154 assessments is ``M2V2-20261122-1``. A unit
    test that builds a synthetic or M2V1 packet must not inherit that choice:
    ``bdj_policy.active()`` would return Approach B and ``require_adopted``
    would then refuse the packet with
    ``BDJ_EVALUATION_POLICY_NOT_ADOPTED_FOR_INSTRUMENT``. Twelve
    historical-mechanism tests failed that way for a reason that had nothing to
    do with the code they exercise.

    This pins the historical default, not the product: the served profile still
    resolves Approach B from its own environment, and a test that exercises
    Approach B sets the setting itself (``test_bdj_approach_b.py`` does), which
    applies after this fixture and therefore still wins. Set
    ``PROJECT1_TEST_ALLOW_DEPLOYMENT_BDJ_POLICY=1`` to run against the real
    profile's choice instead.
    """
    if os.environ.get('PROJECT1_TEST_ALLOW_DEPLOYMENT_BDJ_POLICY') == '1':
        return
    monkeypatch.setattr('sitewise.core.config.settings.project1_bdj_policy',
                        'RULES_V1', raising=False)
    yield


@pytest.fixture(autouse=True)
def fake_supabase_admin_identity():
    """Keep request-time identity reconciliation hermetic.

    Production uses the real Supabase service and treats the ``public.users``
    row as authoritative. Tests use an in-memory fake; ``strict_identity`` is
    false so token-only fixtures can still provision local profiles exactly
    as before. Individual tests may override this dependency.
    """
    from sitewise.core.supabase_admin import get_admin_service
    from tests.fakes import FakeSupabaseAdmin

    fake = FakeSupabaseAdmin()
    previous = app.dependency_overrides.get(get_admin_service)
    app.dependency_overrides[get_admin_service] = lambda: fake
    yield fake
    if previous is None:
        app.dependency_overrides.pop(get_admin_service, None)
    else:
        app.dependency_overrides[get_admin_service] = previous


@pytest.fixture(scope="session", autouse=True)
def require_disposable_database(tmp_path_factory):
    """Confine the suite to the authoritative cluster, and protect its records.

    Two rules, checked against what the SERVER reports rather than against the
    URL, so a pooled or redirected connection cannot satisfy them by accident:

    1. **Where.** The connection must be the authoritative cluster
       (``project1_pg18_migrated_tests`` on 5544) or a per-run temporary database
       created for this suite. Port 5433 is retired and no longer accepted.
    2. **What may be done there.** On the authoritative database, statements that
       destroy records -- ``DROP``, ``TRUNCATE``, ``DELETE``, ``ALTER ... DROP``,
       role changes -- are refused at the connection, whatever the test intended.
       The owner's protection list is the reason: assessments, ledgers, spent
       authorizations, historical objectives and questionnaire responses must
       survive automated testing.

    Tests that need to destroy something must run in a
    ``project1_pg18_test_*`` database created for that run. That is the only
    place a ``DROP`` is allowed, and it is not a persistent environment.

    Escape hatch: ``SITEWISE_TEST_ISOLATION=off`` downgrades the *location*
    refusal to a warning for a consciously accepted smoke run. It does not
    disable the destructive-statement guard -- that one has no override, because
    the records it protects cannot be recreated from the repository.
    """
    from sqlalchemy import event, text

    from sitewise.db.session import engine

    override = os.environ.get(ISOLATION_OVERRIDE_ENV, "").strip().lower()
    with engine.connect() as conn:
        db, port = conn.execute(
            text("SELECT current_database(), inet_server_port()")
        ).one()
    identity = f"{db}@{port}"
    temporary = str(db).startswith(TEMPORARY_DATABASE_PREFIX)
    authoritative = db == AUTHORITATIVE_DATABASE and int(port) == AUTHORITATIVE_PORT

    problems = []
    if db in NEVER_TEST_DATABASES:
        problems.append(f"{db!r} must never be a test target")
    if not (authoritative or temporary):
        problems.append(
            f"{db!r} on port {port} is not the authoritative database "
            f"({AUTHORITATIVE_DATABASE}@{AUTHORITATIVE_PORT}) and is not a "
            f"per-run temporary database ({TEMPORARY_DATABASE_PREFIX}*)"
        )
    if int(port) != AUTHORITATIVE_PORT:
        problems.append(
            f"port {port} is not the authoritative cluster port {AUTHORITATIVE_PORT}"
        )

    if problems:
        message = (
            "TEST ISOLATION REFUSED: "
            + "; ".join(problems)
            + f" (connected to {identity}). Point DATABASE_URL at "
            + f"{AUTHORITATIVE_DATABASE} on 127.0.0.1:{AUTHORITATIVE_PORT}, or at a "
            + f"{TEMPORARY_DATABASE_PREFIX}* database created for this run, or set "
            + f"{ISOLATION_OVERRIDE_ENV}=off to acknowledge the risk explicitly."
        )
        if override == "off":
            warnings.warn(message + " -- OVERRIDDEN, data will be written here.", stacklevel=1)
        else:
            # 97 is outside pytest's own 0-5 range so "isolation refused" can
            # never be mistaken for "internal error" in CI.
            pytest.exit(message, returncode=97)

    if authoritative:
        _install_destructive_statement_guard(engine, db)

    # Keep the trainer's report out of the tracked reference directory.
    os.environ.setdefault(
        "SITEWISE_ML_EVAL_DIR", str(tmp_path_factory.mktemp("ml_reference_eval"))
    )
    return identity


def _install_destructive_statement_guard(engine, database: str) -> None:
    """Refuse record-destroying statements on the authoritative database.

    Attached to the engine the application uses, so a test cannot reach the
    authoritative records by opening its own session from the same engine. It is
    a *safety net for the harness*, not an application security control: the real
    protection is that no production path issues these statements, and the RLS
    policies and append-only triggers are what defend the data in service.

    ``CREATE TEMPORARY TABLE`` and writes to temporary tables are unaffected --
    a scratch table inside a test session destroys nothing.
    """
    import re

    from sqlalchemy import event

    patterns = [re.compile(p, re.IGNORECASE) for p in DESTRUCTIVE_STATEMENTS]
    marker = "_sitewise_destructive_guard"

    if getattr(engine, marker, False):
        return
    setattr(engine, marker, True)

    def _block(conn, cursor, statement, parameters, context, executemany):
        stripped = statement.lstrip()
        # Temporary-table DDL is scoped to the session and destroys no record.
        if "TEMPORARY" in stripped[:40].upper():
            return
        for pattern in patterns:
            if pattern.match(stripped):
                raise RuntimeError(
                    "DESTRUCTIVE STATEMENT REFUSED on the authoritative database "
                    f"{database!r}: {stripped.splitlines()[0][:120]!r}. "
                    "Tests that must destroy records belong in a "
                    f"{TEMPORARY_DATABASE_PREFIX}* database created for that run."
                )

    event.listen(engine, "before_cursor_execute", _block)


@pytest.fixture(scope="session", autouse=True)
def _shap_process_warm():
    """Tests exercise a BOOTED server: in production the lifespan warm-up
    thread completes the one-off SHAP compilation seconds after start, after
    which explanation paths compute synchronously on a cache miss. Mark the
    test process warm up-front so that contract stays deterministic here (the
    cold-process "pending" behaviour has its own focused tests)."""
    from sitewise.ml import shap_explainer

    shap_explainer.mark_warm()
    yield


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def make_token(
    *,
    sub: str | None = None,
    email: str = "user@jwks-test.example",
    role_claims: dict | None = None,
    algorithm: str = "ES256",
    issuer: str = TEST_ISSUER,
    audience: str | list[str] | None = TEST_AUDIENCE,
    expires_in: int = 600,
    issued_at: datetime | None = None,
    not_before: datetime | None = None,
    omit: tuple[str, ...] = (),
    key=None,
    headers: dict | None = None,
    aal: str | None = None,
    amr: list | None = None,
) -> str:
    """Craft a token exactly like Supabase would (or unlike it, for negatives).

    ``aal`` mirrors Supabase's authentication-assurance claim (``aal1`` =
    password only, ``aal2`` = password + verified MFA factor). Omitted for
    entrepreneur flows; staff flows pass it explicitly.
    """
    now = issued_at or datetime.now(timezone.utc)
    payload = {
        "sub": sub or str(uuid.uuid4()),
        "email": email,
        "email_verified": True,
        "phone": "",
        "aud": audience,
        "iss": issuer,
        "role": "authenticated",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in)).timestamp()),
        "session_id": str(uuid.uuid4()),
        "app_metadata": {"provider": "email", "providers": ["email"]},
        "user_metadata": role_claims or {"full_name": "Test User"},
    }
    if aal:
        payload["aal"] = aal
    if amr is not None:
        payload["amr"] = amr
    for field in omit:
        payload.pop(field, None)
    if not_before:
        payload["nbf"] = int(not_before.timestamp())
    signing_key = key or _private_key
    token_headers = {"kid": TEST_KID}
    if headers:
        token_headers.update(headers)
    return jwt.encode(payload, signing_key, algorithm=algorithm, headers=token_headers)


@pytest.fixture()
def cleanup_users(client):
    """Delete every test-created user row after the test finishes."""
    created: list[uuid.UUID] = []
    yield created

    from sqlmodel import Session

    from sitewise.db.session import engine
    from sitewise.repositories.user_repository import UserRepository

    with Session(engine) as session:
        repo = UserRepository(session)
        for user_id in created:
            repo.delete(user_id)


def register_user_id(tracker: list, user_id: uuid.UUID) -> uuid.UUID:
    tracker.append(user_id)
    return user_id
