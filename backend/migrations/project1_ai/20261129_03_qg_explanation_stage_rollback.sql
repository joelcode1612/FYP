-- REVIEW CANDIDATE, EXPLICIT OPERATOR EXECUTION ONLY. Never run at startup.
-- Requires the same reviewed target and receipt as the forward migration.
--
-- Rollback for 20261129_03_qg_explanation_stage: restore the four-value CHECK.
--
-- Refuses rather than loses data: if any attempt row already carries the stage
-- this migration added, narrowing the CHECK would either fail on those rows or
-- require deleting them. Deleting an attempt record would make the ledger a
-- counter that can be zeroed, which is the property ``budget.py`` exists to
-- protect. So the rollback stops and reports how many rows block it.
BEGIN;
SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '60s';
DO $$
DECLARE
  target_db text := current_database();
  blocking integer;
  c record;
BEGIN
  IF current_setting('project1.migration_target', true) IS DISTINCT FROM target_db
     OR coalesce(current_setting('project1.migration_receipt', true), '') = '' THEN
    RAISE EXCEPTION 'Explicit reviewed database identity and receipt required';
  END IF;
  IF to_regclass('project1_ai.attempts') IS NULL THEN
    RAISE EXCEPTION 'project1_ai.attempts missing';
  END IF;
  SELECT count(*) INTO blocking
    FROM project1_ai.attempts WHERE stage = 'QG_EXPLANATION';
  IF blocking > 0 THEN
    RAISE EXCEPTION
      'Refusing to narrow the stage CHECK: % attempt row(s) carry QG_EXPLANATION. '
      'Those records are history, not state to be deleted.', blocking;
  END IF;
  FOR c IN
    SELECT conname FROM pg_constraint
    WHERE conrelid = 'project1_ai.attempts'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) LIKE '%stage%'
      AND pg_get_constraintdef(oid) LIKE '%BDJ%'
      AND pg_get_constraintdef(oid) LIKE '%QG%'
  LOOP
    EXECUTE format('ALTER TABLE project1_ai.attempts DROP CONSTRAINT %I', c.conname);
  END LOOP;
END $$;

ALTER TABLE project1_ai.attempts
  ADD CONSTRAINT attempts_stage_check
  CHECK (stage IN ('BDJ', 'QJ', 'QG', 'EXPLANATION'));

DELETE FROM project1_ai.schema_versions
 WHERE version = '20261129_03_qg_explanation_stage';

COMMIT;
