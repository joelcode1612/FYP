-- Owner decision 2 (2026-11-29): apply the QG_EXPLANATION stage registration.
-- Run as the `postgres` migration role, never as the application runtime role.
-- The migration itself refuses to run without both settings below.
SET project1.migration_target = 'project1_pg18_migrated_tests';
SET project1.migration_receipt =
    'owner-decision-2-2026-11-29: register QG_EXPLANATION as a fifth attempt stage; '
    'conditional approval; historical rows preserved';
\i C:/Users/HP/OneDrive/Desktop/sport-marketplace/FYP/backend/migrations/proposed/20261129_03_qg_explanation_stage.sql
