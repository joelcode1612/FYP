from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_BACKEND_ROOT / ".env", _BACKEND_ROOT / ".env.local"),
        extra="ignore",
        hide_input_in_errors=True,
    )

    # --- Databases ---------------------------------------------------------
    # Schema creation at startup is an explicit operator decision. With this
    # off, the application never issues CREATE TABLE / CREATE SCHEMA: a missing
    # table fails loudly instead of being silently created in whatever database
    # DATABASE_URL happens to name.
    db_auto_create: bool = False
    # Application database (user profiles, saved properties, preferences).
    # Startup `create_all` runs through this URL, so it is the only database
    # the ORM ever writes to.
    database_url: str
    # Analytics database (DOSM statistics, geospatial features). Read-only by
    # convention; the ORM never runs create_all or migrations against it.
    analytics_database_url: str = ''

    # --- Application -------------------------------------------------------
    log_level: str = "INFO"
    secret_key: str = ""
    cors_origins: str = (
        "http://localhost:8090,http://127.0.0.1:8090,http://localhost:3000,"
        "http://127.0.0.1:3000"
    )

    # Private document storage for property verification evidence. Files live
    # OUTSIDE any web-served directory and are streamed only through the
    # authenticated download endpoint. Empty => `<repo>/backend/var/
    # verification-documents` is used.
    verification_storage_dir: str = ""
    verification_max_upload_mb: int = 10

    # --- 360° capture frame retention (operator-invoked only) ---------------
    # Days a verified frame's local BYTEA copy is kept after its Supabase
    # object was checksum-verified. 0 (default) keeps every local copy —
    # nothing is ever reclaimed automatically. Cleanup runs ONLY when an
    # operator invokes it, and never touches frames whose cloud copy is
    # pending, failed or unverified.
    sitewise_capture_frame_retention_days: int = 0

    # --- M2 upstream research feature --------------------------------------
    # The core /m2 assessment and business-declaration routes are normal
    # application routes and are always registered. This legacy flag now gates
    # only the optional QG/candidate research surfaces, which remain default-off
    # and keep their own authorization checks. It is intentionally not part of
    # the manually maintained environment template.
    m2_upstream_enabled: bool = False
    # Persisted BCB remains default-off pending reviewed migration and real
    # tenant/concept/GEO/purpose authority adapters. No downstream activation.
    m2_bcb_persistence_enabled: bool = False
    # Separate only when needed: never silently move property/auth modules.
    # Blank reuses DATABASE_URL only if it already names the expected target.
    m2_database_url: SecretStr = SecretStr('')
    # The consolidated research tables live in the primary application database.
    # This value is a safety check, not a separate deployment setting: an M2 URL
    # that points anywhere else is refused before a query is issued.
    m2_expected_database: str = 'Final_Location_Analysis'
    # The authorized instrument in the current research database. New M2
    # assessments bind to M2V2; existing links still report the instrument they
    # were created with, so historical M2V1 records remain readable.
    m2_default_instrument_code: str = 'M2V2'
    # Disabled until a reviewed database identity migration is installed.
    # Key is a separately provisioned secret, never the database password.
    m2_protected_identity_enabled: bool = False
    m2_identity_assertion_key: SecretStr = SecretStr('')
    # Connection pooling for the restricted-principal engines (M2 and CQ).
    # `queue` reuses connections; `null` restores the pre-pooling NullPool
    # behaviour and is the single-value rollback. Both engines bind the actor
    # with a transaction-local GUC on every `after_begin`, so the setting is
    # gone before the connection can be reused; `sitewise.db.pooling` states
    # that mechanism once and `tests/d6_pooling/` proves it. The pool is
    # bounded, pre-pinged, recycled below the server idle timeout, and reset on
    # return with a rollback.
    m2_pool_mode: str = 'queue'
    m2_pool_size: int = 5
    m2_pool_max_overflow: int = 5
    m2_pool_recycle_seconds: int = 1800
    # BCB confirmation validity horizon, in days. There is NO default: when
    # this is absent the resolver fails closed with
    # VALIDITY_BASIS_UNAUTHORIZED instead of assuming a 90-day window. Any
    # 90-day value used in tests is a test value, not a product rule.
    project1_bcb_confirmation_validity_days: int | None = None
    # CQ engineering adapter is separate from scientific/fielding authorization.
    cq_runtime_enabled: bool = False
    # No fallback to property/analytics or superuser connections for reporting.
    ee01_database_url: SecretStr = SecretStr('')
    # The database name ``ee01_database_url`` must resolve to, checked against the
    # server's own answer before any read (same discipline as
    # ``m2_expected_database``). Declared here because three call sites
    # (``customer_questionnaire.get_ee01_service``, the report-readback guard and
    # ``synthetic_inspection``) already read it: the env file set it, but the
    # model did not declare it, so pydantic discarded the value and every one of
    # those checks raised AttributeError instead of refusing. DD-128.
    ee01_expected_database: str = ''
    # Candidate-only explanation surface. Default-off; the route stays mounted
    # so the hold is discoverable, but generation returns 503 until an admitted
    # measurement, disclosure adapter and reviewed attempt ledger row exist.
    ee01_explanation_enabled: bool = False
    # The explanation store's own target, checked the same way as
    # ``ee01_expected_database``. These three were read but never declared, so
    # pydantic discarded the env values and ``ee01_explanation.py`` raised
    # AttributeError on every request — the same defect class as DD-128, found
    # when the guarded launcher failed while patching them. Declared here so the
    # launcher can set them and the route can compare against them.
    explanation_store_database_url: SecretStr = SecretStr('')
    explanation_store_expected_database: str = ''
    explanation_store_expected_port: int = 0
    # Separate local operator inspection. Never authorizes participation.
    cq_synthetic_preview_enabled: bool = False
    cq_synthetic_interactive_enabled: bool = False
    # --- CQ publication (DD-096) -------------------------------------------
    # Publication is a distinct operation from respondent runtime, performed by
    # a distinct database principal (`p1_cq_publisher`). It is therefore gated
    # by its own switch and its own DSN: `cq_runtime_enabled` stays false while
    # publication works, and publication never implies fielding authority.
    #
    # Defaults: the switch is ON because the directive is that the Publish
    # Questionnaire button must not be permanently disabled, and because the
    # real gate is the database principal. `cq_publication_database_url` is
    # empty by default, so `get_publication_engine()` refuses until an operator
    # names the publisher DSN -- a deployment that has not installed the
    # principal fails closed with CQ_PUBLICATION_TARGET_UNVERIFIED rather than
    # publishing as some other role.
    cq_publication_enabled: bool = True
    cq_publication_database_url: SecretStr = SecretStr('')
    cq_publication_expected_database: str = ''

    # Separate staging bridge; does not enable the unresolved BDJ/M2 write router.
    project1_cp07_enabled: bool = False
    project1_cp07_uc_database_url: SecretStr = SecretStr("")

    # Candidate AI workflow: explicit migrations and authority reconciliation only.
    project1_workflow_enabled: bool = False
    # BDJ output contract selector. 'findings' is the historical behaviour and
    # stays the default so nothing changes until a gate is explicitly passed.
    # 'shadow' evaluates both without persisting; 'objective' serves the
    # objective-proposal contract. Read through selected_bdj_contract(), which refuses
    # an unknown value instead of falling back.
    project1_bdj_contract: str = "findings"
    # Explicit private-lab opt-in. Neither field changes the default Dss target.
    project1_isolated_database_name: str = ""
    project1_isolated_database_port: int = 0
    project1_synthetic_bdj_trial_enabled: bool = False
    project1_synthetic_bdj_prompt_path: str = ""
    project1_synthetic_bdj_prompt_sha256: str = ""
    project1_rules_version: str = ""
    project1_rules_sha256: str = ""
    project1_rules_adoption_receipt: str = ""
    #: Per-instrument ruleset pins. The legacy trio above remains the M2V1
    #: default, so every historical M2V1 run identity is reproduced exactly.
    #: M2V2 has its own version, hash and receipt, so the two instruments are
    #: adopted independently and neither can silently stand in for the other.
    #: A family whose three values are not all set is simply not adopted, and
    #: its runs are refused rather than borrowing another instrument's ruleset.
    project1_rules_m2v1_version: str = ""
    project1_rules_m2v1_sha256: str = ""
    project1_rules_m2v1_adoption_receipt: str = ""
    project1_rules_m2v2_version: str = ""
    project1_rules_m2v2_sha256: str = ""
    project1_rules_m2v2_adoption_receipt: str = ""

    # The deterministic catalogue (expanded Approach A). Pinned separately from
    # the M2V2 model-facing trio above: a deterministic evaluation is a different
    # mechanism, so adopting it must not silently change which artefact a
    # RULES_V1 run loads, and a stored finding must be attributable to one set of
    # pins or the other. Empty by default -- an unset pin is simply not adopted.
    project1_rules_m2v2_a_version: str = ""
    project1_rules_m2v2_a_sha256: str = ""
    project1_rules_m2v2_a_adoption_receipt: str = ""
    #: Objective-artefact adoption, binding the same way the ruleset does. The
    #: ruleset pin covers the findings rules only; the objective prompt and the
    #: issue-resolution policy decide which objective a LIVE run may propose, so
    #: they are adopted independently. All three values of a pair must be set or
    #: that artefact is unadopted and a LIVE run is refused — a partial set never
    #: borrows the other artefact's receipt. Fingerprints are taken over the
    #: prompt's own declared content and the policy's published surface, so a
    #: comment or a line-ending change cannot read as a content change.
    project1_objective_prompt_version: str = ""
    project1_objective_prompt_sha256: str = ""
    project1_objective_prompt_adoption_receipt: str = ""
    project1_issue_policy_version: str = ""
    project1_issue_policy_sha256: str = ""
    project1_issue_policy_adoption_receipt: str = ""
    #: Operational cost breaker for objective generation passes that win no
    #: approval. This is NOT an owner business rule and NOT part of the
    #: cardinality contract: ``0`` (the default) disables it, and the
    #: entrepreneur may then run as many passes as the approval capacity
    #: requires. An operator may set a positive value to bound provider spend on
    #: a looping client. The counter resets on every approval, and recovery is
    #: either an approval or a deployment-level change to this value -- never an
    #: edit to, or reconfirmation of, the entrepreneur's M2 declaration.
    project1_objective_pass_budget: int = 0
    #: DD-201 construct-level duplicate refusal.
    #:
    #: OFF by default, deliberately. The rule itself is implemented and unit
    #: tested (``objective_duplicates.find_construct``); switching it on changes
    #: which objectives the pipeline will produce, because a restatement of an
    #: approved objective is no longer admitted as a new one. That is a governance
    #: change with a visible consequence -- capacity can legitimately stop below
    #: 3/3 -- so it is an operator decision, not a side effect of a deploy.
    #:
    #: Activation requires the route fixtures to model distinct *gaps* rather than
    #: distinct wording, and an owner decision that three objectives is a ceiling
    #: rather than a target. Both are recorded in
    #: deliverables/pm/BDJ_QG_MANUAL_RETEST_FAILURE_INVESTIGATION.md.
    project1_objective_construct_duplicates_enabled: bool = False
    #: Explicit synthetic instrument scope. Empty disables the mechanism.
    #: Activation additionally requires a disposable, non-5432 database target;
    #: see sitewise.services.instrument_authorization. It never changes a
    #: stored approval_state.
    m2_synthetic_instrument_scope: str = ""
    project1_runtime_database_url: SecretStr = SecretStr("")
    project1_audit_database_url: SecretStr = SecretStr("")
    #: Adoption binding for the *findings* prompt, kept separate from the
    #: objective-prompt pins: adopting an evaluation policy must not adopt an
    #: objective-generation prompt as a side effect, and vice versa.
    project1_findings_prompt_version: str = ""
    project1_findings_prompt_sha256: str = ""
    project1_findings_prompt_adoption_receipt: str = ""
    tokenharbor_api_key: SecretStr = SecretStr("")
    tokenharbor_enabled: bool = False
    tokenharbor_structured_mode: str = "json_schema"
    tokenharbor_timeout_seconds: int = 30
    #: Provisional Direct-QG evaluation cap only. The code default stays at the
    #: historical 4,000; the isolated test environment opts into 12,000. A
    #: value above MAX_TOKENHARBOR_MAX_TOKENS is refused, never clamped.
    tokenharbor_max_tokens: int = 4000
    #: The most one authorised QG attempt may be allowed to cost. Declared here
    #: rather than left implicit in an operator artifact, because a ceiling that
    #: no dispatch path reads is a comment, not a limit.
    tokenharbor_cost_ceiling_usd: float = 0.50
    #: Designated alternative model, used for exactly one bounded attempt when
    #: the primary fails for an eligible, conclusively established reason. It is
    #: a separate model identity, so consent and authorization must name it
    #: before it can carry genuine business information.
    tokenharbor_fallback_model: str = "mimo-v2.6-flash:free"
    #: Deployment-wide default for automatic fallback. A comparative experiment
    #: turns it off for both arms so a prompt comparison is not confounded by a
    #: model change; the route decides, this only states the normal case.
    tokenharbor_fallback_enabled: bool = True
    #: Direct-QG V1: **no alternate model**. Owner decision 2026-11-30.
    #:
    #: A QG authorization binds one model identity and is single-use, so the
    #: fallback was structurally unreachable there: the disclosure refused the
    #: alternate model and the recovery refused a second single-use spend. The
    #: dead path is now switched off explicitly rather than left to be refused,
    #: so the interface cannot imply a rescue that can never happen, and so no
    #: code path can silently widen processing consent to a second model.
    #:
    #: Separate from ``tokenharbor_fallback_enabled`` on purpose: the BDJ
    #: policies keep their fallback exactly as they were. Widening this one is
    #: an owner act that must also widen the disclosure and the consent.
    tokenharbor_qg_fallback_enabled: bool = False
    # Development evaluation only: tolerate the provider reporting the model
    # without its ':free' qualifier, recorded as unverified. Never production.
    tokenharbor_model_identity_exception: bool = False
    # Key custody for the encrypted raw-response store. Filesystem directory,
    # deliberately outside the database and outside the project1_ai schema: a
    # retention deadline cannot be honoured by deleting an append-only row, so
    # expiry destroys the per-record key instead. Empty => <backend>/var/
    # key-custody. Never point this at a web-served or synced folder.
    project1_key_custody_dir: str = ""
    # Append-only JSONL receipt ledger for retention destruction. Empty =>
    # <backend>/var/audit/project1_retention_receipts.jsonl.
    project1_retention_receipt_path: str = ""

    # --- Supabase authentication ------------------------------------------
    # Identity provider. Registration/login happen in the frontend through the
    # Supabase SDK; this backend only VERIFIES the issued access tokens.
    supabase_url: str = ""
    # Publishable (anon) key - public by design, used for /auth/v1/user lookups.
    supabase_publishable_key: str = ""
    # Server-only secret key. NEVER sent to a client, never used to sign JWTs.
    # Optional for this integration (only needed for admin API operations).
    supabase_secret_key: str = ""
    # Same Supabase Storage bucket as the standalone AR capture backend.
    sitewise_public_panorama_bucket: str = "property-panoramas"
    # JWKS endpoint of the asymmetric signing keys (ES256 on current projects).
    supabase_jwks_url: str = ""
    # Accepted `aud` claim values (Supabase issues "authenticated" for users).
    supabase_jwt_audiences: str = "authenticated"
    # Clock-skew allowance for exp/nbf validation, seconds.
    supabase_jwt_leeway: int = 30
    # JWKS cache lifetime, seconds. Rotated keys are picked up either when the
    # cache expires or immediately when an unknown `kid` appears.
    supabase_jwks_cache_seconds: int = 600

    # Public Entrepreneur registration when the project keeps email
    # confirmation ON. True (default) lets the trusted backend create the
    # identity already email-confirmed via the documented GoTrue admin API, so
    # a fresh signup can obtain a GENUINE session from a real password sign-in
    # without an email-verification screen. Set False to leave the project's
    # global confirmation policy entirely in force: the registration endpoint
    # then refuses with 503 and the app reports a configuration dependency
    # instead of fabricating a session. This flag NEVER applies to staff
    # invitations, administrator accounts or OAuth sign-in.
    public_registration_autoconfirm: bool = True

    # --- Staff administration ----------------------------------------------
    # Redirect target Supabase embeds in agent invite / password-setup emails.
    # This URL must ALSO be allow-listed in Supabase Auth -> URL Configuration
    # (Redirect URLs), otherwise GoTrue rejects the flow. Empty falls back to
    # the first CORS origin + /auth/callback.
    supabase_staff_invite_redirect_url: str = ""
    # New Owner invitations use a server-tracked validity window. Keep this at
    # or below the Supabase Auth email-link expiry; the conservative default
    # matches Supabase's usual one-hour email OTP lifetime.
    staff_invitation_expiry_minutes: int = Field(default=60, gt=0)
    # A pending invitation is claimed before its external email call. A stale
    # claim can be recovered after a crashed request without allowing two live
    # administrators to dispatch the same invitation concurrently.
    staff_invitation_claim_seconds: int = Field(default=120, gt=0)
    # Timeout (seconds) for GoTrue admin REST calls not wrapped by supabase-py
    # (MFA factor administration in supabase-py 2.34.0).
    supabase_admin_timeout_seconds: int = 15

    # --- Google Maps Platform (server-side only) ---------------------------
    # Address validation / location verification ONLY. Never used to replace
    # the OSM/Overture analytical dataset, and never exposed to a browser or
    # mobile client: the key stays on this server.
    google_maps_api_key: str = ""
    google_maps_timeout_seconds: int = 12

    # --- WorldPop age-sex tile set (server-local, NOT in the repository) ---
    # Directory holding the 42 GeoTIFFs (20 male + 20 female five-year bands
    # + T_F + T_M, ~1.2 GB) that the ``age_population`` enrichment category
    # reads. Provision with backend/scripts/data/fetch_worldpop_agesex.py,
    # then point SITEWISE_AGE_RASTER_DIR at the directory. Empty (default) =>
    # the category settles as "unavailable: not configured" for every
    # property instead of guessing.
    sitewise_age_raster_dir: str = ""

    # --- Layer-1 PU model variant ------------------------------------------
    # Which PU artifact the personalised recommender's Layer-1 score comes
    # from. "legacy" (default) keeps the stored production
    # research_p_association_score untouched. "experimental47" runs LIVE
    # inference with the supplied experimental 47-feature bagged Histogram
    # Gradient Boosting artifact for research properties whose full
    # 47-feature vector resolves (DB + committed training bridge); everything
    # else reports "47-feature inference unavailable" and is excluded from
    # that experimental ranking. The two score families are NEVER mixed
    # inside one ranking batch, and experimental scores are never written to
    # the legacy score columns. Research/testing only: the experimental
    # artifact is production_ready=false per its model card.
    #
    # "expanded64" (2026-11-15) is the same live-inference policy for the
    # 64-feature expanded Logistic artifact (44 baseline features minus
    # LandScan + 12 WorldPop age + 8 residential). Its 16 new measurements
    # exist only in the committed training data (the analytics DB has no
    # values for them), so only the 1,796 research subjects with a complete
    # expanded bridge record can score; everything else reports the missing
    # fields and is excluded. production_ready=false per its model card.
    #
    # DEFAULT CHANGED to "expanded64" by the 2026-11-15 category-aware
    # integration. The retrained Stage-2 category model is defined over the
    # SAME 54 features (the 64-feature contract minus the ten competitor
    # counts), and the brief forbids mixing the original 47-feature stored
    # scores with the new 64-feature scores in one ranking. Keeping "legacy"
    # as the default would do exactly that. Coverage measured on the live
    # catalogue: 896/955 properties resolve a complete 64-feature vector and
    # 351 pass the unchanged strictly-greater-than-50 gate. "legacy" and
    # "experimental47" remain selectable for comparison and audit.
    # "operational25" is the SEPARATE 25-feature candidate selected explicitly.
    # It is shadow-persisted by default; choosing it activates ONLY the Layer-1
    # score source. Expanded64 artifacts stay on disk for rollback/research.
    sitewise_pu_model_variant: str = "expanded64"

    # --- Expanded64_v2 artifact opt-in (default OFF) -----------------------
    # Empty keeps the validated original sitewise_pu_64_expanded artifact
    # active. The retrained Expanded64_v2 artifact is integrated by the
    # separate ML workstream; this setting only points the EXISTING engine at
    # it once its validated file is present under backend/src/sitewise/ml/.
    # Any other name is rejected at use time, so a typo cannot silently
    # activate an unrelated artifact.
    sitewise_expanded64_v2_model_name: str = ""

    # --- Optional device-panorama enhancement (default OFF) ----------------
    # When explicitly enabled, an administrator may run a CONSERVATIVE tonal
    # pass (bounded white balance + exposure normalization) over a completed
    # device panorama. It never re-stitches, never touches the canonical
    # panorama.jpg, and writes a separate panorama_enhanced.jpg whose status
    # is recorded in the panorama's coverage_report metadata. Enhancement
    # failure never destroys, blocks or replaces the valid original.
    sitewise_panorama_enhancement_enabled: bool = False

    @property
    def pu_model_variant(self) -> str:
        variant = (self.sitewise_pu_model_variant or "legacy").strip().lower()
        if variant not in {"legacy", "experimental47", "expanded64", "operational25"}:
            raise ValueError(
                "SITEWISE_PU_MODEL_VARIANT must be 'legacy', 'experimental47', "
                f"'expanded64' or 'operational25', got {self.sitewise_pu_model_variant!r}"
            )
        return variant

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def staff_invite_redirect(self) -> str:
        if self.supabase_staff_invite_redirect_url:
            return self.supabase_staff_invite_redirect_url
        return self._default_auth_redirect

    @property
    def entrepreneur_invite_redirect(self) -> str:
        """Redirect embedded in a public (entrepreneur) invitation.

        Entrepreneurs are not staff, so they must not be sent to the staff
        password-setup target. Both land on the web app's auth callback, which
        is the endpoint that exchanges the one-time code for a session.
        """
        return self._default_auth_redirect

    @property
    def _default_auth_redirect(self) -> str:
        origin = self.cors_origin_list[0] if self.cors_origin_list else "http://localhost:8090"
        return f"{origin}/auth/callback"

    @property
    def supabase_issuer(self) -> str:
        return f"{self.supabase_url.rstrip('/')}/auth/v1"

    @property
    def jwt_audience_list(self) -> list[str]:
        return [a.strip() for a in self.supabase_jwt_audiences.split(",") if a.strip()]

    @model_validator(mode='after')
    def derive_shared_database_urls(self):
        """Reuse the primary database when no separate analytics target is set.

        The deployed analytics datasets live in the same consolidated database
        as the application tables. Requiring a second copy of the same URL made
        a restored repository fail before any route could start, so the value is
        derived here. Operators may still set a distinct URL when a deployment
        genuinely needs one.
        """
        if not self.analytics_database_url:
            self.analytics_database_url = self.database_url
        return self


