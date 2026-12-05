"""Security & activity audit retrieval (service layer).

Coordinates the two audit sources behind the admin "System activity" page
(`/admin/activity`) into one normalized, server-filtered response.

Sources
-------
1. ``public.role_change_audit`` (Supabase PostgREST via the service-role
   adapter) — the EXISTING administrative feed. Unchanged: the legacy
   ``GET /api/v1/staff/audit`` endpoint still serves the same rows to its
   existing consumers; this service adds filtering/pagination on top.
2. ``auth.audit_log_entries`` (GoTrue) — the authentication/MFA event
   history, read through GoTrue's documented admin endpoint
   ``GET /auth/v1/admin/audit`` with the server-only service key. Hosted
   Supabase PostgREST does not expose the ``auth`` schema (``db-schemas``
   defaults to ``public, storage``), so a PostgREST ``schema('auth')`` query
   cannot work here; the admin endpoint is the supported read path and needs
   no project configuration change. GoTrue supports only coarse ``query``
   scopes (``author:``, ``action:``, ``type:``) plus page/per_page, so exact
   action, date and actor filters are applied in this backend over a bounded
   scan. Reaching the scan cap is reported in ``notes`` — never silent.

Verified GoTrue behaviour (supabase/auth ``internal/models/audit_log_entry.go``
and ``internal/api/mfa.go``, project master):

* Audit entries are written inside the SUCCESS transaction only. Failed
  sign-ins and failed MFA verifications are NOT recorded anywhere in
  ``auth.audit_log_entries`` — this service reports that limitation rather
  than inventing failure events.
* Action strings are stable names (``login``, ``user_signedup``,
  ``verification_attempted``, ``factor_unenrolled``, ...) and each payload
  carries GoTrue's own classification in ``log_type`` (``account`` /
  ``token`` / ``user`` / ``factor``), which is used for category mapping —
  no invented event-type codes.

Security properties
-------------------
* Read-only: nothing in this module writes to either audit source.
* Auth payloads are reduced to a safe allow-list (action, actor id/email,
  log type, SSO flag); traits and every other payload key are dropped.
  Tokens, OTPs, recovery codes and TOTP secrets never appear in GoTrue
  audit rows, and no credential material is produced here either.
* Every query is executed with the service-role key from the backend only.
"""

from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sitewise.core.supabase_admin import (
    SupabaseAdminError,
    SupabaseAdminService,
)
from sitewise.domain import rbac

logger = logging.getLogger("sitewise.security_audit")

ADMIN_SOURCE = "SiteWise staff audit"
AUTH_SOURCE = "Supabase Auth"

#: Upper bound on rows pulled per source when the "All activity" tab merges
#: two sources in memory. Documented in the response notes when truncation
#: actually happens — never silently.
_MERGE_WINDOW = 500

#: Auth-source availability probe cache (seconds). A transient provider
#: failure is retried after this window; a search does not hammer the API.
_PROBE_TTL_SECONDS = 120.0

#: GoTrue's admin audit API has no exact/date filters. Reads are bounded so an
#: admin page can never download an unbounded history; hitting the cap is
#: disclosed in the response notes instead of silently undercounting.
_AUDIT_SCAN_CAP = 20_000
_GOTRUE_PAGE_SIZE = 1_000

_probe_cache: dict[str, tuple[float, bool, str]] = {}

# ---------------------------------------------------------------------------
# GoTrue action vocabulary (verified against supabase/auth master)
# ---------------------------------------------------------------------------

#: Actions whose payload ``log_type`` is ``factor`` — the MFA category.
AUTH_MFA_ACTIONS = frozenset(
    {
        "factor_in_progress",
        "factor_unenrolled",
        "factor_deleted",
        "factor_updated",
        "challenge_created",
        "verification_attempted",
        "recovery_codes_generated",
        "recovery_codes_verified",
        "recovery_codes_regenerated",
        "recovery_codes_deleted",
    }
)

#: Actions that complete something (green "Successful" in the table).
AUTH_SUCCESS_ACTIONS = frozenset(
    {
        "login",
        "user_signedup",
        "invite_accepted",
        "user_updated_password",
        "user_reauthenticate_requested",
        "verification_attempted",
        "factor_unenrolled",
        "factor_deleted",
        "recovery_codes_verified",
        "identity_linked",
        "identity_unlinked",
    }
)

