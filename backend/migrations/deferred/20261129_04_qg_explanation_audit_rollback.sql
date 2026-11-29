-- Rollback for 20261129_04_qg_explanation_audit.sql
--
-- Companion to the audit migration. One transaction, reverse dependency order,
-- every object dropped with IF EXISTS so it is safe to run twice.
--
-- This destroys the audit record. It exists for the case where the migration is
-- applied to the wrong database, or applied and then withdrawn before any row
-- is written. Once rows exist, the append-only triggers are the only protection
-- against silent loss, so capture a copy before running this:
--
--   pg_dump --data-only --table=project1_ai.qg_explanation_audit \
--           --table=project1_ai.qg_explanation_audit_events <db> > audit_backup.sql
--
-- and confirm the row count is zero if the intent is a clean withdrawal:
--
--   SELECT count(*) FROM project1_ai.qg_explanation_audit;
--   SELECT count(*) FROM project1_ai.qg_explanation_audit_events;

BEGIN;

SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- The view first: it depends on both tables.
DROP VIEW IF EXISTS project1_ai.qg_explanation_view_state;

-- Triggers die with their tables, but drop them explicitly so a partially
-- applied state is also cleaned up.
DROP TRIGGER IF EXISTS qg_explanation_event_append_only
    ON project1_ai.qg_explanation_audit_events;
DROP TRIGGER IF EXISTS qg_explanation_audit_append_only
    ON project1_ai.qg_explanation_audit;

-- Events before the parent: events reference audit_id.
DROP TABLE IF EXISTS project1_ai.qg_explanation_audit_events;
DROP TABLE IF EXISTS project1_ai.qg_explanation_audit;

-- The trigger function is shared by both tables, so it goes last.
DROP FUNCTION IF EXISTS project1_ai.deny_mutation_qg_explanation();

COMMIT;

-- VERIFY AFTER ROLLBACK (all four must be empty):
--
--   SELECT c.relname FROM pg_class c
--     JOIN pg_namespace n ON n.oid = c.relnamespace
--    WHERE n.nspname = 'project1_ai'
--      AND c.relname LIKE 'qg_explanation%';
--
--   SELECT p.proname FROM pg_proc p
--     JOIN pg_namespace n ON n.oid = p.pronamespace
--    WHERE n.nspname = 'project1_ai'
--      AND p.proname = 'deny_mutation_qg_explanation';
