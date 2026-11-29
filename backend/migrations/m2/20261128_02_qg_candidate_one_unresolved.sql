-- CP-M2-REV-GEN-23: at most one *unresolved* question candidate per additional
-- research objective.
--
-- The gap this closes
-- -------------------
-- ``public.m2_qg_active_question`` (migration 20261128_01) already refuses a
-- second live *selection*. Nothing refused a second unresolved *candidate*: the
-- generation route issued one authorization per request, and every request that
-- produced a candidate left it in ``VALIDATED`` until someone reviewed it. Two
-- passes therefore produced two candidates awaiting the same decision, which is
-- the state this database was in before the selection cap existed — several
-- candidates carrying ``APPROVE_FOR_REVIEW`` for one objective, with nothing
-- recording which of them the owner actually wanted.
--
-- A route-level check would be advisory. It cannot see a caller that reaches the
-- adapter through a different path, and it cannot see two concurrent requests
-- that both read "none unresolved" before either inserts. The invariant is a
-- property of the row, so it is enforced where the row is written.
--
-- What "unresolved" means
-- -----------------------
-- No decision has been recorded yet:
--
--   GENERATED, STRUCTURALLY_VALID, VALIDATED, UNDER_REVIEW
--
-- ``VALIDATED`` belongs on this side. It records that the candidate passed the
-- structural, semantic and provenance checks; it does not record that anyone
-- accepted it. ``APPROVED``, ``REJECTED``, ``ABSTAINED``, ``INVALID`` and
-- ``SUPERSEDED`` are decisions, and each frees the objective for another
-- attempt — which is how the five-attempt budget is meant to be spent.
--
-- Why the index is partial on the identity, not on a flag
-- -------------------------------------------------------
-- The cap applies to additional objectives only. The owner's reconciliation
-- clause is explicit that "seven historical O1 candidates do not establish a
-- violation of the additional-objective cardinality policy", and O1 holds seven
-- unresolved candidates at revision 19 in this database. Scoping by
-- ``objective_id LIKE 'proposal:%'`` uses the identity space itself, so a fixed
-- registry code cannot be capped by accident and no caller's flag can widen or
-- narrow the rule. (The same argument is why
-- ``m2_qg_active_question_one_live`` keys on ``objective_id`` and not on kind.)
--
-- Why the revision is part of the key
-- -----------------------------------
-- The owner's clause says two candidates are not a violation "unless both remain
-- unresolved *and applicable*". A candidate left unresolved at an older revision
-- is a real historical record, but the review route refuses a stale candidate,
-- so it can no longer be decided. Keying on the revision lets the objective
-- proceed at the current revision while the older candidate stays on the record.
--
-- Measured before applying (read-only, authoritative 5544):
--   candidate_state counts: VALIDATED 10, ABSTAINED 1
--   collisions under this predicate, excluding fixed objectives: 0
--   (the only collisions are O1 at revision 19: 4 and 2, both excluded by the
--    identity predicate)
--
-- Rollback: 20261128_02_qg_candidate_one_unresolved_rollback.sql
--
-- This migration grants no authority, admits nothing and approves nothing. It
-- constrains how many undecided questions one objective may hold.

BEGIN;

-- The constraint the index enforces, stated once so a reader does not have to
-- reconstruct it from the WHERE clause.
CREATE UNIQUE INDEX IF NOT EXISTS m2_qg_candidates_one_unresolved_additional
    ON public.m2_qg_candidates (
        assessment_id, objective_id, confirmation_id, assessment_revision)
 WHERE objective_id LIKE 'proposal:%'
   AND candidate_state IN ('GENERATED', 'STRUCTURALLY_VALID', 'VALIDATED',
                           'UNDER_REVIEW');

COMMENT ON INDEX public.m2_qg_candidates_one_unresolved_additional IS
'CP-M2-REV-GEN-23: one unresolved Direct-QG candidate per additional research '
'objective at one confirmation and revision. Additional objectives are '
'identified by the proposal:<uuid> identity space, so the six fixed registry '
'objectives are structurally exempt. Decisions (APPROVED/REJECTED/ABSTAINED/'
'INVALID/SUPERSEDED) leave the index and free the objective for another '
'attempt.';

-- A reader that finds this index refusing an insert needs to know the rule is
-- deliberate, not a stray constraint. Fail the migration if the predicate it
-- claims to enforce is not the one the module uses.
DO $$
DECLARE
    v_def text;
BEGIN
    SELECT indexdef INTO v_def
      FROM pg_indexes
     WHERE schemaname = 'public'
       AND indexname = 'm2_qg_candidates_one_unresolved_additional';
    IF v_def IS NULL THEN
        RAISE EXCEPTION 'index m2_qg_candidates_one_unresolved_additional was not created';
    END IF;
    IF position('VALIDATED' IN v_def) = 0 OR position('UNDER_REVIEW' IN v_def) = 0
       OR position('proposal:' IN v_def) = 0 THEN
        RAISE EXCEPTION 'index predicate does not match the module rule: %', v_def;
    END IF;
END
$$;

COMMIT;
