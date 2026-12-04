-- REVIEW ONLY: rollback must be separately authorized; never delete new rows.
-- Refuses when any persisted dynamic identity cannot satisfy the old bound.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM project1_ai.explanation_results
           WHERE question_id IS NOT NULL AND length(question_id) NOT BETWEEN 1 AND 16)
 THEN RAISE EXCEPTION 'Rollback refused: dynamic identities exist; preserve all rows'; END IF;
END $$;
ALTER TABLE project1_ai.explanation_results
 DROP CONSTRAINT explanation_results_question_id_check;
ALTER TABLE project1_ai.explanation_results
 ADD CONSTRAINT explanation_results_question_id_check
 CHECK(question_id IS NULL OR length(question_id) BETWEEN 1 AND 16) NOT VALID;
ALTER TABLE project1_ai.explanation_results
 VALIDATE CONSTRAINT explanation_results_question_id_check;
COMMIT;
