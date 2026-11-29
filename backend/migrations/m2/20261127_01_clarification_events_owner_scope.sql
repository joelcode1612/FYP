-- H10 correction: owner-scoped RLS for public.m2_clarification_events.
--
-- WHY THIS EXISTS
-- ---------------
-- Measured 2026-11-27 on project1_workflow_tests@5433 -- the database that
-- backend/tests/conftest.py is allowed to target:
--
--     pg_class.relrowsecurity            = false
--     pg_policy rows for this table      = 0
--
-- while every sibling M2 table that carries an assessment_id
-- (m2_bdj_findings, m2_confirmation_snapshots, m2_review_events, ...) has RLS
-- enabled and an owner_scope policy keyed on public.project1_actor(). With RLS
-- off and SELECT/INSERT/UPDATE granted to sitewise_e2e and p1_m2_runtime, any
-- holder of those grants reads and writes every owner's clarification events.
--
-- On project1_pg18_migrated_tests@5544 the same table already has RLS enabled
-- and an owner_scope policy in the older inherited form
-- (assessment_id IN (SELECT id FROM m2_assessments)). This migration makes both
-- clusters use the explicit form the sibling tables use. It is idempotent, so
-- applying it to 5544 reconciles rather than conflicts.
--
-- WHAT THIS IS NOT
-- ----------------
--   * No grant is invented or widened. Both clusters already grant
--     SELECT/INSERT/UPDATE to p1_m2_runtime and SELECT/INSERT/UPDATE/DELETE to
--     sitewise_e2e; only the row-visibility predicate changes here.
--   * No data is rewritten, no column is added, no table is recreated.
--   * No FORCE ROW LEVEL SECURITY. The table owner is postgres, and no runtime
--     principal is the owner or BYPASSRLS (measured), so FORCE is not needed to
--     make the policy effective; adding it would diverge from every sibling.
--   * No composite foreign key is added. 5544 already pins
--     (assessment_id, actor_user_id) -> m2_assessments(id, owner_user_id);
--     5433 does not. That divergence is recorded in the H10 note as a separate
--     hardening item, because adding an FK is not the "minimum owner-scoped"
--     correction and would reject any pre-existing inconsistent row.
--
-- APPLY (explicit operator execution only; NOT applied by this change):
--   SET project1.m2_bcb_migration_target = 'project1_workflow_tests';
--   SET project1.m2_bcb_migration_receipt = '<reviewed change record>';
--   \i backend/migrations/m2/20261127_01_clarification_events_owner_scope.sql
--
-- STATUS: PROPOSED. NOT APPLIED.

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $guard$
BEGIN
  -- Same target/receipt guard as the sibling m2/ migrations
  -- (20261121_03_finding_reviews.sql, 20261122_07_workflow_view_read_scope_compat.sql).
  IF current_setting('project1.m2_bcb_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.m2_bcb_migration_receipt', true), '') IS NULL THEN
    RAISE EXCEPTION 'Explicit target and migration receipt required';
  END IF;

  IF current_database() IN ('Dss', 'Final_Location_Analysis') THEN
    RAISE EXCEPTION 'Refusing to change RLS on protected database %', current_database();
  END IF;

  IF to_regclass('public.m2_clarification_events') IS NULL
     OR to_regclass('public.m2_assessments') IS NULL THEN
    RAISE EXCEPTION 'm2_clarification_events and m2_assessments are required';
  END IF;

  IF to_regprocedure('public.project1_actor()') IS NULL THEN
    RAISE EXCEPTION 'public.project1_actor() is required before owner-scoped RLS';
  END IF;
END
$guard$;

ALTER TABLE public.m2_clarification_events ENABLE ROW LEVEL SECURITY;

-- The explicit EXISTS form matches the sibling tables created by
-- migrations/pg18/20261123_02_p1_m2_runtime.sql. Naming project1_actor() here
-- means the predicate does not depend on the reader remembering that a bare
-- subquery over m2_assessments is itself RLS-filtered.
DROP POLICY IF EXISTS owner_scope ON public.m2_clarification_events;
CREATE POLICY owner_scope ON public.m2_clarification_events
  USING (EXISTS (SELECT 1 FROM public.m2_assessments a
                  WHERE a.id = m2_clarification_events.assessment_id
                    AND a.owner_user_id = public.project1_actor()))
  WITH CHECK (EXISTS (SELECT 1 FROM public.m2_assessments a
                  WHERE a.id = m2_clarification_events.assessment_id
                    AND a.owner_user_id = public.project1_actor()));

-- Post-condition: "a policy exists somewhere" is not the claim. The claim is
-- that this table is protected and the policy names the acting owner.
DO $verify$
DECLARE v_rls boolean; v_qual text;
BEGIN
  SELECT c.relrowsecurity, pg_get_expr(p.polqual, p.polrelid)
    INTO v_rls, v_qual
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    LEFT JOIN pg_policy p ON p.polrelid = c.oid AND p.polname = 'owner_scope'
   WHERE n.nspname = 'public' AND c.relname = 'm2_clarification_events';

  IF v_rls IS NOT TRUE THEN
    RAISE EXCEPTION 'm2_clarification_events still has RLS disabled';
  END IF;
  IF v_qual IS NULL OR v_qual NOT LIKE '%project1_actor()%' THEN
    RAISE EXCEPTION 'owner_scope policy does not name project1_actor(): %',
      coalesce(v_qual, '<missing>');
  END IF;
END
$verify$;

COMMIT;
