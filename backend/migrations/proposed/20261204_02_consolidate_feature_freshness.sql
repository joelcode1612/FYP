-- Option A: consolidate fyp.property_feature_freshness into
-- fyp.property_geospatial_features.
--
-- STATUS: PROPOSED. Requires explicit owner approval before execution.
-- This migration is ADDITIVE. It does NOT drop fyp.property_feature_freshness
-- and does NOT modify any existing measurement column.
--
-- Design decisions (evidence in backend/reports/feature_freshness_consolidation.md):
--   * last_calculated_at and features_calculated_at are NOT merged: measured
--     on property 1270 they differ (2026-11-26 vs 2026-11-22) because one
--     records any calculation and the other only a successful full refresh.
--   * enrichment_status is retained: it is a separate feature-level state and
--     is NULL on all 826 current rows, so it cannot be substituted for
--     refresh_status.
--   * refresh_status is NULLABLE. NULL means "no freshness record has ever
--     been written", which preserves the existing API reason
--     no_calculation_recorded instead of fabricating 'unavailable'.
--   * last_calculated_at becomes NULLABLE so a metadata-only row (pending or
--     failed before any measurement) can exist without inventing a value.
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, guarded backfill, ON CONFLICT DO NOTHING.

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- ---------------------------------------------------------------------------
-- 0. Preconditions
-- ---------------------------------------------------------------------------
DO $pre$
BEGIN
  IF to_regclass('fyp.property_geospatial_features') IS NULL THEN
    RAISE EXCEPTION 'fyp.property_geospatial_features is missing';
  END IF;
  IF to_regclass('fyp.property_feature_freshness') IS NULL THEN
    RAISE EXCEPTION 'fyp.property_feature_freshness is missing';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'fyp.property_geospatial_features'::regclass
      AND conname = 'property_geospatial_features_property_id_key'
  ) THEN
    RAISE EXCEPTION
      'property_geospatial_features.property_id must be UNIQUE before consolidation';
  END IF;
END
$pre$;

-- ---------------------------------------------------------------------------
-- 1. Freshness attributes
-- ---------------------------------------------------------------------------
ALTER TABLE fyp.property_geospatial_features
  ADD COLUMN IF NOT EXISTS refresh_status            text,
  ADD COLUMN IF NOT EXISTS calculation_version       text,
  ADD COLUMN IF NOT EXISTS features_calculated_at    timestamptz,
  ADD COLUMN IF NOT EXISTS last_refresh_attempt_at   timestamptz,
  ADD COLUMN IF NOT EXISTS last_successful_refresh_at timestamptz,
  ADD COLUMN IF NOT EXISTS source_release            text,
  ADD COLUMN IF NOT EXISTS competitor_source         text,
  ADD COLUMN IF NOT EXISTS last_error                text,
  ADD COLUMN IF NOT EXISTS refresh_updated_at        timestamptz;

COMMENT ON COLUMN fyp.property_geospatial_features.refresh_status IS
  'Overall feature freshness. NULL = no freshness record was ever written.';
COMMENT ON COLUMN fyp.property_geospatial_features.calculation_version IS
  'Version of the feature calculation that produced the measurements.';
COMMENT ON COLUMN fyp.property_geospatial_features.features_calculated_at IS
  'When the feature set was last successfully calculated (full refresh).';
COMMENT ON COLUMN fyp.property_geospatial_features.last_refresh_attempt_at IS
  'When a refresh was last attempted, successful or not.';
COMMENT ON COLUMN fyp.property_geospatial_features.last_successful_refresh_at IS
  'When a refresh last completed successfully.';
COMMENT ON COLUMN fyp.property_geospatial_features.source_release IS
  'Source dataset release used by the last successful refresh.';
COMMENT ON COLUMN fyp.property_geospatial_features.competitor_source IS
  'Competitor dataset source used by the last refresh.';
COMMENT ON COLUMN fyp.property_geospatial_features.last_error IS
  'Latest refresh failure reason; NULL when the last attempt succeeded.';
COMMENT ON COLUMN fyp.property_geospatial_features.refresh_updated_at IS
  'Replaces property_feature_freshness.updated_at.';

