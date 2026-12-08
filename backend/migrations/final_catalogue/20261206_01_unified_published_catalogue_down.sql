-- Rollback for 20261206_01_unified_published_catalogue_up.sql.
-- Restores the original research-only catalog definition. The separate
-- fyp.research_catalogue_properties view is retained because it is additive
-- and preserves the historical research projection.

BEGIN;

CREATE OR REPLACE VIEW fyp.catalogue_properties AS
SELECT catalogue_id AS id,
       name AS title,
       address,
       city,
       state,
       postcode,
       rental_price AS rental_rm,
       size_sqft,
       latitude,
       longitude,
       property_type,
       catalogue_image_url AS image_url,
       catalogue_source_url AS source_url,
       catalogue_suitability_score AS suitability_score,
       catalogue_dataset_validation AS dataset_validation,
       catalogue_source_workbook AS source_workbook,
       catalogue_source_sheet AS source_sheet,
       catalogue_source_row AS source_row,
       catalogue_source_data AS source_data,
       catalogue_imported_at AS imported_at,
       id AS rental_property_id
FROM fyp.rental_properties
WHERE catalogue_id IS NOT NULL;

COMMIT;
