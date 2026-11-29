-- Rollback for 20261129_02_bdj_validation_diagnostics.sql
--
-- Drops the diagnostics table and nothing else. No other table, column, grant or
-- policy is touched, because the migration created nothing else.
--
-- The table holds no authority: it is a read-only explanation of a refusal that
-- already happened. Dropping it cannot make a rejected evaluation acceptable and
-- cannot make an accepted one rejected, so rollback is safe with respect to every
-- gate. What is lost is the operator's ability to diagnose *future* rejections --
-- which is the whole point of the migration, so rolling back re-opens CP-INT-01a.
--
-- Idempotent: IF EXISTS throughout.

BEGIN;

DROP POLICY IF EXISTS owner_scope          ON project1_ai.bdj_validation_diagnostics;
DROP POLICY IF EXISTS technical_audit_read ON project1_ai.bdj_validation_diagnostics;

DROP TABLE IF EXISTS project1_ai.bdj_validation_diagnostics;

COMMIT;
