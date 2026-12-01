-- Reviewed rollback for the newly added objects only. Never deletes receipts.
BEGIN;
DO $$ BEGIN
 IF current_database()<>'project1_pg18_migrated_tests' OR inet_server_port()<>5544 THEN
  RAISE EXCEPTION 'Wrong rollback target';
 END IF;
 IF EXISTS (SELECT 1 FROM public.m2_restored_v3_justification_decisions) THEN
  RAISE EXCEPTION 'Receipts exist: disable the new routes and preserve the table for reviewed recovery';
 END IF;
END $$;
DROP TABLE public.m2_restored_v3_justification_decisions;
DROP FUNCTION public.m2_restored_v3_decisions_immutable();
COMMIT;
