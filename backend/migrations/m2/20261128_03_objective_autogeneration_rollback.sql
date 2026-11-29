-- Rollback for 20261128_03_objective_autogeneration.sql
--
-- Dropping this table re-enables a second automatic generation pass per
-- assessment. Nothing else depends on it: no foreign key points at it, no code
-- reads it for manual eligibility, and the Generate control does not consult it.
-- Dropping it therefore restores the exact behaviour that existed before the
-- migration -- an automatic pass with no lifecycle ceiling -- and leaves every
-- proposal, decision and answer row untouched.

BEGIN;

DROP POLICY IF EXISTS owner_scope ON project1_ai.m2_objective_autogeneration;
DROP POLICY IF EXISTS technical_audit_read ON project1_ai.m2_objective_autogeneration;

DROP TABLE IF EXISTS project1_ai.m2_objective_autogeneration;

-- The earlier revision of this migration created the table in public; remove it
-- too so a rollback leaves no trace of either location.
DROP TABLE IF EXISTS public.m2_objective_autogeneration;

COMMIT;
