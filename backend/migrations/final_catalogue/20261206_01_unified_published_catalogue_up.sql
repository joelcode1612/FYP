-- Unified entrepreneur-facing published property catalogue.
-- Authoritative source remains fyp.rental_properties. The research-only
-- semantics are preserved in fyp.research_catalogue_properties for historical
-- consumers; fyp.catalogue_properties becomes the single public projection.
-- Every eligible row uses COALESCE(catalogue_id, id::text) as its stable public
-- identity. No synthetic MD/EP identifier is generated.

BEGIN;

CREATE OR REPLACE VIEW fyp.research_catalogue_properties AS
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

CREATE OR REPLACE VIEW fyp.catalogue_properties AS
SELECT COALESCE(p.catalogue_id, p.id::text) AS id,
       p.name AS title,
       p.address,
       p.city,
       p.state,
       p.postcode,
       p.rental_price AS rental_rm,
       p.size_sqft,
       p.latitude,
       p.longitude,
       p.property_type,
       COALESCE(
           NULLIF(btrim(COALESCE(p.catalogue_image_url, '')), ''),
           (
             SELECT ph.url
             FROM fyp.property_photos ph
             WHERE ph.property_id = p.id
               AND ph.url IS NOT NULL
               AND btrim(ph.url) <> ''
             ORDER BY ph.is_primary DESC NULLS LAST, ph.id ASC
             LIMIT 1
           )
       ) AS image_url,
       p.catalogue_source_url AS source_url,
       p.catalogue_suitability_score AS suitability_score,
       p.catalogue_dataset_validation AS dataset_validation,
       p.catalogue_source_workbook AS source_workbook,
       p.catalogue_source_sheet AS source_sheet,
       p.catalogue_source_row AS source_row,
       p.catalogue_source_data AS source_data,
       p.catalogue_imported_at AS imported_at,
       p.id AS rental_property_id,
       COALESCE(p.catalogue_id, p.id::text) AS public_property_id,
       p.catalogue_id AS catalogue_id,
       p.verification_status,
       p.is_published,
       p.published_at
FROM fyp.rental_properties p
WHERE p.verification_status = 'approved'
  AND p.is_published IS TRUE;

COMMIT;
