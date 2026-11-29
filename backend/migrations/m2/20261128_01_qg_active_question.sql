-- DD-186 / CP-C6-01: one active selected question per additional research objective.
--
-- The gap this closes
-- -------------------
-- ``public.m2_qg_candidates`` is the authoritative record of a generated
-- Direct-QG question, and it is append-only (trigger
-- ``m2_qg_candidates_append_only``). It therefore cannot carry an "active" flag:
-- the flag would have to be UPDATEd when a question is replaced, and the append-only
-- trigger refuses that. So the selection state cannot live on the candidate.
--
-- No existing table records "this question is the one currently in scope":
--
--   * ``public.m2_candidate_owner_reviews`` is the entrepreneur's review, but its
--     ``candidate_id`` is bound by FK(candidate_id, reviewer_id) ->
--     ``m2_candidate_review_assignments`` -> ``m2_review_question_versions(id)``.
--     That chain reaches the legacy question-version identity space, which holds no
--     Direct-QG rows (0 rows in this database). It cannot name a candidate.
--   * ``public.m2_review_question_versions`` is a uuid-keyed table for the legacy
--     questionnaire; ``qg_candidate_read.py`` refuses to copy candidates into it
--     because "one generated question has one authoritative row".
--   * ``public.m2_qg_candidate_reviews`` records a judgement (APPROVE_FOR_REVIEW /
--     REJECT / REQUEST_REVISION) about a candidate. It is a review, not a selection:
--     several candidates for one objective can all be APPROVE_FOR_REVIEW, and that
--     is exactly the state this database is in today.
--   * ``public.m2_measurement_specs`` / ``m2_measurement_decisions`` approve a
--     *measurement*, not a question. Two different candidates for ``O1`` share one
--     measurement identity, so a measurement approval cannot distinguish which
--     question is in scope.
--
-- Hence one additive table: the selection event log.
--
-- Why an event log and not a flag
-- ------------------------------
-- The owner's direction is that historical candidate versions must remain supported
-- and that no historical record may be deleted or modified. A mutable
-- "current_selection" column would satisfy the cardinality rule and destroy the
-- ability to say which question was in scope at revision 24. An append-only log with
-- a ``supersedes`` chain keeps both: the live row is the one no other row supersedes,
-- and every earlier selection is still readable.
--
-- The uniqueness rule is therefore expressed as an invariant over that chain, and it
-- is enforced in two places:
--
--   1. ``m2_qg_active_question_supersedes_key`` — UNIQUE(supersedes). One selection
--      can be replaced once, so the chain cannot fork.
--   2. ``m2_qg_active_question_one_live`` — a BEFORE INSERT trigger that takes a
--      transaction-scoped advisory lock on (assessment_id, objective_id) and refuses a
--      second live row for the same objective. The advisory lock is what makes this
--      hold under concurrency: two sessions inserting at once are serialised, and the
--      loser sees the winner's committed row. A plain SELECT ... check without the
--      lock would pass in both sessions and let both rows through.
--
-- Scope is structural, not a convention
-- ------------------------------------
-- ``objective_kind`` is CHECKed to 'ADDITIONAL_ASSESSMENT_OBJECTIVE'. The fixed
-- objectives O1..O6 are deliberately excluded: they may legitimately require several
-- fixed questionnaire items, and the owner's direction is that the one-question cap
-- must not be applied to them. A row for ``O1`` cannot be inserted here at all.
--
-- What this does not do
-- ---------------------
-- It does not select anything. No row is written by this migration, no existing
-- candidate or review is touched, and nothing is auto-approved. A selection is an
-- explicit entrepreneur act recorded by the service.
--
-- Additive only: one table, three indexes, one trigger function, one trigger, one
-- view, one RLS policy, two grants. No existing table, column, constraint or row is
-- modified.
--
-- Explicit operator execution only. Never run at application startup.

BEGIN;
SET LOCAL lock_timeout = '5s';

DO $guard$
BEGIN
  IF current_setting('project1.m2_bcb_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.m2_bcb_migration_receipt', true), '') IS NULL THEN
    RAISE EXCEPTION 'Explicit target and migration receipt required '
                    '(project1.m2_bcb_migration_target must equal current_database(); '
                    'project1.m2_bcb_migration_receipt must be non-empty)';
  END IF;

  IF current_database() IN ('Dss', 'Final_Location_Analysis') THEN
    RAISE EXCEPTION 'Refusing to apply QG active-question DDL to protected database %',
                    current_database();
  END IF;

  IF to_regclass('public.m2_qg_candidates') IS NULL THEN
    RAISE EXCEPTION 'public.m2_qg_candidates is missing; apply the QG candidate DDL first';
  END IF;

  IF to_regprocedure('public.m2_bcb_reject_mutation()') IS NULL THEN
    RAISE EXCEPTION 'public.m2_bcb_reject_mutation() is missing; the append-only '
                    'guard must exist before this table can reuse it';
  END IF;
