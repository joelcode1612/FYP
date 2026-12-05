-- Rollback for 20261204_02_consolidate_feature_freshness.sql
--
-- STATUS: PROPOSED. Requires explicit owner approval.
--
-- Restores the pre-consolidation schema. Safe because the source table
-- fyp.property_feature_freshness is never modified by the forward migration.
--
-- The only rows removed are metadata-only rows created by the forward
-- migration, identified by last_calculated_at IS NULL (every pre-existing row
-- had NOT NULL). Their metadata remains in fyp.property_feature_freshness, so
-- nothing is lost. The rollback refuses to run if the source table is gone.

BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DO $pre$
BEGIN
  IF to_regclass('fyp.property_feature_freshness') IS NULL THEN
    RAISE EXCEPTION
      'Rollback refused: fyp.property_feature_freshness is missing, so metadata-only rows cannot be re-derived';
  END IF;
END
$pre$;

-- 1. Remove metadata-only rows created by the forward migration.
DO $cleanup$
DECLARE
  removed integer;
BEGIN
  DELETE FROM fyp.property_geospatial_features
  WHERE last_calculated_at IS NULL
    AND refresh_status IS NOT NULL;
  GET DIAGNOSTICS removed = ROW_COUNT;
  RAISE NOTICE 'Removed % metadata-only rows (metadata retained in fyp.property_feature_freshness)', removed;
END
$cleanup$;

-- 2. Restore the original NOT NULL contract.
DO $notnull$
BEGIN
  IF EXISTS (
    SELECT 1 FROM fyp.property_geospatial_features
    WHERE last_calculated_at IS NULL
  ) THEN
    RAISE EXCEPTION
      'Cannot restore NOT NULL: rows with a NULL last_calculated_at remain';
  END IF;
END
$notnull$;

ALTER TABLE fyp.property_geospatial_features
  ALTER COLUMN last_calculated_at SET NOT NULL;

-- 3. Drop the status domain and scan index.
ALTER TABLE fyp.property_geospatial_features
  DROP CONSTRAINT IF EXISTS ck_pgf_refresh_status;
DROP INDEX IF EXISTS fyp.idx_pgf_refresh_status;

-- 4. Drop the consolidated attributes.
ALTER TABLE fyp.property_geospatial_features
  DROP COLUMN IF EXISTS refresh_status,
  DROP COLUMN IF EXISTS calculation_version,
  DROP COLUMN IF EXISTS features_calculated_at,
  DROP COLUMN IF EXISTS last_refresh_attempt_at,
  DROP COLUMN IF EXISTS last_successful_refresh_at,
  DROP COLUMN IF EXISTS source_release,
  DROP COLUMN IF EXISTS competitor_source,
  DROP COLUMN IF EXISTS last_error,
  DROP COLUMN IF EXISTS refresh_updated_at;

COMMIT;
