-- Rollback for 20261130_01_bdj_objective_dispositions.sql
--
-- Drops the disposition table only. No existing table, row or grant is touched
<<<<<<< Updated upstream
-- by the forward migration. The route's writer feature-detects this table and
-- reports ``recorded: false`` when it is absent, so generation continues
-- unchanged after a rollback.
=======
-- by the forward migration, so nothing else needs reversing. The route's writer
-- feature-detects this table and returns ``recorded: false`` when it is absent,
-- so generation continues unchanged after a rollback.
>>>>>>> Stashed changes
BEGIN;

DROP TRIGGER IF EXISTS immutable_history ON project1_ai.bdj_objective_dispositions;
DROP TABLE IF EXISTS project1_ai.bdj_objective_dispositions;

COMMIT;