#: Safe, human labels per known GoTrue action. Unknown actions render their
#: raw action name with a neutral tone — nothing is invented.
AUTH_LABELS: dict[str, str] = {
    "login": "Sign-in successful",
    "logout": "Sign-out",
    "user_signedup": "Account registered",
    "user_repeated_signup": "Repeat registration attempt",
    "user_invited": "Account invitation sent",
    "invite_accepted": "Invitation accepted",
    "user_deleted": "Account deleted",
    "user_modified": "Account details updated",
    "user_recovery_requested": "Password recovery requested",
    "user_reauthenticate_requested": "Re-authentication completed",
    "user_confirmation_requested": "Confirmation email sent",
    "user_updated_password": "Password updated",
    "token_revoked": "Session token revoked",
    "token_refreshed": "Session token refreshed",
    "factor_in_progress": "MFA factor enrollment completed",
    "factor_unenrolled": "MFA factor removed",
    "factor_deleted": "MFA factor deleted",
    "factor_updated": "MFA factor updated",
    "challenge_created": "MFA challenge created",
    "verification_attempted": "MFA verification successful",
    "identity_linked": "Identity linked",
    "identity_unlinked": "Identity unlinked",
    "passkey_created": "Passkey created",
    "passkey_updated": "Passkey updated",
    "passkey_deleted": "Passkey deleted",
    "recovery_codes_generated": "MFA recovery codes generated",
    "recovery_codes_verified": "MFA recovery code used",
    "recovery_codes_regenerated": "MFA recovery codes regenerated",
    "recovery_codes_deleted": "MFA recovery codes deleted",
}

#: The existing administrative actions written by staff.py operations.
ADMIN_LABELS: dict[str, str] = {
    "staff.invited": "Agent invitation sent",
    "staff.role_granted": "Staff role granted",
    "staff.activated": "Account activated",
    "staff.suspended": "Account suspended",
    "staff.reactivated": "Account reactivated",
    "staff.status_changed": "Account status changed",
    "staff.onboarding_completed": "Agent onboarding completed",
    "staff.mfa_factor_reset": "MFA factor reset (administrator)",
    "staff.invitation_revoked": "Invitation revoked",
    "company.registered": "Company registered",
    "listing.assigned": "Listing assigned to agent",
}


def _admin_label(action: str) -> str:
    if action in ADMIN_LABELS:
        return ADMIN_LABELS[action]
    if not action:
        return "Administrative action"
    # Generic fallback: 'staff.invitation_revoked' -> 'Invitation revoked'.
    tail = action.rsplit(".", 1)[-1].replace("_", " ").strip()
    return tail[:1].upper() + tail[1:] if tail else action


def _auth_label(action: str) -> str:
    if action in AUTH_LABELS:
        return AUTH_LABELS[action]
    return f"Auth event: {action}" if action else "Auth event"


def _prettify_role(role: str | None) -> str | None:
    """``admin`` -> ``Administrator`` etc. Legacy aliases first."""
    if not role:
        return None
    canonical = rbac.canonical_role(role)
    return {
        rbac.ROLE_ADMIN: "Administrator",
        rbac.ROLE_OWNER: "Property Owner",
        rbac.ROLE_AGENT: "Agent",
        rbac.ROLE_ENTREPRENEUR: "Entrepreneur",
    }.get(canonical)


# ---------------------------------------------------------------------------
# Source availability probe
# ---------------------------------------------------------------------------


def _auth_source_status(service: SupabaseAdminService) -> tuple[bool, str]:
    """Can this backend read ``auth.audit_log_entries`` right now?

    Cached for a short window so a search does not hammer the provider.
    The probe uses GoTrue's admin audit endpoint, which is the supported
    read path on hosted Supabase.
    """
    cached = _probe_cache.get("auth")
    now = time.monotonic()
    if cached and now - cached[0] < _PROBE_TTL_SECONDS:
        return cached[1], cached[2]
    try:
        service.admin_audit_log(page=1, per_page=1)
    except Exception as exc:  # noqa: BLE001 — any failure = honestly unavailable
        raw = str(getattr(exc, "message", None) or exc)
        lowered = raw.lower()
        if "api key" in lowered or "unregistered" in lowered or "invalid key" in lowered:
            detail = (
                "auth.audit_log_entries cannot be read: the backend's service "
                "key was rejected by the Supabase project (key rotated or "
                "misconfigured SUPABASE_SECRET_KEY). This also affects the "
                "administrative feed. Sign-in / registration / MFA events are "
                "therefore not shown."
            )
        elif "404" in raw or "not found" in lowered:
            detail = (
                "auth.audit_log_entries is not reachable through this backend: "
                "the GoTrue admin audit endpoint returned 404 for the "
                "configured Supabase project (wrong SUPABASE_URL or the audit "
                "endpoint is disabled). Sign-in / registration / MFA events "
                "are therefore not shown."
            )
        else:
            detail = (
                "auth.audit_log_entries cannot be read right now "
                f"({type(exc).__name__}). Sign-in / registration / MFA events "
                "from Supabase are therefore not shown."
            )
        logger.info("auth audit source probe failed: %s", type(exc).__name__)
        _probe_cache["auth"] = (now, False, detail)
        return False, detail
    detail = (
        "auth.audit_log_entries read via the GoTrue admin audit endpoint with "
        "the backend service key. Note: GoTrue writes audit entries on success "
        "only — failed sign-ins and failed MFA verifications are not recorded "
        "by this source."
    )
    _probe_cache["auth"] = (now, True, detail)
    return True, detail


