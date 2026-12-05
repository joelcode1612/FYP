"""Supabase admin adapter (infrastructure).

Trusted, server-only operations against the Supabase project, executed with
the ``SUPABASE_SECRET_KEY`` (service role). This module is the ONLY place the
secret key is used; it never reaches the frontend or any client bundle.

Responsibilities
----------------
* Agent provisioning: ``auth.admin.invite_user_by_email`` creates the auth
  identity AND emails the native Supabase invite (password-setup) link. No
  custom token, no plaintext password, no secret ever stored or emailed.
* Authoritative identity rows: the ``public.users`` profile in the Supabase
  identity database (role / account status), kept in step with the local
  ``sitesense`` mirror through the calling services.
* ``staff_invitations`` + ``role_change_audit`` bookkeeping (PostgREST).
* Agent profiles through the EXISTING Supabase ``public`` tables (``agent``,
  ``company``). The legacy ``public.listing`` and ``public.listing_verification``
  sources are retired guards: assignments live in local
  ``fyp.agent_listing_assignment`` (AgentAssignmentRepository) and agent
  verification findings in local ``fyp.property_listing_verification``
  (ListingVerificationRepository) - no duplicated application tables.
* MFA factor recovery via the documented GoTrue admin REST endpoints. Note:
  supabase-py 2.34.0 does not wrap the admin factor endpoints, so those two
  calls use httpx against the documented API (the same endpoints supabase-js
  wraps as ``auth.admin.mfa.*``). No secret material is logged or stored.

Every method fails closed with :class:`AuthUnavailableError` when the admin
credentials are not configured, and :class:`SupabaseAdminError` carries
PostgREST/GoTrue failures to the presentation layer without leaking keys.
"""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from supabase import Client, create_client

from sitewise.core.config import settings
from sitewise.core.exceptions import (
    AuthUnavailableError,
    ConflictError,
    NotFoundError,
    SiteWiseError,
)


class SupabaseAdminError(SiteWiseError):
    """A Supabase admin (GoTrue/PostgREST) operation failed.

    Maps to 502 at the presentation layer: the caller's request and session
    are fine, but the trusted provider operation did not succeed.
    """

    status_code = 502


_client: Client | None = None


def get_supabase_admin_client() -> Client:
    """Build (once) the service-role Supabase client.

    Raises :class:`AuthUnavailableError` (503) when the project URL or the
    secret key is missing - staff administration is simply unavailable in
    that configuration, rather than half-working.
    """
    global _client
    if _client is None:
        if not settings.supabase_url or not settings.supabase_secret_key:
            raise AuthUnavailableError(
                "Staff administration is unavailable: the Supabase project URL "
                "or secret key is not configured on the server."
            )
        _client = create_client(settings.supabase_url, settings.supabase_secret_key)
    return _client


def reset_admin_client() -> None:
    """Drop the cached client (used by tests)."""
    global _client
    _client = None


def _normalize_auth_user(raw: Any) -> dict[str, Any]:
    """Flatten a GoTrue user payload to a dict with a validated UUID ``id``.

    supabase-py returns a ``User`` model (directly from
    ``invite_user_by_email``, or nested under ``user`` depending on the SDK
    version), while the documented admin REST endpoint returns a JSON object.
    The staff API must never index a missing ``id`` off a shape it did not
    expect, so every shape is flattened and validated here; a malformed
    payload fails closed with :class:`SupabaseAdminError` (502) instead of a
    KeyError deep in the router.
    """
    if raw is None:
        raise SupabaseAdminError("Supabase Auth returned no user payload.")
    if hasattr(raw, "model_dump") and callable(raw.model_dump):
        raw = raw.model_dump()
    if isinstance(raw, dict) and isinstance(raw.get("user"), dict):
        raw = raw["user"]
    if not isinstance(raw, dict):
        raise SupabaseAdminError(
            "Supabase Auth returned an unreadable user payload."
        )
    user_id = raw.get("id")
    try:
        uuid.UUID(str(user_id))
    except (TypeError, ValueError) as exc:
        raise SupabaseAdminError(
            "Supabase Auth returned a user payload without a valid identity id."
        ) from exc
    return {**raw, "id": str(user_id)}


