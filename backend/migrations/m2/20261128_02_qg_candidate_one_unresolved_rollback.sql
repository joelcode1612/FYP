-- Rollback for 20261128_02_qg_candidate_one_unresolved.sql
--
-- Drops the partial unique index that enforces "one unresolved Direct-QG
-- candidate per additional research objective at one confirmation and revision".
--
-- This removes a *constraint*, never data. No candidate row, decision, review or
-- selection is touched, and the append-only triggers are unaffected. After the
-- rollback the route-level check in ``qg_candidate_live._cardinality_gate`` is
-- still in place, so the rule remains enforced for every request that passes
-- through a route — what is lost is the guarantee that a code path skipping the
-- route (or two concurrent requests) cannot break it.
--
-- Re-apply with 20261128_02_qg_candidate_one_unresolved.sql. Re-applying requires
-- the same precondition the original apply required: no additional objective may
-- hold two unresolved candidates at the same confirmation and revision.

BEGIN;

DROP INDEX IF EXISTS public.m2_qg_candidates_one_unresolved_additional;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_indexes
                WHERE schemaname = 'public'
                  AND indexname = 'm2_qg_candidates_one_unresolved_additional') THEN
        RAISE EXCEPTION 'index m2_qg_candidates_one_unresolved_additional still exists';
    END IF;
END
$$;

COMMIT;
