-- Adaptive-aware QG uses a governed 69-character prompt version:
--   QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2
-- The active maintained schema stores authorization, candidate and consent
-- prompt versions as varchar(64), which rejects that value before dispatch.
--
-- Prepared for Final_Location_Analysis on localhost:5432.
-- DO NOT APPLY without explicit owner approval and a verified backup.
-- This migration is type-widening only: it adds no table, removes no row, and
-- does not rewrite questionnaire content, respondent sessions or snapshots.

BEGIN;

ALTER TABLE public.m2_qg_authorizations
    ALTER COLUMN prompt_version TYPE text;

ALTER TABLE public.m2_qg_candidates
    ALTER COLUMN prompt_version TYPE text;

ALTER TABLE public.m2_qg_consent_grants
    ALTER COLUMN prompt_version TYPE text;

COMMIT;
