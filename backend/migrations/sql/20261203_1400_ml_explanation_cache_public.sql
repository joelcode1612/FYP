-- SHAP explanation cache: restore the `public.ml_explanation_cache` table.
-- Migration: 20261203_1400_ml_explanation_cache_public
--
-- WHY THIS EXISTS
-- ---------------
-- `MlExplanationCache` declares `schema="public"` and is marked
-- `externally_managed`, so `create_db_and_tables()` deliberately skips it. No
-- migration ever created the table, so every ORM read of the cache raised
--     psycopg2.errors.UndefinedTable: relation "public.ml_explanation_cache"
--     does not exist
-- and `GET /api/v1/catalog/properties/{ref}/insights` returned 500.
--
-- The raw statements in `services/explanation_cache.py` still targeted
-- `fyp.ml_explanation_cache`, which DOES exist (5 rows). That split made the
-- writer and the reader address different tables. This migration makes
-- `public` authoritative and copies the existing rows across, so no cached
-- explanation is lost.
--
-- Idempotent: CREATE ... IF NOT EXISTS, INSERT ... ON CONFLICT DO NOTHING.
-- Non-destructive: the legacy `fyp` table is left untouched.

BEGIN;

CREATE TABLE IF NOT EXISTS public.ml_explanation_cache (
    cache_key          varchar(64)  NOT NULL,
    property_id        varchar(40)  NOT NULL,
    model_name         varchar(120) NOT NULL,
    model_version      varchar(160),
    artifact_sha256    varchar(64),
    background_sha256  varchar(64),
    method             varchar(40)  NOT NULL DEFAULT 'permutation',
    status             varchar(16)  NOT NULL DEFAULT 'pending',
    payload            text,
    reason             text,
    attempt_count      integer      NOT NULL DEFAULT 0,
    claimed_at         timestamptz,
    created_at         timestamptz  NOT NULL DEFAULT now(),
    updated_at         timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT ml_explanation_cache_pkey PRIMARY KEY (cache_key)
);

CREATE INDEX IF NOT EXISTS ix_ml_explanation_cache_property_id
    ON public.ml_explanation_cache (property_id);
CREATE INDEX IF NOT EXISTS ix_ml_explanation_cache_status
    ON public.ml_explanation_cache (status);
CREATE INDEX IF NOT EXISTS ix_ml_explanation_cache_claimed_at
    ON public.ml_explanation_cache (claimed_at);

-- Preserve any explanation already computed under the legacy schema.
DO $$
BEGIN
    IF to_regclass('fyp.ml_explanation_cache') IS NOT NULL THEN
        INSERT INTO public.ml_explanation_cache (
            cache_key, property_id, model_name, model_version, artifact_sha256,
            background_sha256, method, status, payload, reason, attempt_count,
            claimed_at, created_at, updated_at
        )
        SELECT cache_key, property_id, model_name, model_version, artifact_sha256,
               background_sha256, method, status, payload, reason, attempt_count,
               claimed_at, created_at, updated_at
          FROM fyp.ml_explanation_cache
        ON CONFLICT (cache_key) DO NOTHING;
    END IF;
END
$$;

COMMIT;