# ---------------------------------------------------------------------------
# Query construction (server-side filtering + pagination)
# ---------------------------------------------------------------------------


def _sanitize_search(raw: str | None) -> str:
    """Strip PostgREST logical-operator syntax so a search term cannot inject
    extra ``or=`` clauses. What remains is matched as a literal fragment."""
    cleaned = (raw or "").strip()[:120]
    return "".join(c for c in cleaned if c not in "(),\"'\\")


def _maybe_uuid(search: str) -> str | None:
    try:
        return str(uuid.UUID(search))
    except (ValueError, AttributeError, TypeError):
        return None


def _admin_count_mfa(service: SupabaseAdminService) -> bool:
    """Does the administrative feed carry any MFA action at all? Used only to
    state the MFA source strip accurately."""
    try:
        result = (
            service.client.table("role_change_audit")
            .select("action", count="exact")
            .filter("action", "like", "*mfa*")
            .limit(1)
            .execute()
        )
    except Exception:  # noqa: BLE001 — status information must never 500 the page
        return False
    return bool((result.count or 0) > 0 or result.data)


def _admin_query(
    service: SupabaseAdminService,
    *,
    category: str,
    result: str,
    search: str,
    role_ids: list[str] | None,
    date_from: str | None,
    date_to: str | None,
    offset: int,
    limit: int,
    want_count: bool,
):
    query = service.client.table("role_change_audit").select(
        "*", count="exact" if want_count else None
    )
    if category == "admin":
        query = query.filter("action", "nlike", "*mfa*")
    elif category == "mfa":
        query = query.filter("action", "like", "*mfa*")
    if result == "success":
        query = query.eq("action_status", "success")
    elif result == "failed":
        # Rows are written after successful operations, so anything other
        # than 'success' is the honest "failed" bucket (e.g. a manually
        # corrected row); 'info' has no administrative counterpart.
        query = query.neq("action_status", "success")
    if date_from:
        query = query.gte("changed_at", date_from)
    if date_to:
        query = query.lte("changed_at", date_to)
    if role_ids is not None:
        if not role_ids:
            # No account carries this role: a deterministic empty result is
            # the correct answer, not an unfiltered fallback.
            query = query.filter("user_id_affected", "is", None)
        else:
            query = query.in_("user_id_affected", role_ids)
    if search:
        terms = [f"action.ilike.*{search}*"]
        if "@" in search or len(search) >= 3:
            terms.append(f"affected_email_snapshot.ilike.*{search}*")
        terms.append(f"details->>performed_by_email.ilike.*{search}*")
        as_uuid = _maybe_uuid(search)
        if as_uuid:
            terms.insert(0, f"user_id_affected.eq.{as_uuid}")
            terms.append(f"entity_id.eq.{as_uuid}")
        query = query.or_(",".join(terms))
    return query.order("changed_at", desc=True).range(offset, offset + limit - 1)