END
$guard$;

CREATE TABLE IF NOT EXISTS public.m2_qg_active_question (
    selection_id         uuid        NOT NULL DEFAULT gen_random_uuid(),
    -- Scope identity. The pair is the uniqueness key for a live selection.
    assessment_id        uuid        NOT NULL,
    objective_id         varchar(128) NOT NULL,
    -- Structural scope: only an additional objective may hold a selection here.
    objective_kind       varchar(64) NOT NULL,
    -- The approved objective decision the question serves, when the caller knows it.
    objective_decision_id uuid       NULL,
    -- The selected question. Never deleted; ON DELETE RESTRICT keeps the link honest.
    candidate_id         uuid        NOT NULL
        REFERENCES public.m2_qg_candidates (candidate_id) ON DELETE RESTRICT,
    -- Denormalised from the candidate so the existing owner_scope RLS shape applies
    -- unchanged. The writer copies it; a request body can never set it.
    owner_user_id        uuid        NOT NULL,
    -- The confirmation and revision the selection was made under, so a later reader
    -- can tell which source the entrepreneur saw.
    confirmation_id      uuid        NOT NULL,
    assessment_revision  integer     NOT NULL,
    context_id           uuid        NOT NULL,
    context_packet_hash  char(64)    NOT NULL,
    source_fingerprint   char(64)    NOT NULL,
    -- The entrepreneur who selected it. Authority is checked by the service against
    -- m2_assessments.owner_user_id; this column records the act.
    selected_by          uuid        NOT NULL,
    rationale            varchar(1000) NOT NULL,
    -- Chain: this selection replaces `supersedes`; one successor per selection.
    supersedes           uuid        NULL
        REFERENCES public.m2_qg_active_question (selection_id) ON DELETE RESTRICT,
    recorded_at          timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT m2_qg_active_question_pkey PRIMARY KEY (selection_id),
    CONSTRAINT m2_qg_active_question_kind_check CHECK (
        objective_kind = 'ADDITIONAL_ASSESSMENT_OBJECTIVE'),
    CONSTRAINT m2_qg_active_question_revision_check CHECK (assessment_revision >= 0),
    CONSTRAINT m2_qg_active_question_rationale_len CHECK (
        char_length(btrim(rationale)) BETWEEN 1 AND 1000),
    CONSTRAINT m2_qg_active_question_context_hash_format CHECK (
        context_packet_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT m2_qg_active_question_fingerprint_format CHECK (
        source_fingerprint ~ '^[0-9a-f]{64}$'),
    CONSTRAINT m2_qg_active_question_not_self_superseding CHECK (
        supersedes IS NULL OR supersedes <> selection_id)
);

-- One successor per selection: the replacement chain cannot fork.
CREATE UNIQUE INDEX IF NOT EXISTS m2_qg_active_question_supersedes_key
    ON public.m2_qg_active_question (supersedes);

-- The scope is the *identity*, not a self-declared kind.
--
-- ``objective_kind`` alone was not enough: a writer could insert
-- ``objective_id = 'O1'`` while declaring the kind ADDITIONAL, and the kind CHECK
-- would pass. The additional-objective identity is ``proposal:<uuid>`` (the
-- contract-2.1 candidate), so requiring that shape makes a fixed objective
-- structurally impossible here rather than merely discouraged.
--
-- Added as a separate statement so the file stays idempotent: ``CREATE TABLE IF
-- NOT EXISTS`` cannot add a constraint to a table that already exists.
DO $scope$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint
                 WHERE conrelid = 'public.m2_qg_active_question'::regclass
                   AND conname = 'm2_qg_active_question_additional_identity') THEN
    ALTER TABLE public.m2_qg_active_question
      ADD CONSTRAINT m2_qg_active_question_additional_identity CHECK (
        objective_id ~ '^proposal:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$');
  END IF;
END
$scope$;

