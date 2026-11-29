-- =====================================================================
-- 20261126_01 — let a release bind Section B questions (DD-029)
--
-- Why this migration exists
--   ``20261115_04_runtime_from_source_bank.sql`` created
--   ``cq_question_assignments`` when the only questionnaire was the 13-item
--   governed core, and constrained the column accordingly:
--
--       question_id varchar(3) CHECK (question_id ~ '^Q(0[1-9]|1[0-3])$')
--
--   That was true then. It is not true now. ``20261125_07`` gave the publisher
--   the Section B inputs, and ``questionnaire_composition`` now emits an
--   approved additional question into the manifest with the **candidate UUID**
--   as its question id (the same id the manifest already lists in
--   ``authorized_question_ids``). Publishing such a release fails on the first
--   assignment insert:
--
--       StringDataRightTruncation: value too long for type character varying(3)
--
--   So a release could be composed and previewed with Section B, and could
--   never be published with it. That is DD-029, recorded HIGH and deferred.
--
-- What this changes, and what it deliberately does not
--   DD-029's proposed remedy is a larger additive question-class/slot extension
--   owned by the CQ migration workstream. This migration is the narrower change
--   that unblocks binding *today*, and it is chosen to be compatible with that
--   extension rather than to pre-empt it: it adds no column and no table, and
--   changes no policy, grant or principal.
--
--   The check is **narrowed, not removed**. It still admits exactly the frozen
--   core ids, and now also admits a lowercase canonical UUID — the only shape a
--   Section B question id can take. Anything else is still refused by the
--   database, so a typo or a slug cannot reach an assignment row.
--
--   The runtime already expects this. ``domain/cq_runtime.py`` states that a
--   fixed-core question is gated by the frozen map while "a Section B question
--   has no entry there, so it carries its own token", and requires only that the
--   id appear in ``authorized_question_ids``. Nothing in the runtime, the
--   builder or the manifest assumed three characters.
--
-- What is not touched
--   ``slot_id`` is already varchar(100) and carries the question id, so no slot
--   change is needed. No row is rewritten: existing assignments are all Q01–Q13
--   and satisfy both the old and the new check.
--
-- Explicit operator execution only. Never run at startup.
-- =====================================================================
BEGIN;
SET LOCAL lock_timeout = '5s';

DO $$ BEGIN
  IF current_setting('project1.cq_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.cq_migration_receipt', true), '') IS NULL
     OR coalesce(current_setting('project1.cq_migration_sha256', true), '') !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'Explicit target, receipt and hash required';
  END IF;
END $$;

-- 1. Width: a canonical UUID is 36 characters; 64 leaves room for the question
--    class/slot extension DD-029 proposes without another ALTER.
ALTER TABLE public.cq_question_assignments
  ALTER COLUMN question_id TYPE varchar(64);

-- 2. Shape: frozen core ids, or a canonical lowercase UUID. Nothing else.
ALTER TABLE public.cq_question_assignments
  DROP CONSTRAINT cq_question_assignments_question_id_check;

ALTER TABLE public.cq_question_assignments
  ADD CONSTRAINT cq_question_assignments_question_id_check CHECK (
    question_id ~ '^Q(0[1-9]|1[0-3])$'
    OR question_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
  );

COMMENT ON COLUMN public.cq_question_assignments.question_id IS
  'Frozen core id (Q01..Q13) or the candidate UUID of an approved Section B '
  'question. Widened from varchar(3) by 20261126_01 for DD-029; the check still '
  'admits only those two shapes.';

COMMIT;
