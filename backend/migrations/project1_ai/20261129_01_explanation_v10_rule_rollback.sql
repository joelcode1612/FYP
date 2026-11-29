-- Rollback for 20261129_01_explanation_v10_rule.sql.
--
-- Restores the nine-value CHECK. This fails if any V10 row exists, which is
-- deliberate: silently deleting the evidence that V10 ran would leave an audit
-- trail claiming nine rules were the whole set when ten had been evaluated. An
-- operator who really wants the old shape must remove those rows explicitly
-- first, and that act is then visible in the history.
--
-- Idempotent: dropping and re-adding by name makes a second run a no-op.
BEGIN;

DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM project1_ai.explanation_result_validations
              WHERE rule_id = 'V10') THEN
    RAISE EXCEPTION 'V10 rows exist; delete them explicitly before rolling back';
  END IF;
END $$;

ALTER TABLE project1_ai.explanation_result_validations
  DROP CONSTRAINT IF EXISTS explanation_result_validations_rule_id_check;

ALTER TABLE project1_ai.explanation_result_validations
  ADD CONSTRAINT explanation_result_validations_rule_id_check
  CHECK (rule_id IN ('V01','V02','V03','V04','V05','V06','V07','V08','V09'));

COMMIT;
