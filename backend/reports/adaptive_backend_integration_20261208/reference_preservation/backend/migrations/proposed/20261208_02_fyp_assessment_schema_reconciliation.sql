-- Additive isolated-only reconciliation for project1_pg18_migrated_tests.
--
-- The maintained ORM targets fyp.assessment (canonical contract). The PG18
-- isolated cluster had a regression-era public.assessment copy with real rows.
-- This migration creates the canonical table in fyp and preserves every row.
-- It never updates, deletes or truncates the source table.

CREATE TABLE IF NOT EXISTS fyp.assessment (
    LIKE public.assessment INCLUDING ALL
);

INSERT INTO fyp.assessment (
    assessment_id,
    user_id,
    property_id,
    status,
    property_selected_at,
    requirements_saved_at,
    evidence_reviewed_at,
    explanation_reviewed_at,
    report_generated_at,
    requirements,
    created_at,
    updated_at
)
SELECT
    assessment_id,
    user_id,
    property_id,
    status,
    property_selected_at,
    requirements_saved_at,
    evidence_reviewed_at,
    explanation_reviewed_at,
    report_generated_at,
    requirements,
    created_at,
    updated_at
FROM public.assessment
ON CONFLICT (assessment_id) DO NOTHING;

GRANT SELECT, INSERT, UPDATE, DELETE ON fyp.assessment TO sitewise_e2e;
GRANT SELECT ON fyp.assessment TO p1_ee01_runtime;
GRANT SELECT ON fyp.assessment TO p1_m2_runtime;

-- Same isolated-only reconciliation for the saved-properties table. The ORM
-- targets fyp.favorite_property; the regression-era copy lives in public.
CREATE TABLE IF NOT EXISTS fyp.favorite_property (
    LIKE public.favorite_property INCLUDING ALL
);

INSERT INTO fyp.favorite_property (
    favorite_id,
    user_id,
    property_id,
    created_at
)
SELECT
    favorite_id,
    user_id,
    property_id,
    created_at
FROM public.favorite_property
ON CONFLICT (favorite_id) DO NOTHING;

GRANT SELECT, INSERT, UPDATE, DELETE ON fyp.favorite_property TO sitewise_e2e;
GRANT SELECT ON fyp.favorite_property TO p1_ee01_runtime;
GRANT SELECT ON fyp.favorite_property TO p1_m2_runtime;
