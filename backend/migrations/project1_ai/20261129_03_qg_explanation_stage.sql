-- REVIEW CANDIDATE, EXPLICIT OPERATOR EXECUTION ONLY. Never run at startup.
-- Requires a reviewed target and receipt, e.g.
--   SET project1.migration_target='project1_pg18_migrated_tests';
--   SET project1.migration_receipt='<actual reviewed change record>';
--
-- PHASE 5: register QG_EXPLANATION as a fifth execution stage.
--
-- The candidate ledger's CHECK admits BDJ, QJ, QG and EXPLANATION (migration
-- 20261122_01). A QG-explanation attempt is therefore refused by the database even
-- once the application's allow-list admits it, which is why G7 in the pilot
-- preflight is BLOCKED and why the two halves have to move together: changing only
-- the Python set moves the refusal from MODEL_STAGE_UNREGISTERED to an
-- IntegrityError raised after the attempt row has been composed.
--
-- What it does NOT do:
--   * it does not grant any disclosure authority. A stage existing in a ledger is
--     not permission to call a provider, and this migration creates no purpose,
--     no authorization and no budget line;
--   * it does not add QG_EXPLANATION to the application's allow-list. That is a
--     separate, reviewable code change, and
--     ``test_ledger_stage_registration`` asserts the two agree;
--   * it does not touch any existing row. The constraint is replaced in place and
--     every prior attempt keeps its stage value;
--   * it does not widen any other CHECK, index or policy on the table.
--
-- The constraint is located by its definition rather than by name, because the
-- original CHECK was declared inline and PostgreSQL generated its name. Matching
-- on the name alone would silently skip a database whose constraint was renamed.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '60s';
DO $$
DECLARE
  target_db text := current_database();
  has_stage_check boolean;
BEGIN
  IF target_db NOT IN ('Dss', 'project1_workflow_tests', 'project1_disposable_app',
                       'cp08_qg_retry_tests', 'project1_pg18_migrated_tests',
                       'project1_pg18_v10_proof', 'project1_pg18_stage_proof')
     OR current_setting('project1.migration_target', true) IS DISTINCT FROM target_db
     OR coalesce(current_setting('project1.migration_receipt', true), '') = '' THEN
    RAISE EXCEPTION 'Explicit reviewed database identity and receipt required';
  END IF;
  IF to_regclass('project1_ai.attempts') IS NULL THEN
    RAISE EXCEPTION 'project1_ai.attempts missing: apply 20261111_01 first';
  END IF;
  -- Already applied? Then this is a re-run, not a fresh migration.
  IF EXISTS (
    SELECT 1 FROM project1_ai.schema_versions
    WHERE version = '20261129_03_qg_explanation_stage'
  ) THEN
    RAISE EXCEPTION '20261129_03_qg_explanation_stage already applied; reconcile before re-running';
  END IF;
  SELECT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'project1_ai.attempts'::regclass
      AND contype = 'c'
      -- PostgreSQL 18 normalises an inline IN list to `stage = ANY(ARRAY[...])`.
      -- Match the semantic tokens, not one textual spelling of the CHECK.
      AND pg_get_constraintdef(oid) LIKE '%stage%'
      AND pg_get_constraintdef(oid) LIKE '%BDJ%'
      AND pg_get_constraintdef(oid) LIKE '%QG%'
  ) INTO has_stage_check;
  IF NOT has_stage_check THEN
    RAISE EXCEPTION 'attempts stage CHECK not found in the expected shape: reconcile version before migrating';
  END IF;
END $$;

-- Drop by definition, not by name: the original CHECK was inline and unnamed in
-- the migration source, so its generated name is not guaranteed.
DO $$
DECLARE
  c record;
BEGIN
  FOR c IN
    SELECT conname FROM pg_constraint
    WHERE conrelid = 'project1_ai.attempts'::regclass
      AND contype = 'c'
      -- PostgreSQL 18 normalises an inline IN list to `stage = ANY(ARRAY[...])`.
      -- Match the semantic tokens, not one textual spelling of the CHECK.
      AND pg_get_constraintdef(oid) LIKE '%stage%'
      AND pg_get_constraintdef(oid) LIKE '%BDJ%'
      AND pg_get_constraintdef(oid) LIKE '%QG%'
  LOOP
    EXECUTE format('ALTER TABLE project1_ai.attempts DROP CONSTRAINT %I', c.conname);
  END LOOP;
END $$;

ALTER TABLE project1_ai.attempts
  ADD CONSTRAINT attempts_stage_check
  CHECK (stage IN ('BDJ', 'QJ', 'QG', 'EXPLANATION', 'QG_EXPLANATION'));

INSERT INTO project1_ai.schema_versions(version, receipt)
VALUES ('20261129_03_qg_explanation_stage', current_setting('project1.migration_receipt'));

COMMIT;
