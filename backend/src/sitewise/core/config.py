from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_BACKEND_ROOT = Path(__file__).resolve().parents[3]

#: Settings that have been removed from this deployment, each mapped to the
#: action an operator must take. ``extra='ignore'`` keeps unrelated process
#: variables from breaking startup, but it would also drop a stale line for one
#: of these silently — exactly the failure the DD-128 class of bugs came from,
#: where pydantic discarded an undeclared value and code raised AttributeError.
#: Presence in .env (or the process environment) is therefore refused at startup
#: with this guidance instead of being ignored.
REMOVED_SETTINGS: dict[str, str] = {
    'PROJECT1_WORKFLOW_ENABLED': (
        'Assessment workflow routes are mounted unconditionally; delete the line.'),
    'M2_UPSTREAM_ENABLED': (
        'QG candidate surfaces are mounted unconditionally; delete the line.'),
    'M2_BCB_PERSISTENCE_ENABLED': (
        'BCB persistence is always operational; delete the line.'),
    'CQ_PUBLICATION_ENABLED': (
        'Publication is gated by the p1_cq_publisher DSN '
        '(CQ_PUBLICATION_DATABASE_URL); delete the line.'),
    'CQ_RUNTIME_ENABLED': (
        'Customer questionnaires are operational without a runtime switch; '
        'fielding authority is release-bound. Delete the line.'),
    'TOKENHARBOR_ENABLED': (
        'The provider is enabled by the presence of TOKENHARBOR_API_KEY; '
        'delete the line.'),
    'PROJECT1_BCB_CONFIRMATION_VALIDITY_DAYS': (
        'BCB confirmation validity is bound to the confirmed revision; '
        'delete the line.'),
    'ROUTING_DATABASE_URL': (
        'Routing persistence resolves to DATABASE_URL and establishes the '
        'restricted sitewise_e2e principal per transaction; delete the line.'),
    'ROUTING_EXPECTED_DATABASE': (
        'The routing target is derived from DATABASE_URL; delete the line.'),
    'ROUTING_EXPECTED_PORT': (
        'The routing target is derived from DATABASE_URL; delete the line.'),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # .env is the single environment file for this deployment. There is no
        # .env.local layer: a second file made "which value is live" ambiguous.
        env_file=_BACKEND_ROOT / ".env",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @model_validator(mode='before')
    @classmethod
    def _refuse_removed_or_unknown_switches(cls, values):
        """Name stale or misspelled switches instead of silently ignoring them.

        The dotenv source hands every key of ``.env`` through here (``extra``
        handling happens later), so removed lines and unknown ``*_ENABLED``
        switches are refused by name. Removed names are additionally refused in
        the process environment itself, because ``os.environ`` exports are not
        part of the values this validator receives.
        """
        import os

        problems: list[str] = []
        for name, guidance in REMOVED_SETTINGS.items():
            if name in os.environ:
                problems.append(f'{name} (environment variable): {guidance}')
        if isinstance(values, dict):
            declared = {name.upper() for name in cls.model_fields}
            for key in values:
                upper = str(key).upper()
                if upper in REMOVED_SETTINGS:
                    problems.append(f'{upper} (configuration source): {REMOVED_SETTINGS[upper]}')
                elif (upper.endswith('_ENABLED') and upper not in declared
                      and not upper.startswith('HTTP_')):
                    problems.append(
                        f'{upper} (configuration source): not a declared switch. '
                        'Declared switches: '
                        + ', '.join(sorted(
                            name for name in declared if name.endswith('_ENABLED'))))
        if problems:
            raise ValueError(
                'Removed or unknown assessment settings are present in the '
                'configuration. Fix them before the application starts:\n  - '
                + '\n  - '.join(problems))
        return values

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
    #: HMAC signing key for server-issued evidence (address-confirmation
    #: tokens). There is no source-committed fallback: when this is empty,
    #: address preview still works but signed confirmation is withheld and
    #: draft validation fails closed. Operators must set a private random value.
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
    # The /m2 assessment, business-declaration, AI-execution-status and
    # QG/candidate research routes are all registered unconditionally. There is
    # no mount switch: an entrepreneur must never see 404 because a flag is
    # absent, and every research surface keeps its own request-time holds
    # (adopted rulesets, consent, single-use authorization, provider
    # credential). The former M2_UPSTREAM_ENABLED switch is refused at startup
    # if a stale line remains; see REMOVED_SETTINGS.
    # Persisted business context is likewise part of the current assessment
    # workflow: Stage 3 reads the current confirmation's context status before
    # proposing objectives, so the store is always operational. It still
    # enforces owner-scoped RLS, the restricted M2 principal and the
    # tenant/concept/GEO/purpose authority adapters; the routes grant no
    # research authority by themselves. The former M2_BCB_PERSISTENCE_ENABLED
    # switch is refused at startup if a stale line remains; see
    # REMOVED_SETTINGS.
    # M2 and BCB share DATABASE_URL. An optional expected name is a guard,
    # never a second target; startup refuses disagreement with the central URL.
    m2_expected_database: str = ''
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
    # Bounded database access for every engine used by an assessment read.
    # CP26: the list endpoint used to wait on an unbounded chain of optional
    # M2/CQ reads. A short, explicit statement budget keeps a slow dependency
    # from holding a request open until the browser gives up. These are read
    # budgets, not API timeouts: the client ceiling is unchanged.
    db_statement_timeout_ms: int = 8000
    db_connect_timeout_seconds: int = 5
    db_pool_timeout_seconds: int = 5
    # There is no respondent-runtime switch. Owner decision 2026-12-10: the
    # former `cq_runtime_enabled` flag is retired, because it made customer
    # participation depend on a deployment toggle rather than on the release's
    # own authority. Whether a respondent may participate is decided by
    # `ProductionCqAuthority` from the release-bound FIELDING event, the
    # campaign's revocation state and the respondent's invitation -- never by a
    # boolean here. A stale `CQ_RUNTIME_ENABLED` line is refused at startup; see
    # REMOVED_SETTINGS.
    # Owner-approved 2026-12-08: the maintained QG/AR path uses the verified
    # adaptive-aware prompt, planner and strict full-pool AR prompt. The switch
    # covers both stages so a deployment cannot run half-adaptive generation.
    # It changes prompt provenance only; it grants no adoption or fielding
    # authority. A genuine dispatch still needs fresh exact-bound consent and a
    # schema that can store the 69-character adaptive prompt version.
    adaptive_qg_enabled: bool = True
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
    # Routing persistence no longer has its own target. It always resolves to
    # DATABASE_URL, the single source of truth, and establishes the restricted
    # ``sitewise_e2e`` principal transaction-locally. The former
    # ROUTING_DATABASE_URL / ROUTING_EXPECTED_DATABASE / ROUTING_EXPECTED_PORT
    # triple only ever repeated the primary target, so it was removed rather than
    # kept as a second place for the same fact to disagree with itself.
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
    cq_synthetic_execution_database_url: SecretStr = SecretStr('')
    # Explicit restricted writer for normal questionnaire sessions; separate
    # from the read-only EE-01 diagnostic connector.
    cq_execution_database_url: SecretStr = SecretStr('')
    # --- CQ publication (DD-096) -------------------------------------------
    # Publication is a distinct operation from respondent runtime, performed by
    # a distinct database principal (`p1_cq_publisher`). Publication never
    # implies fielding authority: publishing writes the instrument, and fielding
    # still needs its own release-bound authorisation event.
    #
    # There is no publication switch. The real gate is the database principal:
    # `cq_publication_database_url` is empty by default, so
    # `get_publication_engine()` refuses until an operator names the publisher
    # DSN -- a deployment that has not installed the principal fails closed
    # with CQ_PUBLICATION_TARGET_UNVERIFIED rather than publishing as some
    # other role. The former CQ_PUBLICATION_ENABLED switch is refused at
    # startup if a stale line remains; see REMOVED_SETTINGS.
    cq_publication_database_url: SecretStr = SecretStr('')
    cq_publication_expected_database: str = ''

    # Separate staging bridge; does not enable the unresolved BDJ/M2 write router.
    project1_cp07_enabled: bool = False
    project1_cp07_uc_database_url: SecretStr = SecretStr("")

    # Candidate AI workflow routers are mounted unconditionally; the
    # configuration gate verifies the consolidated research database identity
    # per request instead of reading a switch. The former
    # PROJECT1_WORKFLOW_ENABLED switch is refused at startup if a stale line
    # remains; see REMOVED_SETTINGS.
    # BDJ *evaluation policy* selector: which mechanism decides the findings.
    # Read through `bdj_policy.active()`, which refuses an unrecognised value
    # rather than coercing it, and which defaults to the historical `RULES_V1`
    # when this is empty.
    #
    # This field has to exist for the selector to be usable at all. It did not,
    # and because the settings model ignores unknown keys, `PROJECT1_BDJ_POLICY`
    # was silently dropped from the environment: `bdj_policy.active()` then fell
    # back to the canonical constant, which its own parser did not accept, so
    # every call raised `BDJ_EVALUATION_POLICY_UNKNOWN` and no BDJ evaluation of
    # any kind could run. Declaring the field is what makes both the default and
    # an explicit operator choice reachable.
    project1_bdj_policy: str = ""
    # A10 adoption records. Two governance acts decide whether any measurement
    # may appear in a report: D-01 (adopt a claim register) and D-02 (set the
    # suppression floor). Each is recorded in a document, and the document's
    # SHA-256 is what makes "the policy in force" a checkable claim rather than
    # a convention. Both are empty by default, which loads as NOT_CONFIGURED
    # and refuses every admission -- the same behaviour the evaluator's own
    # defaults produce, but now distinguishable from a record that exists and
    # failed to load. See `project1.a10_registers`.
    #
    # These are paths, not storage: no table is created and no schema changes.
    # The pin is optional but recommended; when set, a record whose bytes differ
    # is refused rather than used, because a policy that was edited after
    # adoption is not the policy that was adopted.
    project1_a10_claim_register_path: str = ""
    project1_a10_claim_register_sha256: str = ""
    project1_a10_suppression_policy_path: str = ""
    project1_a10_suppression_policy_sha256: str = ""
    # D-03: which report sections the owner has declared reportable. Recorded
    # the same way as D-01/D-02, and for the same reason: without it no section
    # can ever reach REPORTABLE_WITH_VALID_EVIDENCE, so no claim can be
    # admitted even with a perfect claim register and an approved floor. Empty
    # by default, which loads as NOT_CONFIGURED and leaves every section
    # non-reportable -- the documented state before an owner act.
    project1_a10_reportable_sections_path: str = ""
    project1_a10_reportable_sections_sha256: str = ""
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
    #: The model identity question generation dispatches by default.
    #:
    #: Deliberately separate from ``project1.provider.MODEL``: that constant is
    #: sealed into stored EE-01 explanation identities, and changing it would
    #: invalidate every existing explanation record. Question generation records
    #: ``model_requested`` per question, so its default can move without touching
    #: anything already persisted.
    #:
    #: The owner selected the ``:free`` variant on 2026-12-09 so generation can
    #: run without a chargeable balance. It is the same model identity; the
    #: adapter classifies a ``:free`` response as identity-unverified rather than
    #: exact, which is why it must never be treated as a pinned-model match.
    qg_model: str = "deepseek-v4.1-flash:free"
    #: The model the adaptive routing (AR) whole-pool dispatch requests.
    #:
    #: Deliberately separate from ``project1.provider.MODEL``: that constant is
    #: sealed into stored consent, disclosure and request digests, so rewriting
    #: it would make every historical routing authorization unreadable. A
    #: deployment that must run without a chargeable balance changes only this
    #: value; the sealed constant keeps verifying the records that name it.
    #:
    #: The owner selected the ``:free`` variant on 2026-12-09 for the same reason
    #: as ``qg_model``. The adapter classifies a ``:free`` response as
    #: identity-unverified rather than an exact match, so AR results produced
    #: under it must never be reported as a pinned-model match.
    ar_pool_model: str = "deepseek-v4.1-flash:free"
    # There is no separate provider switch: the provider is enabled exactly
    # when the credential above is configured (see tokenharbor_available()).
    # "The key exists but the provider is off" cannot happen, and dispatch
    # paths refuse with PROVIDER_NOT_CONFIGURED while the key is absent. The
    # former TOKENHARBOR_ENABLED switch is refused at startup if a stale line
    # remains; see REMOVED_SETTINGS.
    tokenharbor_structured_mode: str = "json_schema"
    tokenharbor_timeout_seconds: int = 30
    #: Owner-approved per-call budget for Question Generation, in seconds.
    #:
    #: This is deliberately separate from ``tokenharbor_timeout_seconds``. That
    #: one is the deployment-wide default, and the deployment currently sets it
    #: to the 180 s ceiling so a slow explanation or routing-design call is not
    #: cut off. The owner approved 40 s for QG specifically, and routing-design
    #: carries its own authorization-scoped timeout, so folding the two together
    #: meant a QG dispatch silently ran with 4.5x the approved budget. The QG
    #: manifest, its consent block and the adapter all read this value, so the
    #: disclosed budget and the enforced budget are the same number.
    qg_timeout_seconds: int = 40
    #: Provisional Direct-QG evaluation cap only. The code default stays at the
    #: historical 4,000; the isolated test environment opts into 12,000. A
    #: value above MAX_TOKENHARBOR_MAX_TOKENS is refused, never clamped.
    tokenharbor_max_tokens: int = 4000
    ar_max_input_bytes: int = Field(default=4_000_000,ge=1,le=4_000_000)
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

    # --- Optional device-panorama enhancement (default OFF) ----------------
    # When explicitly enabled, an administrator may run a CONSERVATIVE tonal
    # pass (bounded white balance + exposure normalization) over a completed
    # device panorama. It never re-stitches, never touches the canonical
    # panorama.jpg, and writes a separate panorama_enhanced.jpg whose status
    # is recorded in the panorama's coverage_report metadata. Enhancement
    # failure never destroys, blocks or replaces the valid original.
    sitewise_panorama_enhancement_enabled: bool = False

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
        from sqlalchemy.engine import make_url

        target = make_url(self.database_url)
        if self.m2_expected_database and self.m2_expected_database != target.database:
            raise ValueError('M2_EXPECTED_DATABASE must match the centralized DATABASE_URL target')
        self.m2_expected_database = target.database or ''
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


def tokenharbor_available() -> bool:
    """Whether the governed provider is usable in this deployment.

    Provider enablement is derived from the credential alone: a configured
    ``TOKENHARBOR_API_KEY`` enables dispatch, and an unconfigured one holds
    every dispatch path with ``PROVIDER_NOT_CONFIGURED``. There is no separate
    switch, so "the key exists but the provider is off" cannot happen, and
    flipping enablement is a deployment act on the secret, never a request
    parameter.
    """
    return bool(settings.tokenharbor_api_key.get_secret_value().strip())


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


def qg_provider_timeout_seconds() -> int:
    """The effective per-call timeout for Question Generation, in seconds.

    Clamped to the same ceiling every provider call uses, so raising the QG
    budget for an experiment cannot exceed what the deployment permits. Kept
    distinct from :func:`provider_timeout_seconds` so that setting the QG
    baseline to the owner-approved 40 s does not move the routing-design or
    explanation budgets, which are governed separately.
    """
    return max(1, min(settings.qg_timeout_seconds,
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