-- The live-row lookup, which runs on every generation-eligibility read.
CREATE INDEX IF NOT EXISTS m2_qg_active_question_live_idx
    ON public.m2_qg_active_question (assessment_id, objective_id);

CREATE INDEX IF NOT EXISTS m2_qg_active_question_candidate_idx
    ON public.m2_qg_active_question (candidate_id);

-- The cardinality invariant, enforced atomically.
CREATE OR REPLACE FUNCTION public.m2_qg_active_question_one_live()
RETURNS trigger
LANGUAGE plpgsql
AS $fn$
DECLARE
    live_id uuid;
BEGIN
    -- Serialise competing inserts for this objective across sessions. Transaction
    -- scoped: released on commit or rollback, so a refused insert holds no lock.
    PERFORM pg_advisory_xact_lock(
        hashtextextended(NEW.assessment_id::text || ':' || NEW.objective_id, 0));

    SELECT q.selection_id
      INTO live_id
      FROM public.m2_qg_active_question q
     WHERE q.assessment_id = NEW.assessment_id
       AND q.objective_id  = NEW.objective_id
       AND NOT EXISTS (SELECT 1
                         FROM public.m2_qg_active_question s
                        WHERE s.supersedes = q.selection_id)
     LIMIT 1;

    -- Allowed: no live selection, or this insert replaces exactly that one.
    IF live_id IS NOT NULL AND live_id IS DISTINCT FROM NEW.supersedes THEN
        RAISE EXCEPTION
            'QG_ACTIVE_QUESTION_EXISTS: objective % already has an active selected question %',
            NEW.objective_id, live_id
            USING ERRCODE = '23505',
                  HINT = 'Supersede the live selection explicitly, or withdraw it first.';
    END IF;

    RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS m2_qg_active_question_one_live ON public.m2_qg_active_question;
CREATE TRIGGER m2_qg_active_question_one_live
    BEFORE INSERT ON public.m2_qg_active_question
    FOR EACH ROW EXECUTE FUNCTION public.m2_qg_active_question_one_live();

-- Same append-only guarantee as every other M2 source record: a selection is a
-- record, and a replacement is a new row that supersedes it.
DROP TRIGGER IF EXISTS m2_qg_active_question_append_only ON public.m2_qg_active_question;
CREATE TRIGGER m2_qg_active_question_append_only
    BEFORE UPDATE OR DELETE ON public.m2_qg_active_question
    FOR EACH ROW EXECUTE FUNCTION public.m2_bcb_reject_mutation();

-- The live selection per objective, for reads. security_invoker so the caller's RLS
-- applies rather than the view owner's.
CREATE OR REPLACE VIEW public.m2_qg_active_question_current
WITH (security_invoker = true) AS
SELECT q.selection_id,
       q.assessment_id,
       q.objective_id,
       q.objective_kind,
       q.objective_decision_id,
       q.candidate_id,
       q.owner_user_id,
       q.confirmation_id,
       q.assessment_revision,
       q.context_id,
       q.context_packet_hash,
       q.source_fingerprint,
       q.selected_by,
       q.rationale,
       q.supersedes,
       q.recorded_at
  FROM public.m2_qg_active_question q
 WHERE NOT EXISTS (SELECT 1
                     FROM public.m2_qg_active_question s
                    WHERE s.supersedes = q.selection_id);

ALTER TABLE public.m2_qg_active_question ENABLE ROW LEVEL SECURITY;

DO $policy$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies
                 WHERE schemaname = 'public'
                   AND tablename = 'm2_qg_active_question'
                   AND policyname = 'owner_scope') THEN
    -- Identical shape to public.m2_qg_candidates.owner_scope.
    CREATE POLICY owner_scope ON public.m2_qg_active_question
      USING (owner_user_id = (NULLIF(current_setting('project1.actor_id', true), ''))::uuid)
      WITH CHECK (owner_user_id = (NULLIF(current_setting('project1.actor_id', true), ''))::uuid);
  END IF;
END
$policy$;

-- INSERT only. There is no UPDATE or DELETE grant on purpose: the table is
-- append-only, and a replacement is an INSERT that names its predecessor.
GRANT SELECT, INSERT ON public.m2_qg_active_question TO p1_m2_runtime;
GRANT SELECT, INSERT ON public.m2_qg_active_question TO sitewise_e2e;
GRANT SELECT ON public.m2_qg_active_question_current TO p1_m2_runtime;
GRANT SELECT ON public.m2_qg_active_question_current TO sitewise_e2e;

COMMIT;
