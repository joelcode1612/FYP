-- 20261130_01_bdj_objective_dispositions.sql
--
-- PERSISTENT EXECUTION DISPOSITIONS for the BDJ objective arm (DD-209/DD-210).
--
-- WHY THIS TABLE EXISTS
-- The append-only ledger records that a provider answered ('returned' on
-- project1_ai.attempt_receipts), and `runs.refine_with_domain` downgrades a
-- RETURNED receipt to RETURNED_NOT_PERSISTED whenever the attempt-bound domain
-- count is zero. Five different endings all collapse into that one reason:
--
--   1. the model returned recommendations and they persisted        (fine)
--   2. the model returned a valid empty recommendation set          (fine)
--   3. the model returned recommendations the duplicate guard withheld
--   4. the model returned recommendations validation refused
--   5. the governed write itself failed
--
-- The owner cannot tell "the system refused a repeat" from "the write failed",
-- and every one of them costs an attempt slot. This table records which ending
-- actually happened, per attempt, at the moment the route knows it.
--
-- WHY NOT attempt_receipts
-- `attempt_receipts.outcome` has a CHECK limited to {'returned','rejected',
-- 'unknown_outcome'} and the receipt is written by the provider layer before
-- the output is parsed, so it cannot know the disposition. Extending the
-- CHECK would still leave nobody to write the value. The disposition is known
-- in the route, which holds the ledger engine, so the record is written there.
--
-- WHY NOT m2_objective_autogeneration
-- Its PRIMARY KEY is assessment_id (one row per assessment, mutable) — the
-- wrong grain. An assessment legitimately has attempt 1 persisted and
-- attempts 2-3 withheld; overwriting one row erases exactly the history the
-- owner asked to preserve.
--
-- GRAIN AND APPEND-ONLY
-- One row per (run_id, attempt_no), PK matches attempt_receipts. The
-- immutable_history trigger makes every row write-once: a later pass cannot
-- rewrite what an earlier pass concluded. If the route somehow records twice
-- for the same attempt, ON CONFLICT DO NOTHING keeps the first record and the
-- response echoes disposition_recorded so the drop is observable, not silent.
--
-- AUTHORITY
-- Written by the route through the ledger engine (p1ai_engine → p1ai_runtime),
-- the same principal that writes bdj_results and the receipts. RLS mirrors
-- bdj_results: an owner sees own rows; the technical-audit role reads all.
--
-- This migration is DEFERRED pending owner approval. Until it is applied, the
-- writer feature-detects the table and records nothing; the live behaviour is
-- byte-for-byte the current behaviour. Applying it changes no existing table
-- and no existing row.

BEGIN;

CREATE TABLE IF NOT EXISTS project1_ai.bdj_objective_dispositions (
    run_id            uuid        NOT NULL,
    attempt_no        integer     NOT NULL CHECK (attempt_no >= 1 AND attempt_no <= 6),
    owner_user_id     uuid        NOT NULL,
    assessment_id     uuid        NOT NULL,
    disposition       text        NOT NULL,
    proposal_count    integer     NOT NULL DEFAULT 0 CHECK (proposal_count >= 0),
    withheld_count    integer     CHECK (withheld_count IS NULL OR withheld_count > 0),
    duplicate_basis   text,
    validation_detail text,
    detail            jsonb,
    created_at        timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT bdj_objective_dispositions_pkey
        PRIMARY KEY (run_id, attempt_no),
    -- The disposition belongs to a real reserved attempt. attempt_receipts
    -- carries the same FK, so the join path (run → attempt → receipt) is
    -- always total for rows this table admits.
    CONSTRAINT bdj_objective_dispositions_attempt_fkey
        FOREIGN KEY (run_id, owner_user_id, attempt_no)
        REFERENCES project1_ai.attempts (run_id, owner_user_id, attempt_no),
    -- The six endings P2 names. Anything else must be added here first —
    -- a disposition the CHECK refuses is a typo caught at write time, not a
    -- silent gap in the history.
    CONSTRAINT bdj_objective_dispositions_disposition_check
        CHECK (disposition = ANY (ARRAY[
            'PERSISTED'::text,
            'ZERO_RECOMMENDATION'::text,
            'DUPLICATE_WITHHELD'::text,
            'VALIDATION_REFUSED'::text,
            'PERSISTENCE_FAILED'::text,
            'PRE_DISPATCH_ABORT'::text])),
    -- A persisted ending must carry the count it persisted; a withheld or
    -- refused ending carries nothing by definition.
    CONSTRAINT bdj_objective_dispositions_count_check
        CHECK (disposition <> 'PERSISTED' OR proposal_count > 0),
    -- duplicate_basis only makes sense for the duplicate ending (the `basis`
    -- contract the duplicate report already carries: TEXT or CONSTRUCT).
    CONSTRAINT bdj_objective_dispositions_basis_check
        CHECK (duplicate_basis IS NULL
               OR (disposition = 'DUPLICATE_WITHHELD'
                   AND duplicate_basis IN ('TEXT', 'CONSTRUCT')))
);

-- Append-only, same mechanism and trigger name bdj_results and
-- bdj_raw_responses use: the row is written once by its attempt and can never
-- be revised or removed by any code path. DROP IF EXISTS first so re-running
-- this file (a verification replay) is idempotent.
DROP TRIGGER IF EXISTS immutable_history ON project1_ai.bdj_objective_dispositions;
CREATE TRIGGER immutable_history
    BEFORE UPDATE OR DELETE ON project1_ai.bdj_objective_dispositions
    FOR EACH ROW EXECUTE FUNCTION project1_ai.deny_mutation();

-- Row-level security mirrors bdj_results exactly: owner_scope for the actor,
-- technical_audit_read for the audit path. The NULLIF guard is copied because
-- current_setting(..., true) returns the empty string — not NULL — when the
-- setting is unset, and a bare cast of '' raises instead of filtering.
ALTER TABLE project1_ai.bdj_objective_dispositions ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS owner_scope ON project1_ai.bdj_objective_dispositions;
CREATE POLICY owner_scope
    ON project1_ai.bdj_objective_dispositions
    USING (owner_user_id
           = (NULLIF(current_setting('project1.actor_id'::text, true), ''))::uuid)
    WITH CHECK (owner_user_id
                = (NULLIF(current_setting('project1.actor_id'::text, true), ''))::uuid);

DROP POLICY IF EXISTS technical_audit_read
    ON project1_ai.bdj_objective_dispositions;
CREATE POLICY technical_audit_read
    ON project1_ai.bdj_objective_dispositions
    FOR SELECT
    USING (true);

-- Grants mirror bdj_results: the runtime principal writes, the engine login
-- keeps its own INSERT for the direct-ledger paths, the M2 runtime reads.
GRANT SELECT, INSERT ON project1_ai.bdj_objective_dispositions TO p1ai_runtime;
GRANT SELECT, INSERT ON project1_ai.bdj_objective_dispositions TO p1ai_engine;
GRANT SELECT ON project1_ai.bdj_objective_dispositions TO p1_m2_runtime;

COMMIT;