def _parse_ts(value: str | None) -> datetime | None:
    """Parse GoTrue/ISO timestamps to aware UTC for correct comparisons."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _fetch_auth_rows(
    service: SupabaseAdminService, *, query: str | None = None
) -> tuple[list[dict[str, Any]], bool]:
    """Read auth rows via GoTrue admin API, bounded by ``_AUDIT_SCAN_CAP``.

    GoTrue supports only coarse ``query`` scopes and offset pagination, so
    exact filters are applied by :func:`_auth_rows` after the bounded fetch.
    The boolean is True when the source has more rows than were read.
    """
    rows: list[dict[str, Any]] = []
    page = 1
    total = 0
    while True:
        batch, reported = service.admin_audit_log(
            query=query, page=page, per_page=_GOTRUE_PAGE_SIZE
        )
        total = int(reported)
        rows.extend(batch)
        if not batch or len(rows) >= min(total, _AUDIT_SCAN_CAP):
            break
        page += 1
    bounded = rows[:_AUDIT_SCAN_CAP]
    truncated = total > len(bounded)
    return bounded, truncated


def _auth_matches(
    row: dict[str, Any],
    *,
    category: str,
    result: str,
    search: str,
    role_ids: list[str] | None,
    date_from: str | None,
    date_to: str | None,
) -> bool:
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    action = str(payload.get("action") or "")
    log_type = str(payload.get("log_type") or "")
    actor_id = str(payload.get("actor_id") or "")
    created = _parse_ts(row.get("created_at"))
    if category == "auth" and log_type == "factor":
        return False
    if category == "mfa" and log_type != "factor":
        return False
    if result == "success" and action not in AUTH_SUCCESS_ACTIONS:
        return False
    if result == "info":
        known_non_success = set(AUTH_LABELS) - AUTH_SUCCESS_ACTIONS
        if action not in known_non_success:
            return False
    if result == "failed":
        # GoTrue records only successful operations; never invent failures.
        return False
    if role_ids is not None and actor_id not in role_ids:
        return False
    start = _parse_ts(date_from)
    end = _parse_ts(date_to)
    if start and (created is None or created < start):
        return False
    if end and (created is None or created > end):
        return False
    if search:
        lowered = search.lower()
        terms = [action.lower(), str(payload.get("actor_username") or "").lower()]
        if "@" in search or len(search) >= 3:
            terms.append(str(payload.get("actor_name") or "").lower())
        if not any(lowered in term for term in terms if term):
            as_uuid = _maybe_uuid(search)
            if not (
                (as_uuid and actor_id == as_uuid)
                or (as_uuid and str(row.get("id") or "") == as_uuid)
            ):
                return False
    return True


class _AuthResult:
    """PostgREST-shaped result so callers keep one response contract."""

    def __init__(
        self, rows: list[dict[str, Any]], total: int, truncated: bool
    ):
        self.data = rows
        self.count = int(total)
        self.truncated = truncated

    def execute(self) -> "_AuthResult":
        return self


def _auth_query(
    service: SupabaseAdminService,
    *,
    category: str,
    result: str,
    search: str,
    role_ids: list[str] | None,
    date_from: str | None,
    date_to: str | None,
    offset: int,
    limit: int,
    want_count: bool,
) -> _AuthResult:
    """Server-filtered auth rows from GoTrue's admin audit endpoint.

    A ``type:factor`` scope narrows the MFA tab at the provider; all other
    predicates are exact, local checks over the bounded scan.
    """
    query = "type:factor" if category == "mfa" else None
    rows, truncated = _fetch_auth_rows(service, query=query)
    filtered = [
        row
        for row in rows
        if _auth_matches(
            row,
            category=category,
            result=result,
            search=search,
            role_ids=role_ids,
            date_from=date_from,
            date_to=date_to,
        )
    ]
    filtered.sort(
        key=lambda row: _parse_ts(row.get("created_at")) or datetime.min.replace(
            tzinfo=timezone.utc
        ),
        reverse=True,
    )
    return _AuthResult(filtered[offset : offset + limit], len(filtered), truncated)


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------


def _admin_event(row: dict[str, Any], roles: dict[str, str]) -> dict[str, Any]:
    action = str(row.get("action") or "")
    details = row.get("details") if isinstance(row.get("details"), dict) else {}
    affected_id = str(row.get("user_id_affected") or "")
    affected_role = roles.get(affected_id) or _prettify_role(
        row.get("new_role") or row.get("old_role")
    )
    return {
        "id": f"admin:{row.get('entity_id') or affected_id}:{row.get('changed_at') or ''}",
        "category": "mfa" if "mfa" in action else "admin",
        "action": action,
        "title": _admin_label(action),
        "summary": "Administrative action recorded by the SiteWise staff "
        "audit feed when the operation completed.",
        "affected_email": str(row.get("affected_email_snapshot") or ""),
        "affected_user_id": affected_id,
        "performed_by_email": str(
            (details or {}).get("performed_by_email")
            or row.get("performed_by_email")
            or ""
        ),
        "performed_by_user_id": str(row.get("changed_by_user_id") or ""),
        "role": affected_role,
        "created_at": str(row.get("changed_at") or ""),
        "result": "success" if row.get("action_status") == "success" else "failed",
        "source": ADMIN_SOURCE,
        "details": {
            "entity_type": str(row.get("entity_type") or ""),
            "entity_id": str(row.get("entity_id") or ""),
            "previous_role": _prettify_role(row.get("old_role")),
            "new_role": _prettify_role(row.get("new_role")),
            "previous_status": row.get("old_account_status"),
            "new_status": row.get("new_account_status"),
        },
    }


def _auth_event(row: dict[str, Any], roles: dict[str, str]) -> dict[str, Any]:
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    action = str(payload.get("action") or "")
    log_type = str(payload.get("log_type") or "")
    actor_id = str(payload.get("actor_id") or "")
    category = "mfa" if (log_type == "factor" or action in AUTH_MFA_ACTIONS) else "auth"
    result = "success" if action in AUTH_SUCCESS_ACTIONS else "info"
    label = _auth_label(action)
    # Safe allow-list ONLY: action, actor id/email, log type, SSO flag, ip.
    # Traits and any other payload keys are dropped, never forwarded.
    details: dict[str, Any] = {"log_type": log_type or None}
    if payload.get("actor_via_sso") is not None:
        details["sign_in_method"] = (
            "SSO" if payload.get("actor_via_sso") else "Direct"
        )
    ip = str(row.get("ip_address") or "")
    if ip:
        details["ip_address"] = ip
    return {
        "id": f"auth:{row.get('id') or ''}",
        "category": category,
        "action": action,
        "title": label,
        "summary": "Authentication event recorded by Supabase Auth when the "
        "action completed successfully.",
        "affected_email": str(payload.get("actor_username") or ""),
        "affected_user_id": actor_id,
        "performed_by_email": "",  # self-service: the actor is the account
        "performed_by_user_id": actor_id,
        "role": roles.get(actor_id),
        "created_at": str(row.get("created_at") or ""),
        "result": result,
        "source": AUTH_SOURCE,
        "details": details,
    }


def _roles_for(service: SupabaseAdminService, ids: list[str]) -> dict[str, str]:
    """Resolve affected-account roles from the authoritative ``public.users``
    profile. Best-effort: a role the identity DB does not carry stays ``None``
    and the UI renders it as unknown — never a guess."""
    clean = [i for i in ids if i]
    if not clean:
        return {}
    try:
        result = (
            service.client.table("users")
            .select("user_id,role")
            .in_("user_id", clean)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001 — enrichment failure must not fail the page
        logger.warning("role resolution failed: %s", type(exc).__name__)
        return {}
    roles: dict[str, str] = {}
    for row in result.data or []:
        pretty = _prettify_role(str(row.get("role") or ""))
        if row.get("user_id") and pretty:
            roles[str(row["user_id"])] = pretty
    return roles


def _role_ids_for(service: SupabaseAdminService, role_value: str) -> list[str] | None:
    """Ids of accounts carrying the requested role (server-side role filter).

    ``None`` means "no role filter". ``[]`` means the role genuinely has no
    accounts, which must produce an empty page rather than unfiltered rows.
    """
    canonical = rbac.LEGACY_ROLE_ALIASES.get(role_value, role_value)
    if canonical not in rbac.ALL_ROLES:
        return None
    try:
        result = (
            service.client.table("users")
            .select("user_id")
            .eq("role", canonical)
            .limit(_MERGE_WINDOW)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("role filter resolution failed: %s", type(exc).__name__)
        return None
    return [str(r["user_id"]) for r in (result.data or []) if r.get("user_id")]


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


def list_security_audit(
    service: SupabaseAdminService,
    *,
    page: int = 1,
    page_size: int = 25,
    category: str = "all",
    search: str = "",
    result: str = "all",
    role: str = "all",
    date_from: str | None = None,
    date_to: str | None = None,
) -> dict[str, Any]:
    """Normalized read for the System activity page.

    Keeps ``GET /api/v1/staff/audit`` untouched; this is the additive,
    filterable, paginated read the page uses. Administrative filters run in
    PostgREST; auth filters run in this backend over a bounded GoTrue admin
    audit scan (GoTrue has no exact/date filters). A cap hit is disclosed in
    ``notes`` rather than silently truncating the result.
    """
    offset = (page - 1) * page_size
    auth_available, auth_detail = _auth_source_status(service)
    search = _sanitize_search(search)
    role_ids = _role_ids_for(service, role) if role not in ("", "all") else None

    notes: list[str] = []
    events: list[dict[str, Any]] = []
    total = 0
    auth_total = 0
    admin_total = 0
    truncated_merge = False

    need_admin = category in ("all", "admin", "mfa")
    need_auth = category in ("all", "auth", "mfa") and auth_available

    if category == "auth" and not auth_available:
        # The tab exists but its only source is unavailable: say so instead
        # of showing admin rows under an Authentication tab.
        notes.append(
            "Authentication events are not available on this deployment — "
            "see the sign-in source status above."
        )

    admin_rows: list[dict[str, Any]] = []
    auth_rows: list[dict[str, Any]] = []

    if need_admin:
        try:
            response = _admin_query(
                service,
                category=category,
                result=result,
                search=search,
                role_ids=role_ids,
                date_from=date_from,
                date_to=date_to,
                offset=offset,
                limit=page_size,
                want_count=True,
            ).execute()
        except SupabaseAdminError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise SupabaseAdminError(f"Audit read failed: {exc}") from exc
        admin_rows = list(response.data or [])
        admin_total = int(response.count or 0)

    if need_auth:
        # Two-source categories merge bounded windows in memory. The auth
        # window is capped at _MERGE_WINDOW rows; anything older is reached
        # through the Authentication / MFA tab, which paginates its source
        # directly. State it — never silently.
        merge_cap = _MERGE_WINDOW
        try:
            response = _auth_query(
                service,
                category=category,
                result=result,
                search=search,
                role_ids=role_ids,
                date_from=date_from,
                date_to=date_to,
                offset=offset if category != "all" else 0,
                limit=page_size if category != "all" else merge_cap,
                want_count=True,
            ).execute()
        except SupabaseAdminError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise SupabaseAdminError(f"Auth audit read failed: {exc}") from exc
        auth_rows = list(response.data or [])
        auth_total = int(response.count or 0)
        if response.truncated:
            notes.append(
                "The authentication source scan reached its "
                f"{_AUDIT_SCAN_CAP:,}-row safety cap; older events are not "
                "included in the counts or table."
            )
        if category == "all" and auth_total > len(auth_rows):
            truncated_merge = True

    if category == "all":
        total = admin_total + auth_total
        ids = [
            *(r.get("user_id_affected") or "" for r in admin_rows),
            *(str((r.get("payload") or {}).get("actor_id") or "") for r in auth_rows),
        ]
        roles = _roles_for(service, ids)
        events = [
            *(_admin_event(r, roles) for r in admin_rows),
            *(_auth_event(r, roles) for r in auth_rows),
        ]
        events.sort(key=lambda e: e["created_at"] or "", reverse=True)
        events = events[offset : offset + page_size]
        if truncated_merge:
            notes.append(
                "The merged All-activity view includes the most recent "
                f"{_MERGE_WINDOW} authentication events; use the "
                "Authentication tab for full pagination of that source."
            )
    elif category == "auth":
        total = auth_total
        ids = [str((r.get("payload") or {}).get("actor_id") or "") for r in auth_rows]
        roles = _roles_for(service, ids)
        events = [_auth_event(r, roles) for r in auth_rows]
    elif category == "mfa":
        total = admin_total + auth_total
        ids = [
            *(r.get("user_id_affected") or "" for r in admin_rows),
            *(str((r.get("payload") or {}).get("actor_id") or "") for r in auth_rows),
        ]
        roles = _roles_for(service, ids)
        events = [
            *(_admin_event(r, roles) for r in admin_rows),
            *(_auth_event(r, roles) for r in auth_rows),
        ]
        events.sort(key=lambda e: e["created_at"] or "", reverse=True)
        events = events[offset : offset + page_size]
    else:  # admin
        total = admin_total
        ids = [r.get("user_id_affected") or "" for r in admin_rows]
        roles = _roles_for(service, ids)
        events = [_admin_event(r, roles) for r in admin_rows]

    if result == "failed" and category in ("auth", "all"):
        notes.append(
            "No failed authentication events are shown: GoTrue writes audit "
            "entries on success only, so failed sign-ins and failed MFA "
            "verifications are not recorded by the auth source."
        )

    admin_mfa_rows = _admin_count_mfa(service) if category != "auth" else False

    sources = {
        "administrative": {
            "available": True,
            "detail": "Existing public.role_change_audit feed — agent "
            "invitations, suspensions, role changes, MFA factor resets, "
            "listing assignments — with the performing administrator.",
        },
        "authentication": {
            "available": auth_available,
            "detail": auth_detail,
        },
        "mfa": {
            "available": auth_available or admin_mfa_rows,
            "detail": (
                auth_detail
                if not auth_available and not admin_mfa_rows
                else (
                    "Supabase MFA events (enrollment, verification success, "
                    "factor removal) are available from auth.audit_log_entries."
                    if auth_available
                    else "Administrator MFA actions (factor resets) come from "
                    "the existing staff audit feed; Supabase-side MFA "
                    "verification events are not available on this deployment."
                )
            ),
        },
    }

    return {
        "sources": sources,
        "events": events,
        "total": total,
        "page": page,
        "page_size": page_size,
        "notes": notes,
    }


# ---------------------------------------------------------------------------
# Login history (read-only, additive to the System activity feed)
# ---------------------------------------------------------------------------

#: GoTrue writes an audit entry for a SUCCESSFUL sign-in under this action.
#: MFA verification, token refresh, registration and invitations are different
#: actions and are deliberately excluded here.
LOGIN_ACTION = "login"

MYT = timezone(timedelta(hours=8))

_PERIOD_DAYS = {"today": 0, "7d": 7, "30d": 30}


def _myt_day_start_utc() -> datetime:
    """Start of the current Malaysia calendar day as an aware UTC instant."""
    now = datetime.now(MYT)
    return datetime(now.year, now.month, now.day, tzinfo=MYT).astimezone(
        timezone.utc
    )


def _login_profiles(
    service: SupabaseAdminService, ids: list[str]
) -> dict[str, dict[str, str]]:
    """Resolve the recorded actor id to a real profile, best effort.

    A sign-in whose account was removed still appears: the email recorded in
    the GoTrue payload is the identity we can honestly show.
    """
    clean = [value for value in dict.fromkeys(ids) if value]
    if not clean:
        return {}
    try:
        result = (
            service.client.table("users")
            .select("user_id,full_name,email,role")
            .in_("user_id", clean)
            .execute()
        )
    except Exception as exc:  # noqa: BLE001 — enrichment must not fail the page
        logger.warning("login profile resolution failed: %s", type(exc).__name__)
        return {}
    profiles: dict[str, dict[str, str]] = {}
    for row in result.data or []:
        user_id = str(row.get("user_id") or "")
        if user_id:
            profiles[user_id] = {
                "name": str(row.get("full_name") or ""),
                "email": str(row.get("email") or ""),
                "role": _prettify_role(str(row.get("role") or "")) or "",
            }
    return profiles


def _login_rows(
    service: SupabaseAdminService,
) -> tuple[list[dict[str, Any]], bool]:
    """All successful sign-ins from the GoTrue admin audit endpoint.

    ``action:login`` narrows the provider scan; the exact action check
    prevents an ILIKE substring from admitting unrelated events.
    """
    rows, truncated = _fetch_auth_rows(service, query=f"action:{LOGIN_ACTION}")
    logins = [
        row
        for row in rows
        if str((row.get("payload") or {}).get("action") or "") == LOGIN_ACTION
    ]
    logins.sort(
        key=lambda row: _parse_ts(row.get("created_at")) or datetime.min.replace(
            tzinfo=timezone.utc
        ),
        reverse=True,
    )
    return logins, truncated


def _login_scope(
    service: SupabaseAdminService, *, search: str, role: str
) -> list[str] | None:
    """Account ids allowed by the search and role filters.

    ``None`` means unrestricted; ``[]`` means genuinely no matching accounts
    and must yield an empty page, never an unfiltered one.
    """
    scoped: list[str] | None = None
    if role not in ("", "all"):
        role_ids = _role_ids_for(service, role)
        if role_ids is not None:
            scoped = role_ids
    if search:
        term = f"*{search}*"
        try:
            result = (
                service.client.table("users")
                .select("user_id")
                .or_(f"full_name.ilike.{term},email.ilike.{term}")
                .limit(_MERGE_WINDOW)
                .execute()
            )
            found = [str(row.get("user_id") or "") for row in result.data or []]
        except Exception as exc:  # noqa: BLE001
            logger.warning("login name search failed: %s", type(exc).__name__)
            found = []
        as_uuid = _maybe_uuid(search)
        if as_uuid:
            found.append(as_uuid)
        found = [value for value in dict.fromkeys(found) if value]
        scoped = found if scoped is None else [i for i in scoped if i in found]
    return scoped


def _login_summary(
    rows: list[dict[str, Any]], truncated: bool
) -> dict[str, Any]:
    """Full-source counts derived from one bounded login scan."""
    today_start = _myt_day_start_utc()
    seven_start = datetime.now(timezone.utc) - timedelta(days=7)
    today_rows: list[dict[str, Any]] = []
    last7 = 0
    for row in rows:
        created = _parse_ts(row.get("created_at"))
        if created is None:
            continue
        if created >= today_start:
            today_rows.append(row)
        if created >= seven_start:
            last7 += 1
    actors = {
        str((row.get("payload") or {}).get("actor_id") or "")
        for row in today_rows
    }
    actors.discard("")
    return {
        "available": True,
        "today": len(today_rows),
        "unique_today": None if truncated else len(actors),
        "last_7_days": last7,
    }


def _login_history_floor(rows: list[dict[str, Any]]) -> str | None:
    """Earliest recorded sign-in — the boundary of available history."""
    dated = [
        (parsed, str(row.get("created_at") or ""))
        for row in rows
        if (parsed := _parse_ts(row.get("created_at"))) is not None
    ]
    return min(dated)[1] if dated else None


def list_login_history(
    service: SupabaseAdminService,
    *,
    page: int = 1,
    page_size: int = 25,
    search: str = "",
    role: str = "all",
    period: str = "all",
) -> dict[str, Any]:
    """Successful sign-ins only, filtered and paginated from GoTrue's audit API.

    ``GET /auth/v1/admin/audit`` is the supported read path for
    ``auth.audit_log_entries`` on hosted Supabase. Nothing is synthesised when
    that source is unavailable, and ``last_login`` is never used as a stand-in
    for historical records. Counts and the history boundary come from the full
    bounded scan, never from the current page.
    """
    available, detail = _auth_source_status(service)
    if not available:
        return {
            "available": False,
            "detail": detail,
            "events": [],
            "total": 0,
            "page": page,
            "page_size": page_size,
            "summary": {
                "available": False,
                "today": None,
                "unique_today": None,
                "last_7_days": None,
            },
            "history_from": None,
            "notes": [detail],
        }

    try:
        login_rows, truncated = _login_rows(service)
    except Exception as exc:  # noqa: BLE001
        raise SupabaseAdminError(f"Login history read failed: {exc}") from exc

    summary = _login_summary(login_rows, truncated)
    history_from = _login_history_floor(login_rows)
    notes: list[str] = [
        "Only successful sign-ins are recorded by Supabase Auth. Failed "
        "attempts and MFA completions are separate events and are not shown."
    ]
    if truncated:
        notes.append(
            "The authentication source scan reached its "
            f"{_AUDIT_SCAN_CAP:,}-row safety cap; older sign-ins and exact "
            "distinct-user counts are not included."
        )

    search = _sanitize_search(search)
    actor_ids = _login_scope(service, search=search, role=role)
    if period == "today":
        date_from = _myt_day_start_utc().isoformat()
    elif period in _PERIOD_DAYS:
        date_from = (
            datetime.now(timezone.utc) - timedelta(days=_PERIOD_DAYS[period])
        ).isoformat()
    else:
        date_from = None
    start = _parse_ts(date_from)

    epoch = datetime.min.replace(tzinfo=timezone.utc)
    matching = [
        row
        for row in login_rows
        if (
            actor_ids is None
            or str((row.get("payload") or {}).get("actor_id") or "") in actor_ids
        )
        and (
            start is None
            or (_parse_ts(row.get("created_at")) or epoch) >= start
        )
    ]
    total = len(matching)
    offset = (page - 1) * page_size
    rows = matching[offset : offset + page_size]
    profiles = _login_profiles(
        service, [str((r.get("payload") or {}).get("actor_id") or "") for r in rows]
    )
    events: list[dict[str, Any]] = []
    for row in rows:
        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        actor_id = str(payload.get("actor_id") or "")
        profile = profiles.get(actor_id, {})
        events.append(
            {
                "id": f"login:{row.get('id') or ''}",
                "user_id": actor_id,
                "name": profile.get("name", ""),
                "email": str(payload.get("actor_username") or profile.get("email") or ""),
                "role": profile.get("role") or None,
                "created_at": str(row.get("created_at") or ""),
                "status": "success",
            }
        )

    return {
        "available": True,
        "detail": detail,
        "events": events,
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": summary,
        "history_from": history_from,
        "notes": notes,
    }