settings = Settings()


def local_database_url(database: str):
    """Retarget the configured loopback connection for local maintenance scripts."""
    from sqlalchemy.engine import make_url

    url = make_url(settings.database_url)
    if url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Local maintenance requires a loopback DATABASE_URL")
    return url.set(database=database)


BDJ_CONTRACTS = ("findings", "shadow", "objective")


def selected_bdj_contract() -> str:
    """The BDJ output contract, refused if the configured value is unknown.

    Fail-closed on purpose: a typo must not silently fall back to the historical
    behaviour or, worse, to the new one.
    """
    value = settings.project1_bdj_contract
    if value not in BDJ_CONTRACTS:
        raise ValueError(
            "PROJECT1_BDJ_CONTRACT must be one of %s, got %r" % (BDJ_CONTRACTS, value))
    return value


#: Upper bound on any single provider call, applied where a call is constructed.
#: It exists so that a misconfigured timeout cannot hang a request thread
#: indefinitely, but it must sit above the longest timeout an operator may
#: legitimately need: a real QG call has been observed to take 11.5 s, and a
#: 30 s budget produced a genuine unknown-outcome timeout on 2026-11-23. 180 s
#: leaves room for a slow provider while still bounding the call.
MAX_TOKENHARBOR_TIMEOUT_SECONDS = 180

