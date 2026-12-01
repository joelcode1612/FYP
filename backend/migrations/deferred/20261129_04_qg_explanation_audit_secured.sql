-- QG explanation audit — SECURED, SINGLE-TRANSACTION candidate.
--
-- Status: **REVIEW CANDIDATE. NOT AUTHORISED. NOT APPLIED.**
--
-- Why this file exists
-- -------------------
-- `20261129_04_qg_explanation_audit.sql` creates both audit tables with **no
-- row-level security**. Its correction lives in
-- `20261129_04_qg_explanation_audit_rls_patch.sql`, a separate artifact that
-- must be applied afterwards. Applying them in sequence leaves the governed
-- database, for however short a window, holding two audit tables that any role
-- with SELECT can read across owners.
--
-- This file is the two bodies concatenated inside one transaction, so the only
-- observable state is "absent" or "secured". There is no intermediate.
--
-- What it is NOT
-- --------------
--   * It does not modify, replace or supersede either source artifact. Both stay
--     byte-identical, and the deferred original keeps its recorded status.
--   * It does not authorise anything. Creating these tables is a schema change
--     that needs the Owner's approval; this artifact is what such an approval
--     would apply, not evidence that it was granted.
--   * It does not enable explanation generation, serving, disclosure or any
--     cloud-model dispatch. It creates storage for events; it produces none.
--
-- Provenance: generated mechanically from the two artifacts below, with the
-- transaction control lines removed and re-established around the whole body.
--   base  sha256 3462d149b4529f13acf80c7296592bee156c9f732db3edd776d98f67578dbdef
--   patch sha256 6942e254f416cca89b54872a9c7e6cb0e1a46c95c6a9d1e2b9fef21380880a48
-- Do not hand-edit this file. Edit the sources and regenerate, so the three
-- artifacts cannot drift apart.

BEGIN;

-- ===================== PART 1/2: base schema =====================
-- P2.1 — immutable, version-aware auditability for QG explanations.
--
-- Status: **DEFERRED, 2026-11-29.** Owner decision 1 was "Create the immutable QG
-- explanation audit tables: Reject". The 2026-11-29 continuation directive
-- supersedes that verdict: *"QG Explanation audit tables remain DEFERRED, not
-- rejected."* Deferred means the design is neither abandoned nor authorised — it
-- waits on the governance approvals the P2 package still lists as outstanding
-- (disclosure purpose, source-packet classification, model/endpoint
-- authorisation, fallback policy, reservation/dispatch/cost accounting, and a
-- finite extended-evaluation budget).
--
-- This file is therefore NOT a pending migration. It lives in
-- `migrations/deferred/` rather than `migrations/project1_ai/` so that no
-- migration runner, no `psql -f` sweep and no future session can apply it by
-- accident, while the design record stays intact and reviewable. The previous
-- location, `migrations/rejected/`, named a verdict the owner has since changed;
-- keeping the file there would have misreported the decision.
--
-- It is retained for two reasons: the design was proven 11/11 on the disposable
-- clone `project1_pg18_audit_proof`, and that proof is a historical record of
-- work performed; and the schema is the artefact the P2 approvals would apply.
-- Deleting the file would destroy the record; leaving it in the applyable
-- directory would risk an unauthorised schema change.
--
-- CONSEQUENCE WHILE DEFERRED (recorded, not worked around):
--   There is no durable record of a QG explanation being generated, served or
--   viewed. `QG_EXPLANATION_AUDIT_READY` is DEFERRED, not BLOCKED — the
--   capability is absent by decision rather than by obstacle. No substitute
--   table, no reuse of `project1_ai.explanation_results` (incompatible
--   semantics), and no application-side log-only shim is implemented: each would
--   present as auditability without providing it.
--
-- The file below is byte-identical to the reviewed candidate except for this
-- banner. It must not be applied to any non-disposable database, and it must not
-- be applied at all until the P2 approvals are recorded.
--
-- --- original header follows ---------------------------------------------
--
-- Status (superseded): REVIEW CANDIDATE. Not applied to the governed database.
-- The directive authorises preparing the model; creating tables in
-- `project1_ai` is a schema change that needs the Owner's approval, so this file
-- was proven on a disposable clone and left unapplied.
-- See deliverables/.../P2_AUDIT_AND_GOVERNANCE.md.
--
-- Why a new table rather than the EE-01 measurement tables
-- --------------------------------------------------------
-- `project1_ai.explanation_results` records an EE-01 *measurement* explanation:
-- it is keyed on snapshot_id + question_id and carries report sections. A QG
-- explanation is keyed on candidate_id + candidate_revision, has no snapshot and
-- no report section, and its authority is `NONE` rather than `CANDIDATE_UNVERIFIED`.
-- Reusing that table would either force nullable columns that mean different
-- things in the two rows, or make a QG explanation look like a measurement
-- explanation to every existing reader. The semantics are incompatible, so the
-- table is separate and the constraint below makes the incompatibility explicit.
--
-- The distinction this schema exists to enforce
-- ---------------------------------------------
-- * `qg_explanation_audit` records that an explanation was **generated** and, in
--   the same row, what was **served**. Nothing here proves anyone looked at it.
-- * `qg_explanation_audit_events` records a **verified display** or **owner
--   review**, and its CHECK admits no other kind. So "generated" cannot be
--   written as if it were "viewed": the two live in different tables with
--   different write paths, and the view at the bottom reports them separately.