def get_admin_service() -> SupabaseAdminService:
    """Seam for building the admin service.

    Routers depend on this factory (not on the class directly) so tests can
    substitute a fake service without any network access, while production
    always gets the real service-role adapter.
    """
    return SupabaseAdminService()


class SupabaseAdminService:
    """High-level trusted operations used by the staff API."""

    def __init__(self, client: Client | None = None):
        self.client = client or get_supabase_admin_client()

    # ------------------------------------------------------------------
    # Auth (GoTrue) administration
    # ------------------------------------------------------------------

    def find_auth_user_by_email(self, email: str) -> dict[str, Any] | None:
        """Return the auth user payload for ``email`` (paginated lookup)."""
        page = 1
        per_page = 200
        while True:
            users = self.client.auth.admin.list_users(page=page, per_page=per_page)
            for user in users or []:
                if (getattr(user, "email", None) or "").lower() == email.lower():
                    to_dict = getattr(user, "model_dump", None)
                    return to_dict() if callable(to_dict) else user
            if not users or len(users) < per_page:
                return None
            page += 1

    def invite_staff_user(
        self,
        *,
        email: str,
        full_name: str,
        phone_number: str | None = None,
    ) -> dict[str, Any]:
        """Create an invited identity and email Supabase's native invite link.

        The invite email is Supabase's own password-setup flow: the invited
        Owner or Agent opens the link, lands on the authorized redirect URL
        with a valid one-time code, and sets a password. No custom token is
        generated and no password is ever created or viewed by an administrator.
        """
        options = {
            "data": {
                "full_name": full_name,
                **({"phone_number": phone_number} if phone_number else {}),
            },
            "redirect_to": settings.staff_invite_redirect,
        }
        try:
            invited = self.client.auth.admin.invite_user_by_email(email, options=options)
        except Exception as exc:
            message = str(exc)
            if "422" in message or "already" in message.lower():
                raise ConflictError(
                    "This email is already registered in Supabase Auth. Sign in "
                    "instead or ask an administrator to reconcile the account."
                ) from exc
            raise SupabaseAdminError("Supabase invite failed.") from exc
        return _normalize_auth_user(invited)

    def resend_signup_confirmation(self, *, email: str) -> None:
        """Re-send Supabase's confirmation email for an unconfirmed identity.

        Used only for a still-pending invited Owner whose original invite was
        revoked or expired. Supabase sends the email and owns the one-time link;
        no action link or token is returned to the application or administrator.
        """
        try:
            self.client.auth.resend(
                {
                    "type": "signup",
                    "email": email,
                    "options": {"email_redirect_to": settings.staff_invite_redirect},
                }
            )
        except Exception as exc:
            raise SupabaseAdminError("Supabase confirmation email resend failed.") from exc

    def create_confirmed_entrepreneur(
        self,
        *,
        email: str,
        password: str,
        full_name: str | None = None,
        account_purpose: str | None = None,
    ) -> dict[str, Any]:
        """Provision a public (Entrepreneur) identity that is email-confirmed.

        The live project has ``mailer_autoconfirm = false`` globally, so the
        ordinary ``/auth/v1/signup`` call returns NO session until the emailed
        link is opened. Disabling confirmation project-wide would also change
        the staff invitation and OAuth flows, so this uses Supabase's documented
        admin ``POST /auth/v1/admin/users`` with ``email_confirm: true`` for
        this ONE self-service registration instead. Global confirmation stays
        ON for every other account path (agent invites, admin, OAuth).

        This does NOT create a session and does NOT mark an existing unverified
        user as confirmed: it only CREATES a new identity. The client obtains
        its session afterwards through a real ``signInWithPassword`` password
        check, and FastAPI provisions the local profile from the verified
        bearer token on ``GET /auth/me``. A duplicate email is refused by
        GoTrue (422) and mapped to [ConflictError] - never an overwrite.

        ``user_metadata`` carries display/onboarding preference ONLY. No role,
        account status, assurance level or permission is accepted here.
        """
        metadata: dict[str, Any] = {}
        if full_name:
            metadata["full_name"] = full_name
        if account_purpose:
            metadata["account_purpose"] = account_purpose
        payload: dict[str, Any] = {
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": metadata,
        }
        return _normalize_auth_user(
            self._gotrue_admin_json(
                "POST",
                "admin/users",
                json_body=payload,
                conflict_status=422,
            )
        )

    def get_auth_user(self, auth_user_id: str) -> dict[str, Any] | None:
        """Fetch one Supabase Auth user via the documented admin REST endpoint.

        Returns ``None`` when the identity does not exist. The payload is
        normalized, so ``email_confirmed_at`` / ``confirmed_at`` - the
        authoritative evidence that an invited user actually accepted the
        invitation - is readable without knowing the SDK response shape.
        """
        data = self._gotrue_admin_json(
            "GET", f"admin/users/{auth_user_id}", not_found_ok=True
        )
        return _normalize_auth_user(data) if data else None

    def admin_list_factors(self, auth_user_id: str) -> list[dict[str, Any]]:
        """Retrieve MFA factors for a Supabase Auth user."""

        data = self._gotrue_admin_json(
            "GET",
            f"admin/users/{auth_user_id}/factors"
        )

        if isinstance(data, list):
            factors = data

        elif isinstance(data, dict):
            factors = data.get("factors", [])

        else:
            raise ValueError(
                f"Unexpected MFA response type: {type(data).__name__}"
            )

        if not isinstance(factors, list):
            raise ValueError("MFA factors must be a list")

        if not all(isinstance(factor, dict) for factor in factors):
            raise ValueError("MFA factors contain an invalid record")

        return factors

    def admin_delete_factor(self, auth_user_id: str, factor_id: str) -> None:
        """Delete an MFA factor (administrator-supervised recovery).

        This is Supabase's documented supported method for lost-device
        recovery: the administrator deletes the factor, the user re-enrolls
        on next sign-in. No factor secret or recovery code is ever exposed.
        """
        self._gotrue_admin_json("DELETE", f"admin/users/{auth_user_id}/factors/{factor_id}")

    def delete_auth_user(self, auth_user_id: str) -> None:
        """Delete the Supabase Auth user — the authoritative identity.

        ``public.users`` and every local mirror are downstream of this record:
        deleting a mirror row while the identity survived let "deleted" users
        silently re-provision on their next authenticated request. Deletion is
        idempotent upstream (a missing identity is already gone) and every
        failure raises :class:`SupabaseAdminError` so the caller can refuse to
        destroy the local record while the authoritative one lives on.
        """
        self._gotrue_admin_json(
            "DELETE", f"admin/users/{auth_user_id}", not_found_ok=True
        )

    def _gotrue_admin_json(
        self,
        method: str,
        path: str,
        *,
        not_found_ok: bool = False,
        json_body: dict[str, Any] | None = None,
        conflict_status: int | None = None,
    ) -> dict[str, Any]:
        url = f"{settings.supabase_url.rstrip('/')}/auth/v1/{path}"
        headers = {
            "apikey": settings.supabase_secret_key,
            "Authorization": f"Bearer {settings.supabase_secret_key}",
        }
        request_kwargs: dict[str, Any] = {
            "headers": headers,
            "timeout": settings.supabase_admin_timeout_seconds,
        }
        if json_body is not None:
            request_kwargs["json"] = json_body
        try:
            response = httpx.request(method, url, **request_kwargs)
        except httpx.HTTPError as exc:
            raise AuthUnavailableError(
                "The authentication service is temporarily unavailable."
            ) from exc
        if response.status_code >= 400:
            if not_found_ok and response.status_code == 404:
                return {}
            if conflict_status and response.status_code == conflict_status:
                raise ConflictError(
                    "An account with this email already exists. Sign in instead."
                )
            # Never echo the provider's response body: it can contain project
            # configuration detail. The status code is enough for the log.
            raise SupabaseAdminError(
                f"GoTrue admin call failed ({response.status_code})."
            )
        return response.json() if response.content else {}

    def admin_audit_log(
        self,
        *,
        query: str | None = None,
        page: int = 1,
        per_page: int = 200,
    ) -> tuple[list[dict[str, Any]], int]:
        """Read ``auth.audit_log_entries`` through GoTrue's admin API.

        Hosted Supabase PostgREST does not expose the ``auth`` schema, so a
        service-role ``client.schema('auth').table('audit_log_entries')``
        query cannot work. GoTrue's documented admin endpoint is the supported
        read path with the service key and needs no project schema change.

        Returns ``(rows, X-Total-Count)``. Only coarse ``query`` scopes
        (``author:``, ``action:``, ``type:``) are supported by GoTrue, so exact
        filters are applied by the caller. No payload or key is logged.
        """
        url = f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/audit"
        params: dict[str, Any] = {"page": page, "per_page": per_page}
        if query:
            params["query"] = query
        headers = {
            "apikey": settings.supabase_secret_key,
            "Authorization": f"Bearer {settings.supabase_secret_key}",
        }
        try:
            response = httpx.get(
                url,
                params=params,
                headers=headers,
                timeout=settings.supabase_admin_timeout_seconds,
            )
        except httpx.HTTPError as exc:
            raise AuthUnavailableError(
                "The authentication service is temporarily unavailable."
            ) from exc
        if response.status_code >= 400:
            raise SupabaseAdminError(
                f"GoTrue admin audit call failed ({response.status_code})."
            )
        rows = response.json() if response.content else []
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise SupabaseAdminError("GoTrue admin audit returned an unreadable payload.")
        raw_total = response.headers.get("X-Total-Count", str(len(rows)))
        try:
            total = int(raw_total)
        except (TypeError, ValueError):
            total = len(rows)
        return rows, total

    # ------------------------------------------------------------------
    # Authoritative identity rows (public.users in the Supabase DB)
    # ------------------------------------------------------------------

    def upsert_identity_profile(
        self,
        *,
        user_id: uuid.UUID | str,
        email: str,
        full_name: str | None = None,
        phone_number: str | None = None,
        role: str,
        account_status: str,
    ) -> dict[str, Any]:
        """Create-or-update the authoritative ``public.users`` row.

        Public registration must never be able to pick the role, so this is
        only callable from trusted backend code with the service key.
        """
        payload: dict[str, Any] = {
            "user_id": str(user_id),
            "email": email,
            "role": role,
            "account_status": account_status,
        }
        if full_name is not None:
            payload["full_name"] = full_name
        if phone_number is not None:
            payload["phone_number"] = phone_number
        try:
            result = (
                self.client.table("users")
                .upsert(payload, on_conflict="user_id")
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Identity profile write failed: {exc}") from exc
        return (result.data or [{}])[0]

    def get_identity_profile(self, user_id: uuid.UUID | str) -> dict[str, Any] | None:
        """Read the authoritative Supabase ``public.users`` identity row.

        Role, account status and email in this row are provisioning facts owned
        by Supabase. Request-time local mirrors must be reconciled FROM this
        row, never from client-writable JWT metadata or repository defaults.
        Returns ``None`` when the authoritative identity row is absent so the
        caller can fail closed instead of minting a default-privilege profile.
        """
        try:
            result = (
                self.client.table("users")
                .select(
                    "user_id,email,full_name,phone_number,role,account_status,email_verified"
                )
                .eq("user_id", str(user_id))
                .limit(1)
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Identity profile read failed: {exc}") from exc
        rows = list(result.data or [])
        return rows[0] if rows else None

    def reconcile_invited_owner_profile(
        self,
        *,
        user_id: uuid.UUID | str,
        email: str,
        full_name: str | None,
        phone_number: str | None,
    ) -> dict[str, Any]:
        """Provision a pending Owner without overwriting concurrent activation.

        Supabase may create a provisional Entrepreneur/pending row through its
        new-user trigger. Only that row or an already-pending Owner may become
        the invited Owner; an active, suspended or established account is never
        demoted by an administrator retry.
        """
        payload: dict[str, Any] = {
            "user_id": str(user_id),
            "email": email,
            "role": "owner",
            "account_status": "pending",
        }
        if full_name is not None:
            payload["full_name"] = full_name
        if phone_number is not None:
            payload["phone_number"] = phone_number
        current = self.get_identity_profile(user_id)
        try:
            if current is None:
                result = self.client.table("users").insert(payload).execute()
            else:
                if (
                    str(current.get("user_id")) != str(user_id)
                    or str(current.get("email") or "").strip().lower() != email
                    or (current.get("role"), current.get("account_status"))
                    not in {
                        ("entrepreneur", "pending"),
                        ("owner", "pending"),
                    }
                ):
                    raise ConflictError(
                        "The Owner account changed during invitation reconciliation."
                    )
                result = (
                    self.client.table("users")
                    .update(payload)
                    .eq("user_id", str(user_id))
                    .eq("email", str(current["email"]))
                    .eq("role", str(current["role"]))
                    .eq("account_status", str(current["account_status"]))
                    .select("*")
                    .execute()
                )
                if not result.data:
                    raise ConflictError(
                        "The Owner account changed during invitation reconciliation."
                    )
        except ConflictError:
            raise
        except Exception as exc:
            raise SupabaseAdminError("Owner identity reconciliation failed.") from exc
        return (result.data or [{}])[0]

    def update_identity_profile(
        self, user_id: uuid.UUID | str, data: dict[str, Any]
    ) -> None:
        """Partial update of the authoritative identity row (role/status)."""
        try:
            (
                self.client.table("users")
                .update(data)
                .eq("user_id", str(user_id))
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Identity profile update failed: {exc}") from exc

    def update_identity_profile_if(
        self,
        user_id: uuid.UUID | str,
        data: dict[str, Any],
        *,
        expected_status: str,
        expected_role: str,
    ) -> dict[str, Any] | None:
        """Compare-and-set an authoritative profile transition."""
        try:
            result = (
                self.client.table("users")
                .update(data)
                .eq("user_id", str(user_id))
                .eq("account_status", expected_status)
                .eq("role", expected_role)
                .select("*")
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError("Identity profile transition failed.") from exc
        rows = list(result.data or [])
        return rows[0] if rows else None

    # ------------------------------------------------------------------
    # Staff invitations
    # ------------------------------------------------------------------

    def insert_invitation(
        self,
        *,
        invited_user_id: uuid.UUID | str | None,
        invited_email: str,
        invited_by_user_id: uuid.UUID | str,
        status: str = "sent",
        expires_at: str | None = None,
        invited_role: str = "agent",
    ) -> dict[str, Any]:
        if invited_role not in {"agent", "owner"}:
            raise ValueError("Invalid invitation role")
        payload: dict[str, Any] = {
            "invited_email": invited_email,
            "invited_by_user_id": str(invited_by_user_id),
            "invitation_status": status,
            "invited_role": invited_role,
        }
        if invited_user_id is not None:
            payload["invited_user_id"] = str(invited_user_id)
        if expires_at:
            payload["expires_at"] = expires_at
        try:
            result = self.client.table("staff_invitations").insert(payload).execute()
        except Exception as exc:
            message = str(exc)
            if "23505" in message or "duplicate key" in message.lower():
                raise ConflictError(
                    "An open invitation already exists for this email. Revoke it "
                    "before issuing another invitation."
                ) from exc
            raise SupabaseAdminError(f"Invitation write failed: {exc}") from exc
        return (result.data or [{}])[0]

    def update_invitation(
        self,
        invitation_id: str,
        data: dict[str, Any],
        *,
        expected_statuses: tuple[str, ...] | None = None,
        expected_fields: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Update one invitation with compare-and-set preconditions.

        ``expected_fields`` binds a transition to the exact provisioning claim
        that won the race, so a late provider response cannot overwrite a newer
        administrator's replacement invitation.
        """
        try:
            query = (
                self.client.table("staff_invitations")
                .update(data)
                .eq("invitation_id", invitation_id)
                .select("*")
            )
            if expected_statuses:
                query = query.in_("invitation_status", list(expected_statuses))
            for key, value in (expected_fields or {}).items():
                query = query.eq(key, value)
            result = query.execute()
        except Exception as exc:
            raise SupabaseAdminError(f"Invitation update failed: {exc}") from exc
        rows = list(result.data or [])
        return rows[0] if rows else None

    def list_invitations(self, email: str | None = None) -> list[dict[str, Any]]:
        query = self.client.table("staff_invitations").select("*")
        if email:
            query = query.eq("invited_email", email)
        result = query.order("created_at", desc=True).limit(200).execute()
        return list(result.data or [])

    def get_invitation(self, invitation_id: str) -> dict[str, Any] | None:
        """Read one invitation row before a state-changing admin action."""
        try:
            result = (
                self.client.table("staff_invitations")
                .select("*")
                .eq("invitation_id", str(invitation_id))
                .limit(1)
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Invitation lookup failed: {exc}") from exc
        return (result.data or [None])[0]

    # ------------------------------------------------------------------
    # Role-change audit
    # ------------------------------------------------------------------

    @staticmethod
    def _audit_payload(
        *,
        affected_user_id: uuid.UUID | str | None,
        affected_email: str | None,
        performed_by_user_id: uuid.UUID | str,
        performed_by_email: str | None,
        action: str,
        previous_role: str | None = None,
        new_role: str | None = None,
        previous_status: str | None = None,
        new_status: str | None = None,
        details: dict[str, Any] | None = None,
        entity_type: str = "user",
    ) -> dict[str, Any]:
        """Build the insert payload for the LIVE ``role_change_audit`` schema.

        The live table's columns are ``user_id_affected``,
        ``affected_email_snapshot``, ``changed_by_user_id``, ``entity_type``,
        ``entity_id`` (uuid), ``action``, ``action_status``, ``old_role``,
        ``new_role``, ``old_account_status``, ``new_account_status`` and a
        NON-NULL ``details`` jsonb. There is no ``performed_by_email`` /
        ``affected_email`` / ``previous_status`` column — the operator's email
        is preserved inside the ``details`` jsonb instead of being dropped.
        Writing the historical field names fails with PostgREST PGRST204,
        which is exactly how every staff mutation used to break.
        """
        payload: dict[str, Any] = {
            "entity_type": entity_type,
            "action": action,
            "action_status": "success",
            # Non-nullable jsonb: always present, never NULL.
            "details": {
                **(details or {}),
                "performed_by_email": performed_by_email,
            },
        }
        if affected_user_id is not None:
            payload["user_id_affected"] = str(affected_user_id)
            # entity_id is uuid-typed, so it can only carry a user identity —
            # a company registration keeps its id inside `details`.
            payload["entity_id"] = str(affected_user_id)
        if affected_email:
            payload["affected_email_snapshot"] = affected_email
        if performed_by_user_id is not None:
            payload["changed_by_user_id"] = str(performed_by_user_id)
        if previous_role is not None:
            payload["old_role"] = previous_role
        if new_role is not None:
            payload["new_role"] = new_role
        if previous_status is not None:
            payload["old_account_status"] = previous_status
        if new_status is not None:
            payload["new_account_status"] = new_status
        return payload

    def insert_role_audit(
        self,
        *,
        affected_user_id: uuid.UUID | str | None,
        affected_email: str | None,
        performed_by_user_id: uuid.UUID | str,
        performed_by_email: str | None,
        action: str,
        previous_role: str | None = None,
        new_role: str | None = None,
        previous_status: str | None = None,
        new_status: str | None = None,
        details: dict[str, Any] | None = None,
        entity_type: str = "user",
    ) -> dict[str, Any]:
        payload = self._audit_payload(
            affected_user_id=affected_user_id,
            affected_email=affected_email,
            performed_by_user_id=performed_by_user_id,
            performed_by_email=performed_by_email,
            action=action,
            previous_role=previous_role,
            new_role=new_role,
            previous_status=previous_status,
            new_status=new_status,
            details=details,
            entity_type=entity_type,
        )
        try:
            result = self.client.table("role_change_audit").insert(payload).execute()
        except Exception as exc:
            raise SupabaseAdminError(f"Audit write failed: {exc}") from exc
        return (result.data or [{}])[0]

    def list_role_audit(self, affected_user_id: uuid.UUID | str | None = None) -> list[dict[str, Any]]:
        query = self.client.table("role_change_audit").select("*")
        if affected_user_id is not None:
            # Live column: user_id_affected (NOT affected_user_id — filtering
            # by the historical name fails with PGRST204).
            query = query.eq("user_id_affected", str(affected_user_id))
        result = query.order("changed_at", desc=True).limit(200).execute()
        return [self._audit_wire(row) for row in (result.data or [])]

    @staticmethod
    def _audit_wire(row: dict[str, Any]) -> dict[str, Any]:
        """Normalize one live ``role_change_audit`` row to the API contract
        the staff router (and the Jaspr activity page) reads — the inverse of
        :meth:`_audit_payload`."""
        details = row.get("details") if isinstance(row.get("details"), dict) else {}
        return {
            "action": row.get("action") or "",
            "affected_user_id": row.get("user_id_affected") or "",
            "affected_email": row.get("affected_email_snapshot") or "",
            "performed_by_user_id": row.get("changed_by_user_id") or "",
            "performed_by_email": details.get("performed_by_email") or "",
            "created_at": row.get("changed_at") or "",
            "previous_role": row.get("old_role"),
            "new_role": row.get("new_role"),
            "previous_status": row.get("old_account_status"),
            "new_status": row.get("new_account_status"),
            "details": details or None,
            "entity_type": row.get("entity_type") or "",
            "entity_id": row.get("entity_id") or "",
            "action_status": row.get("action_status") or "",
        }

    # ------------------------------------------------------------------
    # Agent profiles + listing assignment + verification (existing tables)
    # ------------------------------------------------------------------

    def list_companies(self) -> list[dict[str, Any]]:
        """Return the existing ``public.company`` rows.

        Only the two columns the rest of this codebase already relies on
        (``company_id`` / ``company_name`` from :meth:`resolve_company`) are
        projected into the API. ``select("*")`` is used on the wire so the
        query stays valid if the live table carries additional columns; no
        column is invented here.
        """
        try:
            result = (
                self.client.table("company")
                .select("*")
                .order("company_name")
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Company directory query failed: {exc}") from exc
        companies: list[dict[str, Any]] = []
        for row in result.data or []:
            raw_id = row.get("company_id")
            if raw_id is None:
                continue
            companies.append(
                {
                    "company_id": int(raw_id),
                    "company_name": str(row.get("company_name") or "").strip(),
                }
            )
        return companies

    def get_company(self, company_id: int) -> dict[str, Any] | None:
        """Look up one ``public.company`` row by its primary key."""
        try:
            result = (
                self.client.table("company")
                .select("*")
                .eq("company_id", int(company_id))
                .limit(1)
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Company lookup failed: {exc}") from exc
        for row in result.data or []:
            return {
                "company_id": int(row["company_id"]),
                "company_name": str(row.get("company_name") or "").strip(),
            }
        return None

    def create_company(self, company_name: str) -> dict[str, Any]:
        """Register a company in the existing ``public.company`` table.

        Exact-name duplicates are refused rather than silently creating two
        near-identical rows: the caller can then pick the existing
        ``company_id`` from the directory. No new columns or tables.
        """
        name = company_name.strip()
        if not name:
            raise SupabaseAdminError("A company name is required.")
        try:
            found = (
                self.client.table("company")
                .select("company_id,company_name")
                .eq("company_name", name)
                .limit(1)
                .execute()
            )
            if found.data:
                raise ConflictError(
                    "A company with this name already exists. Select it from "
                    "the existing company directory instead."
                )
            created = (
                self.client.table("company")
                .insert({"company_name": name})
                .execute()
            )
        except ConflictError:
            raise
        except Exception as exc:
            raise SupabaseAdminError(f"Company registration failed: {exc}") from exc
        for row in created.data or []:
            return {
                "company_id": int(row["company_id"]),
                "company_name": str(row.get("company_name") or name).strip(),
            }
        raise SupabaseAdminError("Company registration returned no row.")

    def resolve_company(self, company_name: str | None) -> int | None:
        """Return the ``company`` id for a name, creating the row if new."""
        if not company_name:
            return None
        try:
            found = (
                self.client.table("company")
                .select("company_id")
                .eq("company_name", company_name)
                .limit(1)
                .execute()
            )
            if found.data:
                return int(found.data[0]["company_id"])
            created = (
                self.client.table("company")
                .insert({"company_name": company_name})
                .execute()
            )
            if created.data:
                return int(created.data[0]["company_id"])
        except Exception as exc:
            raise SupabaseAdminError(f"Company lookup failed: {exc}") from exc
        return None

    def create_agent_profile(
        self,
        *,
        user_id: uuid.UUID | str,
        agent_name: str,
        company_id: int | None = None,
    ) -> dict[str, Any]:
        """Create the ``public.agent`` profile linked to the auth identity.

        The existing ``agent`` table (``agent_id`` int64, ``agent_name``,
        ``company_id``) gains the additive ``user_id`` column via the identity
        migration; existing rows and columns are untouched.
        """
        payload: dict[str, Any] = {"agent_name": agent_name, "user_id": str(user_id)}
        if company_id is not None:
            payload["company_id"] = company_id
        try:
            result = self.client.table("agent").insert(payload).execute()
        except Exception as exc:
            raise SupabaseAdminError(f"Agent profile write failed: {exc}") from exc
        return (result.data or [{}])[0]

    def get_agent_profile_by_id(self, agent_id: int) -> dict[str, Any] | None:
        """Read an assigned agent's display name by its real agent_id."""
        try:
            result = (
                self.client.table("agent")
                .select("agent_id,agent_name,user_id")
                .eq("agent_id", int(agent_id))
                .limit(1)
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError("Agent profile lookup failed.") from exc
        return (result.data or [None])[0]

    def get_agent_profile(self, user_id: uuid.UUID | str) -> dict[str, Any] | None:
        try:
            result = (
                self.client.table("agent")
                .select("*")
                .eq("user_id", str(user_id))
                .limit(1)
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Agent profile lookup failed: {exc}") from exc
        return (result.data or [None])[0]

    def list_agent_profiles(self) -> list[dict[str, Any]]:
        try:
            result = (
                self.client.table("agent")
                .select("*")
                .not_.is_("user_id", "null")
                .order("agent_id")
                .execute()
            )
        except Exception as exc:
            raise SupabaseAdminError(f"Agent profile list failed: {exc}") from exc
        return list(result.data or [])

    def list_assigned_listings(self, agent_id: int) -> list[dict[str, Any]]:
        """Retired legacy Supabase ``public.listing`` reader.

        Operational assignments live in local ``fyp.agent_listing_assignment``
        and are served by ``AgentAssignmentRepository``. This method remains as
        an explicit guard so a restored backup cannot silently revive a second
        operational property source.
        """
        raise NotImplementedError(
            "Legacy Supabase public.listing assignment source is retired; "
            "use AgentAssignmentRepository and fyp.rental_properties."
        )

    def get_listing(self, listing_id: int) -> dict[str, Any] | None:
        """Retired legacy Supabase ``public.listing`` reader. See above."""
        raise NotImplementedError(
            "Legacy Supabase public.listing lookup is retired; use "
            "fyp.rental_properties through FypPropertyRepository."
        )

    def assign_listing(self, listing_id: int, agent_id: int) -> dict[str, Any]:
        """Retired legacy Supabase ``public.listing`` writer. See above."""
        raise NotImplementedError(
            "Legacy Supabase public.listing assignment writes are retired; "
            "use AgentAssignmentRepository with an administrator-controlled "
            "assignment workflow."
        )

    def insert_listing_verification(
        self,
        *,
        listing_id: int,
        verified_by_user_id: uuid.UUID | str,
        property_authenticity_status: str,
        commercial_classification_status: str,
        verification_reason: str,
        evidence_url: str | None = None,
    ) -> dict[str, Any]:
        """Retired legacy Supabase ``public.listing_verification`` writer.

        The table was never provisioned in the live project (absent from the
        REST inventory before and after schema migration 03), so every call
        failed at runtime. Agent verification findings persist to the
        canonical local ``fyp.property_listing_verification`` through
        ``ListingVerificationRepository``.
        """
        raise NotImplementedError(
            "Legacy Supabase public.listing_verification is retired; record "
            "agent findings with ListingVerificationRepository on "
            "fyp.property_listing_verification."
        )

    def list_listing_verifications(self, listing_id: int) -> list[dict[str, Any]]:
        """Retired legacy Supabase ``public.listing_verification`` reader.

        See :meth:`insert_listing_verification`; reads are served by
        ``ListingVerificationRepository``.
        """
        raise NotImplementedError(
            "Legacy Supabase public.listing_verification is retired; read "
            "agent findings with ListingVerificationRepository."
        )