-- ---------------------------------------------------------------------------
-- 2. Status domain (same five values as the source table)
-- ---------------------------------------------------------------------------
ALTER TABLE fyp.property_geospatial_features
  DROP CONSTRAINT IF EXISTS ck_pgf_refresh_status;
ALTER TABLE fyp.property_geospatial_features
  ADD CONSTRAINT ck_pgf_refresh_status CHECK (
    refresh_status IS NULL
    OR refresh_status = ANY (ARRAY['current','stale','pending','failed','unavailable'])
  );

-- ---------------------------------------------------------------------------
-- 3. Allow metadata-only rows (no measurements yet)
-- ---------------------------------------------------------------------------
ALTER TABLE fyp.property_geospatial_features
  ALTER COLUMN last_calculated_at DROP NOT NULL;

-- ---------------------------------------------------------------------------
-- 4. Backfill existing freshness metadata (idempotent)
-- ---------------------------------------------------------------------------
UPDATE fyp.property_geospatial_features AS g
SET refresh_status             = f.refresh_status,
    calculation_version        = f.calculation_version,
    features_calculated_at     = f.features_calculated_at,
    last_refresh_attempt_at    = f.last_refresh_attempt_at,
    last_successful_refresh_at = f.last_successful_refresh_at,
    source_release             = f.source_release,
    competitor_source          = f.competitor_source,
    last_error                 = f.last_error,
    refresh_updated_at         = f.updated_at
FROM fyp.property_feature_freshness AS f
WHERE f.property_id = g.property_id
  AND g.refresh_status IS NULL;

-- ---------------------------------------------------------------------------
-- 5. Metadata-only rows where freshness exists without a feature row
-- ---------------------------------------------------------------------------
INSERT INTO fyp.property_geospatial_features (
  property_id, last_calculated_at, refresh_status, calculation_version,
  features_calculated_at, last_refresh_attempt_at, last_successful_refresh_at,
  source_release, competitor_source, last_error, refresh_updated_at
)
SELECT
  f.property_id, NULL, f.refresh_status, f.calculation_version,
  f.features_calculated_at, f.last_refresh_attempt_at, f.last_successful_refresh_at,
  f.source_release, f.competitor_source, f.last_error, f.updated_at
FROM fyp.property_feature_freshness AS f
WHERE NOT EXISTS (
  SELECT 1 FROM fyp.property_geospatial_features AS g
  WHERE g.property_id = f.property_id
)
ON CONFLICT (property_id) DO NOTHING;

-- ---------------------------------------------------------------------------
-- 6. Refresh scan index
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_pgf_refresh_status
  ON fyp.property_geospatial_features (refresh_status);

-- ---------------------------------------------------------------------------
-- 7. Validation: every source row must be reproduced exactly
-- ---------------------------------------------------------------------------
DO $check$
DECLARE
  mismatched integer;
  lost integer;
BEGIN
  SELECT count(*) INTO mismatched
  FROM fyp.property_feature_freshness f
  JOIN fyp.property_geospatial_features g USING (property_id)
  WHERE g.refresh_status             IS DISTINCT FROM f.refresh_status
     OR g.calculation_version        IS DISTINCT FROM f.calculation_version
     OR g.features_calculated_at     IS DISTINCT FROM f.features_calculated_at
     OR g.last_refresh_attempt_at    IS DISTINCT FROM f.last_refresh_attempt_at
     OR g.last_successful_refresh_at IS DISTINCT FROM f.last_successful_refresh_at
     OR g.source_release             IS DISTINCT FROM f.source_release
     OR g.competitor_source          IS DISTINCT FROM f.competitor_source
     OR g.last_error                 IS DISTINCT FROM f.last_error
     OR g.refresh_updated_at         IS DISTINCT FROM f.updated_at;

  IF mismatched > 0 THEN
    RAISE EXCEPTION 'Backfill mismatch on % rows; rolling back', mismatched;
  END IF;

  SELECT count(*) INTO lost
  FROM fyp.property_feature_freshness f
  WHERE NOT EXISTS (
    SELECT 1 FROM fyp.property_geospatial_features g
    WHERE g.property_id = f.property_id
  );
  IF lost > 0 THEN
    RAISE EXCEPTION '% freshness rows have no consolidated record; rolling back', lost;
  END IF;
END
$check$;

COMMIT;
