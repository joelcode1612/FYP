"""Non-database security tests for address-confirmation evidence.

The old implementation signed tokens with a source-committed fallback key when
``SECRET_KEY`` was empty. That made every deployment's evidence forgeable. These
tests pin the replacement contract:

* no key -> no token is issued and no token is accepted;
* a configured key -> legitimate tokens verify;
* a modified body, a foreign key and an expired token are rejected.

Nothing here opens a database connection or calls a provider.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

import pytest

from sitewise.core.config import settings
from sitewise.services import address_preview_service as aps

TEST_KEY = "unit-test-only-address-confirmation-signing-key"


def _issue(**overrides):
    values = {
        "address_hash": "a" * 64,
        "match_class": "precise",
        "status": "validated",
        "formatted_address": "1 Jalan Test, 47800 Petaling Jaya, Selangor",
        "latitude": 3.1,
        "longitude": 101.6,
        "provider": "unit-test",
    }
    values.update(overrides)
    return aps.issue_confirmation_token(**values)


def _sign(body: str, key: str) -> str:
    return hmac.new(key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()


def test_missing_signing_key_issues_nothing_and_accepts_nothing(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "")

    assert aps.signing_configured() is False
    with pytest.raises(aps.AddressConfirmationUnavailable):
        _issue()

    # Even a well-formed token signed with a guessed/public key is rejected.
    body = base64.urlsafe_b64encode(
        json.dumps({"v": 1, "ex": int(time.time()) + 60}).encode("utf-8")
    ).decode("ascii").rstrip("=")
    forged = f"{body}.{_sign(body, 'sitewise.address-confirmation.fallback-v1')}"
    assert aps.verify_confirmation_token(forged) is None


def test_configured_key_round_trips(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", TEST_KEY)

    token = _issue()
    payload = aps.verify_confirmation_token(token)

    assert payload is not None
    assert payload["ah"] == "a" * 64
    assert payload["mc"] == "precise"
    assert payload["la"] == pytest.approx(3.1)
    assert payload["lo"] == pytest.approx(101.6)


def test_modified_token_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", TEST_KEY)

    token = _issue()
    body, _, signature = token.partition(".")
    tampered_body = body[:-1] + ("A" if body[-1] != "A" else "B")

    assert aps.verify_confirmation_token(f"{tampered_body}.{signature}") is None
    assert aps.verify_confirmation_token(f"{body}.{'0' * len(signature)}") is None


def test_foreign_key_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", TEST_KEY)

    body = base64.urlsafe_b64encode(
        json.dumps(
            {
                "v": 1,
                "ah": "a" * 64,
                "mc": "precise",
                "st": "validated",
                "fa": "1 Jalan Test",
                "la": 3.1,
                "lo": 101.6,
                "pv": "attacker",
                "ex": int(time.time()) + 60,
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
    ).decode("ascii").rstrip("=")

    assert aps.verify_confirmation_token(f"{body}.{_sign(body, 'another-key')}") is None


def test_expired_token_is_rejected(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", TEST_KEY)
    monkeypatch.setattr(aps, "CONFIRMATION_TOKEN_TTL_SECONDS", -1)

    token = _issue()
    assert aps.verify_confirmation_token(token) is None
