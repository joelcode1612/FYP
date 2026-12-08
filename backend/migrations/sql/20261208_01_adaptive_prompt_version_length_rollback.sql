-- Rollback for 20261208_01_adaptive_prompt_version_length.sql.
-- Refuses to truncate any stored prompt_version longer than varchar(64).
-- DO NOT APPLY unless the owner explicitly requests rollback.

BEGIN;

DO $$
DECLARE
    too_long integer := 0;
BEGIN
    SELECT GREATEST(
        (SELECT count(*) FROM public.m2_qg_authorizations WHERE length(prompt_version) > 64),
        (SELECT count(*) FROM public.m2_qg_candidates WHERE length(prompt_version) > 64),
        (SELECT count(*) FROM public.m2_qg_consent_grants WHERE length(prompt_version) > 64)
    ) INTO too_long;
    IF too_long > 0 THEN
        RAISE EXCEPTION 'REFUSED: % stored prompt_version values exceed varchar(64)', too_long;
    END IF;
END $$;

ALTER TABLE public.m2_qg_authorizations
    ALTER COLUMN prompt_version TYPE varchar(64);

ALTER TABLE public.m2_qg_candidates
    ALTER COLUMN prompt_version TYPE varchar(64);

ALTER TABLE public.m2_qg_consent_grants
    ALTER COLUMN prompt_version TYPE varchar(64);

COMMIT;
