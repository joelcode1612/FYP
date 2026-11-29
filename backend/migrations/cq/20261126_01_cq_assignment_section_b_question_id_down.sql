-- =====================================================================
-- 20261126_01 (down) — restore the fixed-core-only constraint
--
-- This is only safe while no Section B assignment exists. A UUID question id
-- cannot fit varchar(3), so narrowing the column would silently truncate or
-- fail on those rows; the guard below refuses instead of guessing.
--
-- A release that already carries Section B keeps its manifest — that is the
-- record of what was released — but its assignment rows must be removed before
-- this down migration can run. Deleting them is an operator decision, not
-- something this file does on its own.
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

DO $$
DECLARE
  section_b_rows bigint;
BEGIN
  SELECT count(*) INTO section_b_rows
    FROM public.cq_question_assignments
   WHERE question_id !~ '^Q(0[1-9]|1[0-3])$';
  IF section_b_rows > 0 THEN
    RAISE EXCEPTION
      'Refusing to narrow: % assignment row(s) carry a Section B question id. '
      'Remove the release that owns them first.', section_b_rows;
  END IF;
END $$;

ALTER TABLE public.cq_question_assignments
  DROP CONSTRAINT cq_question_assignments_question_id_check;

ALTER TABLE public.cq_question_assignments
  ALTER COLUMN question_id TYPE varchar(3);

ALTER TABLE public.cq_question_assignments
  ADD CONSTRAINT cq_question_assignments_question_id_check CHECK (
    question_id ~ '^Q(0[1-9]|1[0-3])$'
  );

COMMENT ON COLUMN public.cq_question_assignments.question_id IS NULL;

COMMIT;
