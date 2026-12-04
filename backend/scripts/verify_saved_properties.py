"""Saved-properties runtime verification (CP-03 / CP-06).

Exercises the REAL FastAPI routes against the REAL database:

  * ``GET  /api/v1/saved-properties/me``
  * ``POST /api/v1/saved-properties/``
  * ``DELETE /api/v1/saved-properties/me/{property_ref}``

The verified identity dependency is overridden with a real row from
``public.users`` so no Supabase token is needed; every other dependency
(session, repository, catalogue check) is the production one.

Safety:
  * Uses a catalogue id the target user has NOT saved.
  * Restores the original state at the end (deletes only the row it created).
  * Fails loudly rather than reporting an empty success.

Usage:
    python scripts/verify_saved_properties.py [--user-id UUID] [--property-ref ID]
"""
from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, select  # noqa: E402

from sitewise.api.v1 import saved_properties  # noqa: E402
from sitewise.core.security import VerifiedToken  # noqa: E402
from sitewise.db.models.favourite_property import FavouriteProperty  # noqa: E402
from sitewise.db.models.user import User  # noqa: E402
from sitewise.db.session import engine  # noqa: E402
from sitewise.dependencies import AuthenticatedUser, get_active_user  # noqa: E402

DEFAULT_USER = "c6eada22-857b-49bd-8a1c-c6b77f879345"
DEFAULT_PROPERTY = "EP-01051"


def _identity(user_id: str) -> AuthenticatedUser:
    with Session(engine) as session:
        user = session.get(User, uuid.UUID(user_id))
        if user is None:
            raise SystemExit(f"User {user_id} not found in public.users")
        # Detach so the object survives the closed session.
        session.expunge(user)
    return AuthenticatedUser(
        token=VerifiedToken(
            subject=str(user.user_id),
            email=user.email,
            email_verified=True,
            session_id="verification",
            claims={"role": user.role},
        ),
        profile=user,
    )


def _app(user_id: str) -> TestClient:
    app = FastAPI()
    app.include_router(
        saved_properties.router,
        prefix="/api/v1/saved-properties",
        tags=["saved_properties"],
    )
    app.dependency_overrides[get_active_user] = lambda: _identity(user_id)
    return TestClient(app)


def _count(user_id: str) -> int:
    with Session(engine) as session:
        return len(
            session.exec(
                select(FavouriteProperty).where(
                    FavouriteProperty.user_id == uuid.UUID(user_id)
                )
            ).all()
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--user-id", default=DEFAULT_USER)
    parser.add_argument("--property-ref", default=DEFAULT_PROPERTY)
    args = parser.parse_args()

    failures: list[str] = []
    created_id: str | None = None
    before = _count(args.user_id)
    client = _app(args.user_id)

    # 1. Read the list (the original 500).
    r = client.get("/api/v1/saved-properties/me")
    print(f"GET  /me -> {r.status_code} ({len(r.json().get('saved', []))} saved)")
    if r.status_code != 200:
        failures.append(f"GET /me returned {r.status_code}: {r.text[:200]}")
    saved_refs = {row.get("property_ref") for row in r.json().get("saved", [])}

    # Safety: never touch a row this script did not create.
    if args.property_ref in saved_refs:
        print(
            f"REFUSING: {args.property_ref} is already saved by this user; "
            "choose another --property-ref."
        )
        return 2

    # 2. Create.
    r = client.post("/api/v1/saved-properties/", json={"property_ref": args.property_ref})
    print(f"POST /   -> {r.status_code} ({r.text[:160]})")
    if r.status_code not in (200, 201):
        failures.append(f"POST returned {r.status_code}: {r.text[:200]}")
    else:
        created_id = r.json().get("favorite_id")

    # 3. Idempotent re-save returns 200 with the same row.
    if created_id:
        r2 = client.post(
            "/api/v1/saved-properties/", json={"property_ref": args.property_ref}
        )
        print(f"POST / (again) -> {r2.status_code} same_id={r2.json().get('favorite_id') == created_id}")
        if r2.status_code != 200 or r2.json().get("favorite_id") != created_id:
            failures.append("Re-save was not idempotent")

    # 4. Persistence across a fresh engine connection (simulated restart).
    if created_id:
        with Session(engine) as fresh:
            fresh.expire_all()
            row = fresh.get(FavouriteProperty, uuid.UUID(created_id))
        print(f"fresh session read -> {'found' if row else 'MISSING'}")
        if row is None:
            failures.append("Created row did not persist across a new session")

    # 5. Delete by property ref (scoped to the token's user).
    if created_id is None:
        print("DELETE skipped: no row was created by this run")
    else:
        r = client.delete(f"/api/v1/saved-properties/me/{args.property_ref}")
        print(f"DELETE /me/{args.property_ref} -> {r.status_code}")
        if r.status_code != 204:
            failures.append(f"DELETE returned {r.status_code}: {r.text[:200]}")

    # 6. State restored exactly.
    after = _count(args.user_id)
    print(f"row count before={before} after={after}")
    if after != before:
        failures.append(f"Row count changed: {before} -> {after}")

    # 7. Cross-account isolation: another user's list is forbidden.
    other = "8a31a206-320a-4baa-91df-b1030c2f3877"
    r = client.get(f"/api/v1/saved-properties/user/{other}")
    print(f"GET /user/{{other}} -> {r.status_code} (expect 403)")
    if r.status_code != 403:
        failures.append(f"Cross-account read returned {r.status_code}, expected 403")

    print()
    if failures:
        print("FAIL:")
        for item in failures:
            print(" -", item)
        return 1
    print("PASS: saved-properties CRUD, persistence and isolation verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
