-- =====================================================================
-- 20261129_01 — the campaign's identity is the release, not the assessment
--
-- Defect this repairs
--   ``cq_campaigns`` carried ``UNIQUE(assessment_id)``: one campaign for the
--   whole assessment, for all time. That made a second revision unpublishable.
--   The existing campaign already pointed at revision 24's release, so
--   ``_bind_campaign`` could only answer ``CQ_PUBLICATION_RELEASE_SUPERSEDED``
--   -- correctly, because adopting the old campaign would rebind an instrument
--   that may already have respondents. The result was that the assessment could
--   publish exactly once, ever, and DD-095 supersession had no representation
--   in the schema at all.
--
-- What replaces it
--   ``UNIQUE(release_id)``: one campaign per published instrument. A release is
--   identified by its manifest hash and belongs to exactly one assessment
--   revision, so this keeps both properties that mattered:
--
--     * publishing the same revision twice produces the same release (the
--       manifest hash is the idempotency key) and therefore reuses the same
--       campaign -- a duplicate publication cannot mint a second campaign;
--     * a new revision produces a new release and a new campaign beside the old
--       one. Nothing is updated, so the historical campaign, its participants,
--       sessions, answers, receipts and measurement snapshots are untouched.
--
--   No row is read into the new constraint differently: the pre-flight check
--   below refuses to swap the constraint if any release already carries two
--   campaigns, so the replacement can only succeed where it is true.
--
-- Not changed here
--   No policy, no grant, no trigger. ``refresh_cq_workflow`` is untouched and
--   still fires on the same events.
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
  IF to_regclass('public.cq_campaigns') IS NULL THEN
    RAISE EXCEPTION 'public.cq_campaigns missing';
  END IF;
END $$;

-- The swap is only sound if it is already true.
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.cq_campaigns GROUP BY release_id HAVING count(*) > 1) THEN
    RAISE EXCEPTION 'duplicate campaigns per release exist; resolve before swapping';
  END IF;
END $$;

ALTER TABLE public.cq_campaigns
  DROP CONSTRAINT IF EXISTS cq_campaigns_assessment_id_key;

ALTER TABLE public.cq_campaigns
  ADD CONSTRAINT cq_campaigns_release_id_key UNIQUE (release_id);

COMMENT ON CONSTRAINT cq_campaigns_release_id_key ON public.cq_campaigns IS
  'One campaign per published instrument (release). A new assessment revision is a new release and therefore a new campaign; the previous campaign, its sessions and their answers are never rebound.';

COMMIT;
