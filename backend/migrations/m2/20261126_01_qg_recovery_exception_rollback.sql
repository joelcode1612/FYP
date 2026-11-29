-- Rollback for 20261126_01_qg_recovery_exception.sql (DD-149).
--
-- Dropping the table removes the single seeded exception and with it the
-- ability to take the further O3 attempt. It does not touch any authorization,
-- candidate, consent grant or historical attempt record: those remain exactly
-- as they were, and the general "no recovery of a recovery" policy is in force
-- again the moment the table is gone.
DROP TABLE IF EXISTS public.m2_qg_recovery_exceptions;
