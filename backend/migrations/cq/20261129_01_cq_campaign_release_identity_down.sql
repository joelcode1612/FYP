-- =====================================================================
-- 20261129_01 (down) — restore one campaign per assessment
--
-- Destroys no data. It can only be applied where no assessment currently has
-- two campaigns; otherwise the restored UNIQUE(assessment_id) would refuse the
-- rows that already exist, and the statement would fail rather than silently
-- drop one.
--
-- Explicit operator execution only. Never run at startup.
-- =====================================================================
BEGIN;
SET LOCAL lock_timeout = '5s';

DO $$ BEGIN
  IF current_setting('project1.cq_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.cq_migration_receipt', true), '') IS NULL
     OR coalesce(current_setting('project1.cq_migration_sha256', true), '') !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'Explicit target, receipt and hash required';
  END IF;
END $$;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.cq_campaigns GROUP BY assessment_id HAVING count(*) > 1) THEN
    RAISE EXCEPTION 'an assessment already has several campaigns; down-migration would lose one';
  END IF;
END $$;

ALTER TABLE public.cq_campaigns DROP CONSTRAINT IF EXISTS cq_campaigns_release_id_key;
ALTER TABLE public.cq_campaigns ADD CONSTRAINT cq_campaigns_assessment_id_key UNIQUE (assessment_id);

COMMIT;