-- Append-only enforcement, shared by both tables. UPDATE and DELETE are refused
-- outright; the function is `SECURITY DEFINER`-free on purpose so a role cannot
-- inherit the ability to bypass it.
CREATE OR REPLACE FUNCTION project1_ai.deny_mutation_qg_explanation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'QG_EXPLANATION_AUDIT_IS_APPEND_ONLY: % on % is refused; record a new row instead',
        TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$;

CREATE TABLE IF NOT EXISTS project1_ai.qg_explanation_audit (
    audit_id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),

    -- identity of the explanation and of the thing it explains
    explanation_id       text        NOT NULL,
    idempotency_key      char(64)    NOT NULL,
    assessment_id        uuid        NOT NULL,
    candidate_id         uuid        NOT NULL,
    owner_user_id        uuid        NOT NULL,          -- the authorised actor
    candidate_revision   integer,

    -- what the explanation was computed from
    source_fingerprint   char(64)    NOT NULL,
    context_hash         char(64),
    candidate_digest     char(64),

    -- which code produced it, and under which prompt
    renderer_version     text        NOT NULL,
    prompt_version       text,
    prompt_sha256        char(64),
    model_requested      text,
    model_returned       text,
    origin               text        NOT NULL,
    execution_kind       text        NOT NULL,

    -- what was decided, and what was served
    validation_status    text        NOT NULL,
    validation_findings  jsonb       NOT NULL DEFAULT '[]'::jsonb,
    outcome              text        NOT NULL,
    refusal_code         text,
    authority            text        NOT NULL DEFAULT 'NONE',
    admitted             boolean     NOT NULL DEFAULT false,
    served               boolean     NOT NULL DEFAULT false,

    recorded_at          timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT qg_explanation_audit_idempotent UNIQUE (idempotency_key),
    CONSTRAINT qg_explanation_audit_origin CHECK (
        origin IN ('DETERMINISTIC_TEMPLATE', 'AI_MODEL')),
    CONSTRAINT qg_explanation_audit_execution_kind CHECK (
        execution_kind IN ('DETERMINISTIC_ONLY', 'AI_ATTEMPTED')),
    CONSTRAINT qg_explanation_audit_validation_status CHECK (
        validation_status IN ('valid', 'invalid', 'not_validated')),
    CONSTRAINT qg_explanation_audit_outcome CHECK (
        outcome IN ('RENDERED', 'WITHHELD')),
    -- A withheld explanation must name why, and a rendered one must not.
    CONSTRAINT qg_explanation_audit_refusal_paired CHECK (
        (outcome = 'WITHHELD') = (refusal_code IS NOT NULL)),
    -- A model identity belongs to a model origin and to nothing else.
    CONSTRAINT qg_explanation_audit_model_paired CHECK (
        (origin = 'AI_MODEL') = (model_returned IS NOT NULL)),
    -- An AI result must name the prompt it ran under.
    CONSTRAINT qg_explanation_audit_ai_needs_prompt CHECK (
        origin <> 'AI_MODEL' OR (prompt_version IS NOT NULL AND prompt_sha256 IS NOT NULL)),
    -- This table records candidate explanations only. It may never assert
    -- authority or admission; that is the report layer's decision, not this one.
    CONSTRAINT qg_explanation_audit_never_authoritative CHECK (
        authority = 'NONE' AND admitted = false),
    CONSTRAINT qg_explanation_audit_served_needs_rendered CHECK (
        served = false OR outcome = 'RENDERED')
);

