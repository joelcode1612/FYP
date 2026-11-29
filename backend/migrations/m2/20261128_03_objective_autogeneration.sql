-- CP-M2-REV-GEN-21 / D-1: the initial automatic generation pass, claimed at most
-- once per assessment lifecycle.
--
-- The contradiction this resolves
-- -------------------------------
-- Two owner instructions were read as incompatible:
--
--   (a) "initial eligible automatic generation at most once"
--   (b) "Do not enforce one generation pass per confirmed source. Multiple
--        legitimate manual generation passes must be supported through
--        independently authorized execution bindings."
--
-- They are not incompatible. They are about different passes.
--
-- (b) governs *manual* generation and forbids a per-source ceiling. A predicate
-- of the form "no attempt has ever been recorded against this exact source
-- revision" is exactly what (b) forbids: it makes the first pass terminal for the
-- whole confirmation, so three approvals would need three confirmations and the
-- cap of three becomes unreachable. ``runs.objective_generation_state`` was
-- rewritten to remove that predicate and must not get it back.
--
-- (a) governs the *automatic initial* pass -- the one the system performs without
-- the owner pressing anything. Its ceiling is one per assessment lifecycle, not
-- one per source. That is the whole distinction: the unit of the count is the
-- **assessment**, not the confirmation and not the fingerprint.
--
-- Why the marker is a row and not a predicate over history
-- --------------------------------------------------------
-- A predicate cannot answer this question. Every historical objective row for
-- this assessment was produced by a manual pass, so "has an automatic pass
-- happened?" is not derivable from ``m2_bdj_objective_proposals`` -- that table
-- records ``execution_mode`` as LIVE or SIMULATED, which is *how* the pass was
-- transmitted, not *who initiated* it. Reconstructing initiation from the ledger
-- would be inference dressed as evidence.
--
-- So the claim is recorded explicitly, and the primary key is the guarantee.
-- ``assessment_id`` as PRIMARY KEY means at most one row per assessment can ever
-- exist. Two concurrent dispatches cannot both win: the second INSERT raises a
-- unique violation, which is a refusal at the point of the claim rather than a
-- check that can be raced between reading and writing.
--
-- The claim is taken **before** the provider call and is not released on failure.
-- That direction is deliberate. "At most once" is a ceiling, and a failed
-- automatic pass that could be retried automatically is a crash loop that spends
-- money on every restart. If the automatic pass fails, the owner still has the
-- Generate control -- (b) guarantees it is never blocked -- so no capability is
-- lost. The row records ``FAILED`` so the failure is visible rather than silent.
--
-- No DELETE is granted. A claimed marker must not be removable, or the ceiling
-- would be advisory.
--
-- Why project1_ai and not public
-- ------------------------------
-- This is AI-execution lifecycle state, and the reader that needs it
-- (``runs.objective_generation_state``) already runs on the ledger engine, which
-- authenticates as ``p1ai_engine`` and narrows to ``p1ai_runtime``. An earlier
-- revision of this migration created the table in ``public`` beside the ``m2_*``
-- tables; that was wrong on two counts -- ``p1ai_runtime`` has no privileges on
-- ``public.m2_assessments``, so the ownership subquery could not be evaluated,
-- and lifecycle state is not M2 content. The table lives here, and the earlier
-- ``public`` object is dropped by this migration so the two cannot diverge.
--
-- What this table does NOT do
-- ---------------------------
-- It does not gate the Generate control. Manual eligibility continues to be
-- computed by ``runs.objective_generation_state`` from capacity and decisions
-- only. A row here is invisible to that function, by design: the mandate's
-- "Do not prevent legitimate manual generation merely because the initial
-- automatic pass occurred" is satisfied structurally, not by a special case.
--
-- Measured before applying (read-only, authoritative 5544, actor bound):
--   m2_bdj_objective_proposals rows: 22 (8 for assessment 1ec3e873…)
--   execution_mode values: LIVE 16, SIMULATED 6   -- no AUTOMATIC/MANUAL split
--   p1ai_runtime privileges on public.m2_assessments: none
--   project1_ai.m2_objective_autogeneration: absent
--
-- Rollback: 20261128_03_objective_autogeneration_rollback.sql
--
-- This migration grants no generation authority, dispatches nothing and approves
-- nothing. It records that one automatic pass has been claimed.

