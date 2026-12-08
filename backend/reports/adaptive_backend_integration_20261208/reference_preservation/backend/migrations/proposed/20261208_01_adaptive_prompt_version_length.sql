-- Adaptive-aware QG prompt versions carry a longer governed suffix than the
-- original fixed-option prompt. The 64-character authorization/candidate
-- columns reject the adopted adaptive prompt before any provider call, so the
-- maintained schema must store the full registry version verbatim.
--
-- Isolated validation target only: project1_pg18_migrated_tests on 127.0.0.1:5544.
-- Do not apply to the active application without the owner's adoption approval.

BEGIN;

ALTER TABLE public.m2_qg_authorizations
    ALTER COLUMN prompt_version TYPE text;

ALTER TABLE public.m2_qg_candidates
    ALTER COLUMN prompt_version TYPE text;

ALTER TABLE public.m2_qg_consent_grants
    ALTER COLUMN prompt_version TYPE text;

COMMIT;
