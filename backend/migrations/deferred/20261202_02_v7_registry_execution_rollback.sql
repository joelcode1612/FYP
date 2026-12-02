-- Recovery only, never run automatically. Rollback before any new execution
-- record exists; after records exist, retain history and disable V7 generation
-- instead. No CASCADE, deletion, reset of spent consent, or response changes.
BEGIN;
SET LOCAL lock_timeout='5s';
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM public.m2_qg_v7_execution_consents)
    OR EXISTS (SELECT 1 FROM public.m2_qg_authorizations WHERE v7_consent_id IS NOT NULL) THEN
  RAISE EXCEPTION 'Registry execution history exists: retain schema and disable dispatch; destructive rollback refused';
 END IF;
END $$;
DROP TRIGGER v7_authority_guard ON public.m2_qg_authorizations;
DROP FUNCTION public.m2_qg_v7_authority_guard();
ALTER TABLE public.m2_qg_authorizations DROP CONSTRAINT m2_qg_authorizations_authority_present;
ALTER TABLE public.m2_qg_authorizations DROP COLUMN v7_consent_id;
ALTER TABLE public.m2_qg_authorizations ADD CONSTRAINT m2_qg_authorizations_authority_present
 CHECK(objective_admission_id IS NOT NULL OR objective_decision_id IS NOT NULL);
DROP TABLE public.m2_qg_v7_execution_consents;
DROP FUNCTION public.m2_qg_v7_execution_consent_guard();
COMMIT;
