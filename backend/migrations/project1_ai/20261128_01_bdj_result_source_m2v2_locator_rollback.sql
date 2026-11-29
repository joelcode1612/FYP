-- Rollback for 20261128_01_bdj_result_source_m2v2_locator.sql.
--
-- Restores the M2V1-only pointer. This is only safe while no row carries an
-- `M2V2-*` locator; the guard below refuses instead of failing halfway, because
-- a half-applied rollback leaves the table with no pointer constraint at all.
BEGIN;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM project1_ai.bdj_result_sources
     WHERE locator LIKE 'M2V2-%') THEN
    RAISE EXCEPTION
      'cannot roll back: bdj_result_sources holds M2V2 locators (%)',
      (SELECT count(*) FROM project1_ai.bdj_result_sources
        WHERE locator LIKE 'M2V2-%');
  END IF;
END $$;

ALTER TABLE project1_ai.bdj_result_sources
  DROP CONSTRAINT IF EXISTS bdj_result_sources_locator_pointer_check;

ALTER TABLE project1_ai.bdj_result_sources
  ADD CONSTRAINT bdj_result_sources_locator_pointer_check
  CHECK (locator IS NULL OR locator ~
    '^(?:M2-(?:[0-9]{2}|O-0[12])|M2V1-(?:0[1-9]|1[01]))(@[^[:space:]]{1,128})?$');

COMMIT;
