-- Rollback for 20261129_01_qg_dispatch_outcome.sql.
--
-- Status: PROPOSED, paired with the forward migration.
--
-- This rollback DESTROYS every application-outcome record written since the
-- forward migration, because the table is append-only and cannot be archived
-- row by row through normal means. Take a full copy before running it:
--
--   CREATE TABLE project1_ai.qg_dispatch_outcomes_pre_drop AS
--     SELECT * FROM project1_ai.qg_dispatch_outcomes;
--
-- The application tolerates the table's absence: the writer probes for it and
-- falls back to the structured log line, so no code path depends on the schema
-- remaining widened.

DROP TABLE IF EXISTS project1_ai.qg_dispatch_outcomes;
