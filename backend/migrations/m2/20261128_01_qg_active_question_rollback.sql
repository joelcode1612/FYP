-- Rollback for 20261128_01_qg_active_question.sql
--
-- Removes exactly what the forward migration created, in dependency order, and
-- nothing else. It does not touch public.m2_qg_candidates,
-- public.m2_qg_candidate_reviews, public.m2_review_question_versions,
-- public.m2_candidate_owner_reviews or any other existing object.
--
-- Any selection rows written between the forward migration and this rollback are
-- destroyed with the table. That is the point of a rollback, and it is why it is
-- explicit operator execution only: export
-- ``public.m2_qg_active_question`` first if those rows are evidence.
--
-- Explicit operator execution only. Never run at application startup.

BEGIN;
SET LOCAL lock_timeout = '5s';

DO $guard$
BEGIN
  IF current_setting('project1.m2_bcb_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.m2_bcb_migration_receipt', true), '') IS NULL THEN
    RAISE EXCEPTION 'Explicit target and migration receipt required';
  END IF;

  IF current_database() IN ('Dss', 'Final_Location_Analysis') THEN
    RAISE EXCEPTION 'Refusing to roll back on protected database %', current_database();
  END IF;
END
$guard$;

DROP VIEW IF EXISTS public.m2_qg_active_question_current;

DROP TRIGGER IF EXISTS m2_qg_active_question_append_only ON public.m2_qg_active_question;
DROP TRIGGER IF EXISTS m2_qg_active_question_one_live ON public.m2_qg_active_question;

DROP FUNCTION IF EXISTS public.m2_qg_active_question_one_live();

DROP TABLE IF EXISTS public.m2_qg_active_question;

COMMIT;
