-- CP-ACT-03: record what refused a QG dispatch, as append-only history.
--
-- Status: PROPOSED. Not applied to the authoritative database. Applying it
-- creates a table in the project1_ai ledger schema, which earlier programmes
-- cite as evidence, so it is an owner step.
--
-- Why a new table, after the brief asked for none
-- -----------------------------------------------
-- The original design added nullable columns to ``attempt_receipts`` and
-- updated them after validation. That design is **impossible here**, and the
-- reason is a governance control, not an oversight:
--
--   project1_ai.immutable_history  BEFORE UPDATE OR DELETE
--     -> deny_mutation() raises 'Workflow history is append-only'
--
-- Verified against the isolated clone: the UPDATE fails with exactly that
-- exception. A receipt is written by the ledger at dispatch time, before the
-- application has validated the answer, so the application outcome cannot be
-- supplied at INSERT either. Widening the row is therefore unavailable by
-- design, and the brief's escape clause — "if the existing execution ledger
-- cannot support the required information" — applies.
--
-- The honest alternative is a companion table with the same immutability: one
-- INSERT per dispatch, written once by the application, never updated.

CREATE TABLE IF NOT EXISTS project1_ai.qg_dispatch_outcomes (
    outcome_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id              uuid NOT NULL REFERENCES project1_ai.runs (id),
    attempt_no          integer NOT NULL,
    outcome             text NOT NULL
                        CHECK (outcome IN ('VALIDATED','ABSTENTION','REFUSED','PERSIST_FAILED')),
    refusal_code        text,
    refusal_recoverable boolean,
    dispatch_no         integer NOT NULL DEFAULT 1
                        CHECK (dispatch_no >= 1),
    prompt_version      text,
    prompt_fingerprint  text,
    model_identity      text,
    owner_user_id       uuid NOT NULL,
    created_at          timestamptz NOT NULL DEFAULT now(),
    UNIQUE (run_id, attempt_no)
);

COMMENT ON TABLE project1_ai.qg_dispatch_outcomes IS
    'CP-ACT-03: application outcome of one QG dispatch. Append-only. Distinguishes provider success (attempt_receipts.outcome) from application acceptance.';
COMMENT ON COLUMN project1_ai.qg_dispatch_outcomes.refusal_code IS
    'The WorkflowHeld code the application raised, e.g. PROHIBITED_DEMAND_CLAIM. Never a provider status.';

ALTER TABLE project1_ai.qg_dispatch_outcomes OWNER TO p1ai_owner;
ALTER TABLE project1_ai.qg_dispatch_outcomes ENABLE ROW LEVEL SECURITY;
ALTER TABLE project1_ai.qg_dispatch_outcomes FORCE ROW LEVEL SECURITY;

CREATE POLICY owner_scope ON project1_ai.qg_dispatch_outcomes USING
    (owner_user_id = nullif(current_setting('project1.actor_id', true), '')::uuid)
    WITH CHECK (owner_user_id = nullif(current_setting('project1.actor_id', true), '')::uuid);

CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE
    ON project1_ai.qg_dispatch_outcomes
    FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();

REVOKE ALL ON project1_ai.qg_dispatch_outcomes FROM PUBLIC;
GRANT SELECT, INSERT ON project1_ai.qg_dispatch_outcomes TO p1ai_runtime;
GRANT SELECT ON project1_ai.qg_dispatch_outcomes TO p1ai_audit;

-- Historical backfill: deliberately none.
--
-- Rows written before this table have no recoverable application outcome — the
-- code was logged, not stored, and the log has rotated. Guessing one would
-- fabricate evidence. A missing row is read by the application as
-- REFUSAL_REASON_UNAVAILABLE, which is the true statement.
