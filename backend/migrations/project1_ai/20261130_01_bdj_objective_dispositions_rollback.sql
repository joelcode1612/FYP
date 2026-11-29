-- Rollback for 20261130_01_bdj_objective_dispositions.sql
--
-- Drops the disposition table only. No existing table, row or grant is touched
-- by the forward migration. The route's writer feature-detects this table and
-- reports ``recorded: false`` when it is absent, so generation continues
-- unchanged after a rollback.
BEGIN;

DROP TRIGGER IF EXISTS immutable_history ON project1_ai.bdj_objective_dispositions;
DROP TABLE IF EXISTS project1_ai.bdj_objective_dispositions;

COMMIT;