#: Provisional ceiling for the Direct-QG evaluation cap. 12,000 is an initial
#: test limit adopted after a complete JSON response was observed; it is not a
#: production default and is not an unlimited generation budget. 120,000 is
#: deliberately not accepted in this phase.
MAX_TOKENHARBOR_MAX_TOKENS = 12_000

#: The owner-adopted ceiling for a single N04-C attempt. A configured value above
#: this is refused rather than clamped: silently lowering someone's stated budget
#: would hide that the deployment disagrees with the authorization.
MAX_TOKENHARBOR_COST_CEILING_USD = 0.50


def provider_cost_ceiling_usd() -> float:
    """The effective per-attempt ceiling, or ``None`` when it is not adopted.

    ``None`` is a refusal signal, not a default: a dispatch path that receives it
    must hold rather than assume a number. Nothing here substitutes 0.50 for an
    unset or over-large configuration.
    """
    try:
        ceiling = float(settings.tokenharbor_cost_ceiling_usd)
    except (TypeError, ValueError):
        return None
    if not 0 < ceiling <= MAX_TOKENHARBOR_COST_CEILING_USD:
        return None
    return ceiling


def provider_timeout_seconds() -> int:
    """The effective per-call timeout: configured value, clamped to the ceiling.

    One function, not three literal ``min(..., 60)`` copies, so that raising the
    ceiling is a single reviewable change and the call sites cannot drift.
    """
    return max(1, min(settings.tokenharbor_timeout_seconds,
                      MAX_TOKENHARBOR_TIMEOUT_SECONDS))