BEGIN;

-- Remove the mistaken earlier location if this migration ran in a previous form.
DROP TABLE IF EXISTS public.m2_objective_autogeneration;

CREATE TABLE IF NOT EXISTS project1_ai.m2_objective_autogeneration (
    assessment_id       uuid PRIMARY KEY,
    owner_user_id       uuid NOT NULL,
    confirmation_id     uuid NOT NULL,
    assessment_revision integer NOT NULL,
    source_fingerprint  character varying NOT NULL,
    outcome             text NOT NULL,
    withhold_reason     text,
    proposal_count      integer,
    claimed_at          timestamp with time zone NOT NULL DEFAULT now(),
    CONSTRAINT m2_objective_autogeneration_outcome_ck
        CHECK (outcome IN ('CLAIMED', 'DISPATCHED', 'FAILED'))
);

COMMENT ON TABLE project1_ai.m2_objective_autogeneration IS
'CP-M2-REV-GEN-21: the initial automatic objective generation pass, claimed at '
'most once per assessment lifecycle. The PRIMARY KEY on assessment_id is the '
'ceiling -- it is the assessment that is counted, not the confirmation and not '
'the source fingerprint, which is what keeps this from becoming the per-source '
'predicate the owner forbade. The claim is taken before dispatch and is not '
'released on failure, so a failing automatic pass cannot loop; the owner''s '
'manual Generate control remains available and is never gated on this table.';

COMMENT ON COLUMN project1_ai.m2_objective_autogeneration.outcome IS
'CLAIMED = taken before dispatch; DISPATCHED = the provider call returned; '
'FAILED = the claim was spent and the pass did not complete. All three consume '
'the single automatic pass.';

ALTER TABLE project1_ai.m2_objective_autogeneration ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS owner_scope ON project1_ai.m2_objective_autogeneration;
DROP POLICY IF EXISTS technical_audit_read ON project1_ai.m2_objective_autogeneration;

-- The same owner predicate the sibling ledger tables use, so one actor binding
-- governs the whole schema and there is no second convention to remember.
CREATE POLICY owner_scope ON project1_ai.m2_objective_autogeneration
    USING (owner_user_id = (NULLIF(current_setting('project1.actor_id', true), ''))::uuid)
    WITH CHECK (owner_user_id = (NULLIF(current_setting('project1.actor_id', true), ''))::uuid);

-- Matches ``attempts`` and ``runs``: the audit role may read the trail.
CREATE POLICY technical_audit_read ON project1_ai.m2_objective_autogeneration
    FOR SELECT USING (true);

-- INSERT and SELECT carry the claim; UPDATE lets the claim record its outcome.
-- UPDATE is the one privilege this table needs that ``attempts`` does not, since
-- a claim moves from CLAIMED to DISPATCHED/FAILED in place. DELETE is
-- deliberately absent: see the header.
GRANT SELECT, INSERT, UPDATE ON project1_ai.m2_objective_autogeneration
    TO p1ai_runtime;

-- A reader that finds this table refusing an insert needs to know the rule is
-- deliberate. Fail the migration if the ceiling is not the one described above.
DO $$
DECLARE
    v_pk text;
    v_rls boolean;
BEGIN
    SELECT conname INTO v_pk
      FROM pg_constraint
     WHERE conrelid = 'project1_ai.m2_objective_autogeneration'::regclass
       AND contype = 'p';
    IF v_pk IS NULL THEN
        RAISE EXCEPTION 'm2_objective_autogeneration has no primary key; the once-only ceiling is not enforced';
    END IF;

    SELECT relrowsecurity INTO v_rls
      FROM pg_class WHERE oid = 'project1_ai.m2_objective_autogeneration'::regclass;
    IF v_rls IS NOT TRUE THEN
        RAISE EXCEPTION 'row level security is not enabled on m2_objective_autogeneration';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
         WHERE schemaname = 'project1_ai'
           AND tablename = 'm2_objective_autogeneration'
           AND policyname = 'owner_scope') THEN
        RAISE EXCEPTION 'owner_scope policy was not created';
    END IF;
END
$$;

COMMIT;
