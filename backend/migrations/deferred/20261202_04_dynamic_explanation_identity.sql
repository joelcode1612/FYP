-- REVIEW ONLY. Requires explicit owner authorization before application.
-- Preserve existing <=16-character identities and add exact canonical v7 UUIDs.
-- No rows rewritten; no new privileges, report authority or cloud permission.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='15s';
ALTER TABLE project1_ai.explanation_results
 DROP CONSTRAINT explanation_results_question_id_check;
ALTER TABLE project1_ai.explanation_results
 ADD CONSTRAINT explanation_results_question_id_check CHECK (
  question_id IS NULL OR
  (length(question_id) BETWEEN 1 AND 16 AND lower(question_id) NOT LIKE 'v7:%') OR
  question_id ~ '^v7:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
 ) NOT VALID;
ALTER TABLE project1_ai.explanation_results
 VALIDATE CONSTRAINT explanation_results_question_id_check;
COMMIT;
