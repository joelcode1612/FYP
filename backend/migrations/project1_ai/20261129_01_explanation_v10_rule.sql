-- V10: explanation_result_validations rejects the tenth rule.
--
-- `explanation_result_validations_rule_id_check` was written when the explanation
-- engine had nine rules:
--
--   rule_id IN ('V01','V02','V03','V04','V05','V06','V07','V08','V09')
--
-- V10 (`EXPLANATION_SUBSTANTIVE_CLAIM_WITHOUT_EVIDENCE`) was added because V04
-- refuses a closed list of six literal phrases, and the sentence
--
--   "Customers prefer the oat milk option over soy."
--
-- is none of them. It invents no number, so V02 passes; it uses no banned phrase,
-- so V04 passes; it cites no claim id, so V05 has nothing to check. It was
-- accepted. Nothing in the record says any customer prefers anything, so it is a
-- limitation that reads as a conclusion -- which is worse than no explanation.
--
-- With V10 in `VALIDATION_RULES`, the store writes one row per rule, and every
-- persist of a valid result failed this check with
-- `EXPLANATION_PERSISTENCE_FAILED`. The engine was correct and the table refused
-- to record that it had been.
--
-- Evidence (read-only, live PG18 on 5544, 2026-11-29):
--   SELECT count(*) FROM project1_ai.explanation_result_validations
--    WHERE rule_id = 'V10';                                  -- 0, and cannot be > 0
--   SELECT pg_get_constraintdef(oid)
--     FROM pg_constraint
--    WHERE conname = 'explanation_result_validations_rule_id_check';
--      -- CHECK ((rule_id = ANY (ARRAY['V01',...,'V09'])))
--
-- The fix adds exactly one value to the same closed set. The primary key
-- (result_id, rule_id), the `code`/`detail` length bounds and the "fixed
-- catalogue, never interpolated content" intent all stay unchanged.
--
-- Idempotent: the constraint is dropped by name and re-added, so re-running is a
-- no-op. No row is rewritten, and no existing V01-V09 row changes meaning.
BEGIN;

ALTER TABLE project1_ai.explanation_result_validations
  DROP CONSTRAINT IF EXISTS explanation_result_validations_rule_id_check;

ALTER TABLE project1_ai.explanation_result_validations
  ADD CONSTRAINT explanation_result_validations_rule_id_check
  CHECK (rule_id IN ('V01','V02','V03','V04','V05','V06','V07','V08','V09','V10'));

COMMENT ON CONSTRAINT explanation_result_validations_rule_id_check
  ON project1_ai.explanation_result_validations IS
  'The ten V-rules. V10 is negation-aware and refuses an asserted preference '
  'claim when no authorized claim is cited; V04 keeps its literal list unchanged.';

COMMIT;
