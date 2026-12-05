"""GoTrue admin-audit reads for the admin activity and login history pages.

The provider is faked: no Supabase call, no database row, and no credential
is needed. These tests lock the supported read path, exact filtering, the
count contract, and the honest unavailable/truncated states.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from sitewise.core.supabase_admin import SupabaseAdminError
from sitewise.services import security_audit_service as audit


class _Result:
    def __init__(self, data):
        self.data = data or []
        self.count = len(self.data)


class _Query:
    def __init__(self, data):
        self._data = data

    def select(self, *args, **kwargs):
        return self

    def in_(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def or_(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def filter(self, *args, **kwargs):
        return self

    def execute(self):
        return _Result(self._data)


class _FakeClient:
    def __init__(self, users):
        self.users = users

    def table(self, name):
        if name == "users":
            return _Query(self.users)
        return _Query([])


class _FakeService:
    """SupabaseAdminService seam with a real PostgREST-shaped ``client``."""

    def __init__(self, rows, *, users=None, error=None):
        self.rows = rows
        self.error = error
        self.calls: list[dict] = []
        self.client = _FakeClient(users or [])

    def admin_audit_log(self, *, query=None, page=1, per_page=200):
        self.calls.append({"query": query, "page": page, "per_page": per_page})
        if self.error:
            raise self.error
        return list(self.rows), len(self.rows)


def _row(action, *, actor="a1", when=None, log_type="account"):
    return {
        "id": f"id-{action}-{actor}",
        "payload": {
            "action": action,
            "actor_id": actor,
            "actor_username": f"{actor}@sitewise.test",
            "log_type": log_type,
        },
        "created_at": when or datetime.now(timezone.utc).isoformat(),
        "ip_address": "127.0.0.1",
    }


@pytest.fixture(autouse=True)
def _clear_probe_cache():
    audit._probe_cache.clear()
    yield
    audit._probe_cache.clear()


def test_source_probe_uses_gotrue_admin_endpoint():
    svc = _FakeService([])
    available, detail = audit._auth_source_status(svc)
    assert available is True
    assert "auth.audit_log_entries" in detail
    assert "GoTrue admin audit endpoint" in detail
    assert svc.calls == [{"query": None, "page": 1, "per_page": 1}]
    # Cached: a second request must not hit the provider again.
    assert audit._auth_source_status(svc)[0] is True
    assert len(svc.calls) == 1


def test_source_probe_reports_404_without_postgrest_schema_hint():
    svc = _FakeService([], error=SupabaseAdminError("GoTrue admin audit call failed (404)."))
    available, detail = audit._auth_source_status(svc)
    assert available is False
    assert "auth.audit_log_entries" in detail
    assert "404" in detail


def test_login_history_reads_success_only_and_derives_summary_from_full_scan():
    now = datetime.now(timezone.utc)
    rows = [
        _row("login", actor="a1", when=now.isoformat()),
        _row(
            "login",
            actor="a2",
            when=(now - timedelta(days=3)).isoformat(),
        ),
        _row("user_login_attempt", actor="a3", when=now.isoformat()),
        _row("token_refreshed", actor="a1", when=now.isoformat()),
    ]
    svc = _FakeService(rows)
    page = audit.list_login_history(svc, page=1, page_size=2, period="all")
    assert page["available"] is True
    assert page["total"] == 2
    assert [event["user_id"] for event in page["events"]] == ["a1", "a2"]
    assert page["summary"]["today"] == 1
    assert page["summary"]["unique_today"] == 1
    assert page["summary"]["last_7_days"] == 2
    assert page["history_from"] == (now - timedelta(days=3)).isoformat()
    # The availability probe runs first; the actual readers use action:login.
    assert svc.calls[0]["query"] is None
    assert all(call["query"] == "action:login" for call in svc.calls[1:])


def test_login_history_today_uses_malaysia_day_boundary():
    now = datetime.now(timezone.utc)
    previous_myt_day = audit._myt_day_start_utc() - timedelta(hours=1)
    rows = [
        _row("login", actor="a1", when=now.isoformat()),
        _row("login", actor="a2", when=previous_myt_day.isoformat()),
    ]
    page = audit.list_login_history(_FakeService(rows), period="today")
    assert page["total"] == 1
    assert page["events"][0]["user_id"] == "a1"


def test_login_history_returns_unavailable_state_when_probe_fails():
    svc = _FakeService([], error=SupabaseAdminError("GoTrue admin audit call failed (404)."))
    page = audit.list_login_history(svc)
    assert page["available"] is False
    assert page["events"] == []
    assert page["summary"]["today"] is None
    assert "auth.audit_log_entries" in page["notes"][0]


def test_auth_query_filters_exactly_and_keeps_full_total(monkeypatch):
    monkeypatch.setattr(audit, "_AUDIT_SCAN_CAP", 100)
    now = datetime.now(timezone.utc)
    rows = [
        _row("login", when=now.isoformat()),
        _row("token_refreshed", when=now.isoformat()),
        _row("verification_attempted", when=now.isoformat(), log_type="factor"),
    ]
    svc = _FakeService(rows)
    auth_page = audit._auth_query(
        svc,
        category="auth",
        result="all",
        search="",
        role_ids=None,
        date_from=None,
        date_to=None,
        offset=0,
        limit=1,
        want_count=True,
    ).execute()
    assert auth_page.count == 2
    assert len(auth_page.data) == 1
    assert auth_page.truncated is False

    mfa_page = audit._auth_query(
        svc,
        category="mfa",
        result="all",
        search="",
        role_ids=None,
        date_from=None,
        date_to=None,
        offset=0,
        limit=10,
        want_count=True,
    ).execute()
    assert mfa_page.count == 1
    assert mfa_page.data[0]["payload"]["action"] == "verification_attempted"
    assert {"query": "type:factor", "page": 1, "per_page": audit._GOTRUE_PAGE_SIZE} in svc.calls


def test_security_audit_reports_scan_cap(monkeypatch):
    monkeypatch.setattr(audit, "_AUDIT_SCAN_CAP", 1)
    svc = _FakeService(
        [
            _row("login"),
            _row("login", actor="a2"),
        ]
    )
    result = audit.list_security_audit(svc, category="auth", page=1, page_size=10)
    assert result["total"] == 1
    assert any("safety cap" in note for note in result["notes"])
