-- PROPOSED ONLY. Requires owner/operator approval before execution.
-- Reuse the CQ migration target/receipt/hash convention. No grant or RLS change.
-- Supply a separately provisioned password through project1.cq_publisher_password;
-- never paste credentials into this file, a report or a shell command line.
BEGIN;
SET LOCAL lock_timeout = '5s';
DO $$
DECLARE
    target text := current_setting('project1.cq_migration_target', true);
    receipt text := current_setting('project1.cq_migration_receipt', true);
    fingerprint text := current_setting('project1.cq_migration_sha256', true);
    password_value text := current_setting('project1.cq_publisher_password', true);
BEGIN
    IF target IS DISTINCT FROM current_database()
       OR nullif(receipt, '') IS NULL
       OR coalesce(fingerprint, '') !~ '^[0-9a-f]{64}$'
       OR nullif(password_value, '') IS NULL THEN
        RAISE EXCEPTION 'Explicit target, approval receipt, migration hash and publisher password required';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'p1_cq_publisher'
                   AND NOT rolsuper AND NOT rolbypassrls
                   AND NOT rolcreatedb AND NOT rolcreaterole AND NOT rolreplication) THEN
        RAISE EXCEPTION 'Existing restricted publisher role is required';
    END IF;
    IF NOT has_table_privilege('p1_cq_publisher', 'public.cq_manifest_releases', 'INSERT')
       OR NOT has_table_privilege('p1_cq_publisher', 'public.m2_business_context_builds', 'SELECT')
       OR has_table_privilege('p1_cq_publisher', 'public.cq_sessions', 'SELECT')
       OR has_table_privilege('p1_cq_publisher', 'public.cq_submission_receipts', 'SELECT') THEN
        RAISE EXCEPTION 'Publisher privilege preflight failed; review original publication migrations';
    END IF;
    EXECUTE format('ALTER ROLE p1_cq_publisher LOGIN PASSWORD %L', password_value);
    INSERT INTO public.cq_schema_migrations(version, migration_sha256, receipt)
    VALUES ('20261204_publisher_login', fingerprint, receipt);
END $$;
COMMIT;
