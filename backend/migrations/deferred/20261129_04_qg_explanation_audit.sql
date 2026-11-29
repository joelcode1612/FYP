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

BEGIN;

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

COMMIT;