CREATE INDEX IF NOT EXISTS qg_explanation_audit_candidate_idx
    ON project1_ai.qg_explanation_audit (assessment_id, candidate_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS qg_explanation_audit_owner_idx
    ON project1_ai.qg_explanation_audit (owner_user_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS project1_ai.qg_explanation_audit_events (
    event_id        uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    audit_id        uuid        NOT NULL
                    REFERENCES project1_ai.qg_explanation_audit (audit_id),
    event_kind      text        NOT NULL,
    actor_user_id   uuid        NOT NULL,
    detail          jsonb       NOT NULL DEFAULT '{}'::jsonb,
    occurred_at     timestamptz NOT NULL DEFAULT now(),

    -- Only proof of a human seeing it may be recorded here. "Generated" and
    -- "served" are columns on the audit row; they cannot be re-entered as events.
    CONSTRAINT qg_explanation_event_kind CHECK (
        event_kind IN ('DISPLAYED', 'OWNER_REVIEWED')),
    CONSTRAINT qg_explanation_event_idempotent
        UNIQUE (audit_id, event_kind, actor_user_id)
);

CREATE INDEX IF NOT EXISTS qg_explanation_event_audit_idx
    ON project1_ai.qg_explanation_audit_events (audit_id, occurred_at DESC);

DROP TRIGGER IF EXISTS qg_explanation_audit_append_only
    ON project1_ai.qg_explanation_audit;
CREATE TRIGGER qg_explanation_audit_append_only
    BEFORE UPDATE OR DELETE ON project1_ai.qg_explanation_audit
    FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();

DROP TRIGGER IF EXISTS qg_explanation_event_append_only
    ON project1_ai.qg_explanation_audit_events;
CREATE TRIGGER qg_explanation_event_append_only
    BEFORE UPDATE OR DELETE ON project1_ai.qg_explanation_audit_events
    FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();

-- The question a reviewer actually asks, answered without joining by hand:
-- generated/served come from the audit row, viewed/reviewed only from events.
CREATE OR REPLACE VIEW project1_ai.qg_explanation_view_state AS
SELECT
    a.audit_id,
    a.assessment_id,
    a.candidate_id,
    a.owner_user_id,
    a.outcome,
    a.recorded_at                                        AS generated_at,
    a.served                                             AS served,
    (d.audit_id IS NOT NULL)                             AS displayed,
    d.occurred_at                                        AS displayed_at,
    (r.audit_id IS NOT NULL)                             AS owner_reviewed,
    r.occurred_at                                        AS owner_reviewed_at,
    -- The distinction the directive asks for, stated as one field: an
    -- explanation that was generated and served but never displayed is
    -- UNVIEWED, and no amount of serving turns it into VIEWED.
    CASE
        WHEN d.audit_id IS NOT NULL THEN 'VIEWED'
        WHEN a.served               THEN 'SERVED_NOT_VIEWED'
        ELSE 'GENERATED_NOT_SERVED'
    END                                                  AS view_state
FROM project1_ai.qg_explanation_audit a
LEFT JOIN project1_ai.qg_explanation_audit_events d
       ON d.audit_id = a.audit_id AND d.event_kind = 'DISPLAYED'
LEFT JOIN project1_ai.qg_explanation_audit_events r
       ON r.audit_id = a.audit_id AND r.event_kind = 'OWNER_REVIEWED';

COMMENT ON TABLE project1_ai.qg_explanation_audit IS
    'Append-only audit of QG explanation generation and serving. Generated/served '
    'only: proof of display lives in qg_explanation_audit_events.';
COMMENT ON TABLE project1_ai.qg_explanation_audit_events IS
    'Append-only proof that a person saw an explanation. DISPLAYED and '
    'OWNER_REVIEWED only; generation and serving are not events.';

-- ================= PART 2/2: RLS, privileges, views ==============
-- P2.1b — RLS, privilege and append-only CORRECTION for the QG explanation audit.
--
-- Status: **REVIEW CANDIDATE, NOT AUTHORISED.** This file is NOT a pending
-- migration and must not be applied to the governed database. It is a *separate*
-- artifact from `20261129_04_qg_explanation_audit.sql`, which stays byte-for-byte
-- as reviewed and deferred. Nothing here modifies, replaces or supersedes that
-- file's recorded status.
--
-- Why a separate file
-- -------------------
-- The deferred original creates `project1_ai.qg_explanation_audit` and
-- `project1_ai.qg_explanation_audit_events` with **no row-level security**, while
-- every other owner-scoped table in `project1_ai` (`bdj_results`,
-- `explanation_results`, `bdj_objective_dispositions`) is ENABLE + FORCE RLS with
-- an `owner_scope` policy. An audit table that any role with table SELECT can
-- read in full is not an audit table: it records who decided what about whose
-- assessment, and it must not be readable across owners.
--
-- The original also has four smaller gaps this file closes:
--
--   1. `qg_explanation_audit_events` carries no owner column, so ownership can
--      only be expressed by a correlated subquery on the parent. This file adds
--      `owner_user_id` plus a *composite* foreign key, which makes "the event's
--      owner is the parent row's owner" a declarative guarantee instead of a
--      query the writer has to remember.
--   2. `qg_explanation_view_state` is a plain view. A view without
--      `security_invoker` runs with the *view owner's* privileges, so it would
--      read straight through the RLS on both tables. It is recreated with
--      `security_invoker = true`.
--   3. The append-only triggers are row-level only. `TRUNCATE` bypasses row
--      triggers entirely, so an empty-the-table path existed. A statement-level
--      TRUNCATE trigger is added to both tables.
--   4. No privileges are granted or revoked. This file states the minimum set
--      explicitly and revokes PUBLIC.
--
-- What this file does NOT do
-- --------------------------
-- * It does not grant `CREATE` on `project1_ai` to any application role. The
--   runtime roles keep `USAGE` only; schema changes stay with the owner.
-- * It does not decide the six governance approvals the original lists as
--   outstanding (disclosure purpose, source-packet classification, model and
--   endpoint authorisation, fallback policy, reservation/dispatch/cost
--   accounting, finite extended-evaluation budget). Technical readiness is not
--   governance authorisation; this file cannot and does not supply the latter.
-- * It does not enforce that `assessment_id` names an assessment owned by
--   `owner_user_id`. That check spans `public.assessment` in another schema and
--   is enforced by the writing service from the authenticated request, exactly
--   as `bdj_results` does. It is recorded here as a known limitation rather than
--   pretended away by a policy that would need cross-schema visibility.
--
-- Shape guarantees: additive, transactional, idempotent, RLS-aware,
-- append-only, compatible with the deferred original having been applied first,
-- and reversible only under separately authorised conditions (see
-- `20261129_04_qg_explanation_audit_rollback.sql`; this file adds no new
-- destructive step).


SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- ---------------------------------------------------------------------------
-- 1. Append-only enforcement, shared by both tables.
--
-- `SECURITY DEFINER`-free on purpose: a role cannot inherit the ability to
-- bypass its own trigger. The function raises for any operation it is attached
-- to, so the same function serves row-level UPDATE/DELETE and statement-level
-- TRUNCATE.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION project1_ai.deny_mutation_qg_explanation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION
        'QG_EXPLANATION_AUDIT_IS_APPEND_ONLY: % on % is refused; record a new row instead',
        TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'restrict_violation';
END;
$$;

-- ---------------------------------------------------------------------------
-- 2. Generation/serving table (identical to the deferred original).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS project1_ai.qg_explanation_audit (
    audit_id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),

    explanation_id       text        NOT NULL,
    idempotency_key      char(64)    NOT NULL,
    assessment_id        uuid        NOT NULL,
    candidate_id         uuid        NOT NULL,
    owner_user_id        uuid        NOT NULL,
    candidate_revision   integer,

    source_fingerprint   char(64)    NOT NULL,
    context_hash         char(64),
    candidate_digest     char(64),

    renderer_version     text        NOT NULL,
    prompt_version       text,
    prompt_sha256        char(64),
    model_requested      text,
    model_returned       text,
    origin               text        NOT NULL,
    execution_kind       text        NOT NULL,

    validation_status    text        NOT NULL,
    validation_findings  jsonb       NOT NULL DEFAULT '[]'::jsonb,
    outcome              text        NOT NULL,
    refusal_code         text,
    authority            text        NOT NULL DEFAULT 'NONE',
    admitted             boolean     NOT NULL DEFAULT false,
    served               boolean     NOT NULL DEFAULT false,

    recorded_at          timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT qg_explanation_audit_idempotent UNIQUE (idempotency_key),
    CONSTRAINT qg_explanation_audit_origin CHECK (
        origin IN ('DETERMINISTIC_TEMPLATE', 'AI_MODEL')),
    CONSTRAINT qg_explanation_audit_execution_kind CHECK (
        execution_kind IN ('DETERMINISTIC_ONLY', 'AI_ATTEMPTED')),
    CONSTRAINT qg_explanation_audit_validation_status CHECK (
        validation_status IN ('valid', 'invalid', 'not_validated')),
    CONSTRAINT qg_explanation_audit_outcome CHECK (
        outcome IN ('RENDERED', 'WITHHELD')),
    CONSTRAINT qg_explanation_audit_refusal_paired CHECK (
        (outcome = 'WITHHELD') = (refusal_code IS NOT NULL)),
    CONSTRAINT qg_explanation_audit_model_paired CHECK (
        (origin = 'AI_MODEL') = (model_returned IS NOT NULL)),
    CONSTRAINT qg_explanation_audit_ai_needs_prompt CHECK (
        origin <> 'AI_MODEL' OR (prompt_version IS NOT NULL AND prompt_sha256 IS NOT NULL)),
    CONSTRAINT qg_explanation_audit_never_authoritative CHECK (
        authority = 'NONE' AND admitted = false),
    CONSTRAINT qg_explanation_audit_served_needs_rendered CHECK (
        served = false OR outcome = 'RENDERED')
);

CREATE INDEX IF NOT EXISTS qg_explanation_audit_candidate_idx
    ON project1_ai.qg_explanation_audit (assessment_id, candidate_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS qg_explanation_audit_owner_idx
    ON project1_ai.qg_explanation_audit (owner_user_id, recorded_at DESC);

-- ---------------------------------------------------------------------------
-- 3. Display/review events table, with the owner column the original lacks.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS project1_ai.qg_explanation_audit_events (
    event_id        uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    audit_id        uuid        NOT NULL,
    event_kind      text        NOT NULL,
    actor_user_id   uuid        NOT NULL,
    detail          jsonb       NOT NULL DEFAULT '{}'::jsonb,
    occurred_at     timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT qg_explanation_event_kind CHECK (
        event_kind IN ('DISPLAYED', 'OWNER_REVIEWED')),
    CONSTRAINT qg_explanation_event_idempotent
        UNIQUE (audit_id, event_kind, actor_user_id)
);

-- Upgrade path for a database where the deferred original was already applied:
-- the row-level append-only trigger must not block the one-time backfill, so it
-- is dropped first and recreated in section 6. The backfill copies the parent's
-- owner; it does not change what the event means.
DROP TRIGGER IF EXISTS qg_explanation_event_append_only
    ON project1_ai.qg_explanation_audit_events;

ALTER TABLE project1_ai.qg_explanation_audit_events
    ADD COLUMN IF NOT EXISTS owner_user_id uuid;

UPDATE project1_ai.qg_explanation_audit_events e
   SET owner_user_id = a.owner_user_id
  FROM project1_ai.qg_explanation_audit a
 WHERE e.audit_id = a.audit_id
   AND e.owner_user_id IS NULL;

ALTER TABLE project1_ai.qg_explanation_audit_events
    ALTER COLUMN owner_user_id SET NOT NULL;

-- Parent linkage + ownership consistency in one constraint. `audit_id` is
-- already unique on the parent (it is the primary key); naming the pair
-- explicitly gives the child a target it can reference.
ALTER TABLE project1_ai.qg_explanation_audit
    DROP CONSTRAINT IF EXISTS qg_explanation_audit_audit_owner_key;
ALTER TABLE project1_ai.qg_explanation_audit
    ADD CONSTRAINT qg_explanation_audit_audit_owner_key
    UNIQUE (audit_id, owner_user_id);

-- The original's single-column FK is replaced, not duplicated: the composite
-- one proves the same thing and proves ownership as well.
ALTER TABLE project1_ai.qg_explanation_audit_events
    DROP CONSTRAINT IF EXISTS qg_explanation_audit_events_audit_id_fkey;

ALTER TABLE project1_ai.qg_explanation_audit_events
    DROP CONSTRAINT IF EXISTS qg_explanation_event_parent;
ALTER TABLE project1_ai.qg_explanation_audit_events
    ADD CONSTRAINT qg_explanation_event_parent
    FOREIGN KEY (audit_id, owner_user_id)
    REFERENCES project1_ai.qg_explanation_audit (audit_id, owner_user_id);

-- The actor who saw the explanation is the owner it belongs to. Under the
-- policies in section 5 that is already the only reachable case, so this states
-- an invariant rather than adding a restriction.
ALTER TABLE project1_ai.qg_explanation_audit_events
    DROP CONSTRAINT IF EXISTS qg_explanation_event_actor_is_owner;
ALTER TABLE project1_ai.qg_explanation_audit_events
    ADD CONSTRAINT qg_explanation_event_actor_is_owner
    CHECK (actor_user_id = owner_user_id);

CREATE INDEX IF NOT EXISTS qg_explanation_event_audit_idx
    ON project1_ai.qg_explanation_audit_events (audit_id, occurred_at DESC);
CREATE INDEX IF NOT EXISTS qg_explanation_event_owner_idx
    ON project1_ai.qg_explanation_audit_events (owner_user_id, occurred_at DESC);

-- ---------------------------------------------------------------------------
-- 4. Row-level security, following the `project1_ai` convention.
--
-- FORCE (not just ENABLE) so the table owner is subject to its own policies,
-- exactly as `explanation_results` is. The actor is the same
-- `project1.actor_id` setting every other owner-scoped table reads.
-- ---------------------------------------------------------------------------
ALTER TABLE project1_ai.qg_explanation_audit        ENABLE ROW LEVEL SECURITY;
ALTER TABLE project1_ai.qg_explanation_audit        FORCE  ROW LEVEL SECURITY;
ALTER TABLE project1_ai.qg_explanation_audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE project1_ai.qg_explanation_audit_events FORCE  ROW LEVEL SECURITY;

DROP POLICY IF EXISTS owner_scope ON project1_ai.qg_explanation_audit;
CREATE POLICY owner_scope ON project1_ai.qg_explanation_audit
    FOR ALL
    USING (owner_user_id =
           (NULLIF(current_setting('project1.actor_id', true), ''))::uuid)
    WITH CHECK (owner_user_id =
           (NULLIF(current_setting('project1.actor_id', true), ''))::uuid);

DROP POLICY IF EXISTS owner_scope ON project1_ai.qg_explanation_audit_events;
CREATE POLICY owner_scope ON project1_ai.qg_explanation_audit_events
    FOR ALL
    USING (owner_user_id =
           (NULLIF(current_setting('project1.actor_id', true), ''))::uuid)
    WITH CHECK (owner_user_id =
           (NULLIF(current_setting('project1.actor_id', true), ''))::uuid);

-- Deliberately NOT the `technical_audit_read USING (true)` policy the older
-- tables carry. That policy is permissive and unscoped, so on those tables any
-- role holding table SELECT reads every owner's rows. Here the unscoped read is
-- attached to the audit roles by name, so a runtime role that needs SELECT (for
-- `INSERT ... RETURNING audit_id`) still sees only its own actor's rows.
DROP POLICY IF EXISTS audit_read ON project1_ai.qg_explanation_audit;
CREATE POLICY audit_read ON project1_ai.qg_explanation_audit
    FOR SELECT TO p1ai_audit, p1ai_auditor
    USING (true);

DROP POLICY IF EXISTS audit_read ON project1_ai.qg_explanation_audit_events;
CREATE POLICY audit_read ON project1_ai.qg_explanation_audit_events
    FOR SELECT TO p1ai_audit, p1ai_auditor
    USING (true);

DROP POLICY IF EXISTS owner_admin_read ON project1_ai.qg_explanation_audit;
CREATE POLICY owner_admin_read ON project1_ai.qg_explanation_audit
    FOR SELECT TO p1ai_owner
    USING (true);

DROP POLICY IF EXISTS owner_admin_read ON project1_ai.qg_explanation_audit_events;
CREATE POLICY owner_admin_read ON project1_ai.qg_explanation_audit_events
    FOR SELECT TO p1ai_owner
    USING (true);

-- ---------------------------------------------------------------------------
-- 5. Append-only triggers: row-level UPDATE/DELETE, statement-level TRUNCATE.
-- ---------------------------------------------------------------------------
DROP TRIGGER IF EXISTS qg_explanation_audit_append_only
    ON project1_ai.qg_explanation_audit;
CREATE TRIGGER qg_explanation_audit_append_only
    BEFORE UPDATE OR DELETE ON project1_ai.qg_explanation_audit
    FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();

DROP TRIGGER IF EXISTS qg_explanation_event_append_only
    ON project1_ai.qg_explanation_audit_events;
CREATE TRIGGER qg_explanation_event_append_only
    BEFORE UPDATE OR DELETE ON project1_ai.qg_explanation_audit_events
    FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();

DROP TRIGGER IF EXISTS qg_explanation_audit_no_truncate
    ON project1_ai.qg_explanation_audit;
CREATE TRIGGER qg_explanation_audit_no_truncate
    BEFORE TRUNCATE ON project1_ai.qg_explanation_audit
    FOR EACH STATEMENT EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();

DROP TRIGGER IF EXISTS qg_explanation_event_no_truncate
    ON project1_ai.qg_explanation_audit_events;
CREATE TRIGGER qg_explanation_event_no_truncate
    BEFORE TRUNCATE ON project1_ai.qg_explanation_audit_events
    FOR EACH STATEMENT EXECUTE FUNCTION project1_ai.deny_mutation_qg_explanation();

-- ---------------------------------------------------------------------------
-- 6. The reviewer's view, with RLS applied as the caller.
--
-- `security_invoker = true` is the whole point: without it the view executes
-- with the view owner's privileges and reads through both tables' policies, so
-- it would hand any grantee every owner's audit trail.
-- ---------------------------------------------------------------------------
DROP VIEW IF EXISTS project1_ai.qg_explanation_view_state;
CREATE VIEW project1_ai.qg_explanation_view_state
    WITH (security_invoker = true) AS
SELECT
    a.audit_id,
    a.assessment_id,
    a.candidate_id,
    a.owner_user_id,
    a.outcome,
    a.recorded_at                                        AS generated_at,
    a.served                                             AS served,
    (d.audit_id IS NOT NULL)                             AS displayed,
    d.occurred_at                                        AS displayed_at,
    (r.audit_id IS NOT NULL)                             AS owner_reviewed,
    r.occurred_at                                        AS owner_reviewed_at,
    CASE
        WHEN d.audit_id IS NOT NULL THEN 'VIEWED'
        WHEN a.served               THEN 'SERVED_NOT_VIEWED'
        ELSE 'GENERATED_NOT_SERVED'
    END                                                  AS view_state
FROM project1_ai.qg_explanation_audit a
LEFT JOIN project1_ai.qg_explanation_audit_events d
       ON d.audit_id = a.audit_id AND d.event_kind = 'DISPLAYED'
LEFT JOIN project1_ai.qg_explanation_audit_events r
       ON r.audit_id = a.audit_id AND r.event_kind = 'OWNER_REVIEWED';

-- ---------------------------------------------------------------------------
-- 7. Minimum privileges.
--
-- Schema USAGE only. `CREATE` on `project1_ai` stays with the schema owner:
-- an application role that can create objects can create a table with RLS
-- disabled, so this is the boundary that makes the rest of the file hold.
-- ---------------------------------------------------------------------------
GRANT USAGE ON SCHEMA project1_ai
    TO p1ai_engine, p1ai_audit, p1ai_auditor, p1ai_owner;

REVOKE ALL ON project1_ai.qg_explanation_audit
    FROM PUBLIC, p1ai_engine, p1ai_audit, p1ai_auditor, p1ai_owner;
REVOKE ALL ON project1_ai.qg_explanation_audit_events
    FROM PUBLIC, p1ai_engine, p1ai_audit, p1ai_auditor, p1ai_owner;

-- Writer: append a generation/serving row, and read back the row it just wrote
-- (`INSERT ... RETURNING audit_id` needs SELECT on the returned column). It is
-- not given the unscoped read policy, so "read back" means its own actor's rows.
GRANT INSERT, SELECT ON project1_ai.qg_explanation_audit        TO p1ai_engine;
GRANT INSERT, SELECT ON project1_ai.qg_explanation_audit_events TO p1ai_engine;

-- Audit readers: read everything, write nothing.
GRANT SELECT ON project1_ai.qg_explanation_audit        TO p1ai_audit, p1ai_auditor;
GRANT SELECT ON project1_ai.qg_explanation_audit_events TO p1ai_audit, p1ai_auditor;

-- Owner: read everything, and record the one event only the owner may raise.
GRANT SELECT ON project1_ai.qg_explanation_audit        TO p1ai_owner;
GRANT SELECT, INSERT ON project1_ai.qg_explanation_audit_events TO p1ai_owner;

-- The view is a separate object; grants on the tables do not carry over.
REVOKE ALL ON project1_ai.qg_explanation_view_state
    FROM PUBLIC, p1ai_engine, p1ai_audit, p1ai_auditor, p1ai_owner;
GRANT SELECT ON project1_ai.qg_explanation_view_state
    TO p1ai_audit, p1ai_auditor, p1ai_owner;

-- No UPDATE or DELETE grant is issued anywhere. The triggers refuse those
-- operations even if a future grant adds them, and the TRUNCATE triggers close
-- the path that bypasses row triggers.

COMMENT ON TABLE project1_ai.qg_explanation_audit IS
    'Append-only audit of QG explanation generation and serving. Generated/served '
    'only: proof of display lives in qg_explanation_audit_events. RLS: owner_scope '
    '(FORCE); unscoped read is granted by role, not by policy.';
COMMENT ON TABLE project1_ai.qg_explanation_audit_events IS
    'Append-only proof that a person saw an explanation. DISPLAYED and '
    'OWNER_REVIEWED only; generation and serving are not events. Owner is '
    'constrained to the parent row''s owner by a composite foreign key.';
COMMENT ON COLUMN project1_ai.qg_explanation_audit_events.owner_user_id IS
    'Denormalised from the parent audit row and enforced by the composite foreign '
    'key qg_explanation_event_parent; it exists so row-level security can be '
    'expressed without a correlated subquery on the parent.';

COMMIT;
