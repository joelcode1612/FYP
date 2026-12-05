-- REVIEW ONLY. NOT AUTHORIZED OR APPLIED. No passwords in this file.
-- Separate role/membership approval is required before the routing migration.
-- Reuses its existing sitewise_e2e privilege role; creates no routing tables.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'Final_Location_Analysis' OR inet_server_port()<>5432 THEN
   RAISE EXCEPTION 'Routing runtime proposal target mismatch';
 END IF;
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname IN ('sitewise_e2e','sitewise_routing_connector')) THEN
   RAISE EXCEPTION 'Inspect existing routing principals; never overwrite them';
 END IF;
END $$;
CREATE ROLE sitewise_e2e NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
 NOINHERIT NOREPLICATION NOBYPASSRLS;
CREATE ROLE sitewise_routing_connector NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
 NOINHERIT NOREPLICATION NOBYPASSRLS;
GRANT sitewise_e2e TO sitewise_routing_connector;
COMMIT;
-- After separate approval of both SQL packages, the existing routing migration
-- grants schema/table access to sitewise_e2e. Assign a password privately using
-- psql \password sitewise_routing_connector; only then enable LOGIN through
-- the approved provisioning procedure. Do not enable an unconfigured login.
-- Backend routing transactions need a dedicated explicit DSN and SET LOCAL ROLE
-- sitewise_e2e, with no admin/primary fallback. That wiring is not applied here.
