-- =====================================================================
-- 20261209_01 (down) — remove the pre-publication respondent target
--
-- Dropping this table loses only the target that had not yet been carried into
-- a campaign. A published campaign's target lives in cq_collection_state and is
-- untouched. Explicit operator execution only.
-- =====================================================================
BEGIN;
SET LOCAL lock_timeout = '5s';

DO $$ BEGIN
  IF current_setting('project1.cq_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.cq_migration_receipt', true), '') IS NULL THEN
    RAISE EXCEPTION 'Explicit target and receipt required';
  END IF;
  IF to_regclass('public.cq_publication_targets') IS NULL THEN
    RAISE EXCEPTION 'cq_publication_targets does not exist';
  END IF;
END $$;

DROP TABLE public.cq_publication_targets;

DELETE FROM cq_schema_migrations WHERE version = '20261209_01';

COMMIT;
