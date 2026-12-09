-- =====================================================================
-- 20261209_01 — pre-publication respondent target (PUB-V2-07)
--
-- Why this table exists
--   PUB-V2-07 requires a *configured* respondent target before publication, and
--   explicitly does not require the target to have been achieved. The existing
--   control (``cq_collection_state.respondent_target``) is campaign-scoped, and
--   ``cq_campaigns`` only exists once a release has been written -- so verifying
--   the target through it would make publication depend on a successful
--   publication. That is the circular dependency the publication requirements
--   forbid.
--
--   This table is the same configuration, persisted against the assessment
--   instead of against a campaign that does not exist yet. It is not a second
--   configuration surface: the Stage 5 respondent-target control writes here
--   before publication and to ``cq_collection_state`` afterwards, so the owner
--   sees one control and one number.
--
-- Why it is not a column on cq_collection_state
--   ``cq_collection_state`` is keyed by ``campaign_id`` with a NOT NULL foreign
--   key. A row cannot exist without a campaign, and a campaign cannot exist
--   without a release. Loosening that key would let a collection state exist
--   with no collection.
--
-- Why it is not a column on cq_campaigns
--   That table is insert-once and carries no UPDATE privilege for either runtime
--   principal, precisely so the release binding cannot be re-pointed. Adding a
--   writable column would mean granting UPDATE on a row that must stay immutable.
--
-- Precedence
--   Once a campaign exists, ``cq_collection_state`` is authoritative and this row
--   is only the initial value that was carried into it at publication. The reader
--   in ``cq_publication_target_service`` reports which of the two it used, so the
--   answer to "where did this number come from" is never a guess.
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
    RAISE EXCEPTION 'cq_campaigns missing: apply the publication migrations first';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'p1_ee01_runtime') THEN
    RAISE EXCEPTION 'p1_ee01_runtime missing';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'p1_cq_publisher') THEN
    RAISE EXCEPTION 'p1_cq_publisher missing';
  END IF;
  IF to_regclass('public.cq_publication_targets') IS NOT NULL THEN
    RAISE EXCEPTION 'cq_publication_targets already exists';
  END IF;
  IF EXISTS (SELECT 1 FROM cq_schema_migrations
              WHERE version = '20261209_01'
                AND migration_sha256 <> current_setting('project1.cq_migration_sha256')) THEN
    RAISE EXCEPTION 'Migration hash differs';
  END IF;
END $$;

CREATE TABLE public.cq_publication_targets (
    assessment_id     uuid        PRIMARY KEY
                                  REFERENCES public.m2_assessments(id) ON DELETE RESTRICT,
    owner_user_id     uuid        NOT NULL REFERENCES public.users(user_id),
    -- Same bounds as ``CollectionTarget`` in the CQ API. One number, one range:
    -- a target accepted here and refused there would be two configurations.
    respondent_target integer     NOT NULL
                                  CHECK (respondent_target BETWEEN 1 AND 9999),
    -- Idempotency for a repeated save, exactly as cq_collection_state does it.
    last_request_id   uuid,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);

COMMENT ON TABLE public.cq_publication_targets IS
  'The respondent target configured before a campaign exists. Carried into '
  'cq_collection_state at publication, which then becomes authoritative.';
COMMENT ON COLUMN public.cq_publication_targets.respondent_target IS
  'Planning figure the entrepreneur chose. Never a count of responses received.';

ALTER TABLE public.cq_publication_targets ENABLE ROW LEVEL SECURITY;

CREATE POLICY cq_publication_targets_owner_read ON public.cq_publication_targets
    FOR SELECT TO p1_ee01_runtime
    USING (owner_user_id::text = current_setting('project1.actor_id', true));

CREATE POLICY cq_publication_targets_owner_insert ON public.cq_publication_targets
    FOR INSERT TO p1_ee01_runtime
    WITH CHECK (owner_user_id::text = current_setting('project1.actor_id', true));

CREATE POLICY cq_publication_targets_owner_update ON public.cq_publication_targets
    FOR UPDATE TO p1_ee01_runtime
    USING (owner_user_id::text = current_setting('project1.actor_id', true))
    WITH CHECK (owner_user_id::text = current_setting('project1.actor_id', true));

-- The publisher may read the configured target it must report on, but never
-- write it: publishing reports a configuration, it does not choose one.
CREATE POLICY cq_publication_targets_publisher_read ON public.cq_publication_targets
    FOR SELECT TO p1_cq_publisher
    USING (owner_user_id::text = current_setting('project1.actor_id', true));

GRANT SELECT, INSERT, UPDATE ON public.cq_publication_targets TO p1_ee01_runtime;
GRANT SELECT ON public.cq_publication_targets TO p1_cq_publisher;

DO $$
BEGIN
  IF NOT has_table_privilege('p1_ee01_runtime',
                             'public.cq_publication_targets', 'SELECT')
     OR NOT has_table_privilege('p1_ee01_runtime',
                                'public.cq_publication_targets', 'INSERT')
     OR NOT has_table_privilege('p1_ee01_runtime',
                                'public.cq_publication_targets', 'UPDATE') THEN
    RAISE EXCEPTION 'ee01 runtime lacks the publication-target write surface';
  END IF;
  IF has_table_privilege('p1_ee01_runtime',
                         'public.cq_publication_targets', 'DELETE') THEN
    RAISE EXCEPTION 'a configured target must not be deletable';
  END IF;
  IF has_table_privilege('p1_cq_publisher',
                         'public.cq_publication_targets', 'INSERT')
     OR has_table_privilege('p1_cq_publisher',
                            'public.cq_publication_targets', 'UPDATE')
     OR has_table_privilege('p1_cq_publisher',
                            'public.cq_publication_targets', 'DELETE') THEN
    RAISE EXCEPTION 'publishing must not configure the respondent target';
  END IF;
  IF NOT (SELECT relrowsecurity FROM pg_class
           WHERE oid = 'public.cq_publication_targets'::regclass) THEN
    RAISE EXCEPTION 'RLS is not enabled on cq_publication_targets';
  END IF;
  IF (SELECT count(*) FROM pg_policies
       WHERE schemaname = 'public' AND tablename = 'cq_publication_targets') <> 4 THEN
    RAISE EXCEPTION 'expected exactly four policies on cq_publication_targets';
  END IF;
  -- The campaign row must remain insert-once; this migration adds nothing to it.
  IF has_table_privilege('p1_ee01_runtime', 'public.cq_campaigns', 'UPDATE')
     OR has_table_privilege('p1_cq_publisher', 'public.cq_campaigns', 'UPDATE') THEN
    RAISE EXCEPTION 'cq_campaigns gained UPDATE: the release binding is no longer immutable';
  END IF;
END $$;

INSERT INTO cq_schema_migrations(version, migration_sha256, receipt)
VALUES ('20261209_01', current_setting('project1.cq_migration_sha256'),
        current_setting('project1.cq_migration_receipt'))
ON CONFLICT (version) DO NOTHING;

COMMIT;