def objective_pass_budget() -> int:
    """The effective operational pass budget; ``0`` means no breaker is adopted.

    ``0`` is the only value that disables the breaker, and it is the default
    because no owner instruction adopts a per-confirmation cap on generation
    passes. A negative or non-integer value is a configuration disagreement, not
    a number to clamp: a deployment that states an impossible budget is refused
    rather than quietly given a different one.
    """
    raw = settings.project1_objective_pass_budget
    if isinstance(raw, bool):
        raise ValueError('PROJECT1_OBJECTIVE_PASS_BUDGET must be an integer')
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError('PROJECT1_OBJECTIVE_PASS_BUDGET must be an integer') from None
    if value < 0:
        raise ValueError('PROJECT1_OBJECTIVE_PASS_BUDGET must not be negative')
    return value


def provider_max_tokens() -> int | None:
    """The effective provider output cap, or ``None`` when not adopted.

    The default remains 4,000 so existing deployments are unchanged. The
    isolated Direct-QG environment may opt into 12,000. A larger value is a
    configuration disagreement, not a value to clamp silently: the provider
    refuses the call instead of pretending the deployment adopted a smaller
    budget.
    """
    raw = settings.tokenharbor_max_tokens
    if isinstance(raw, bool):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    if not 1 <= value <= MAX_TOKENHARBOR_MAX_TOKENS:
        return None
    return value
