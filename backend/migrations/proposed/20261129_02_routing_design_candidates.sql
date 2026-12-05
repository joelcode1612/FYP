-- Adaptive questionnaire design: persist admitted candidates, adopted rules and
-- the lifecycle history that connects them.
--
-- Status: PROPOSED. Not applied to the authoritative database. Applying it is an
-- owner step. This file was EXTENDED before ever being applied — the earlier
-- version held only the candidate table, and stacking ALTER statements onto an
-- unapplied migration would obscure what the schema is meant to be. There is no
-- historical row to preserve, so there is no migration to be compatible with.
--
-- Why three tables and not one
-- ----------------------------
--   routing_design_candidates  what the model proposed, and what was found wrong
--                              with it. Append-mostly; one row per candidate.
--   routing_design_rules       what a reviewer ADOPTED. A rule is not a
--                              candidate: it binds to an assessment revision, an
--                              objective, a question version and a set of
--                              stimulus versions, and it can be superseded.
--   routing_design_events      every status transition, append-only. A status
--                              column says where a row is; this says how it got
--                              there, which is what a reviewer needs.
--
-- The safeguards are CHECK constraints on purpose
-- -----------------------------------------------
-- Each is enforced by the database, not only by the service:
--
--   * publication_state and fielding_state can never be anything but 'DISABLED'.
--   * An ABSTAIN_NEEDS_REVIEW candidate can never reach 'ADOPTED'.
--   * 'ADOPTED' requires semantic_state = 'VALID'. An unresolved causal claim is
--     not an adoptable one.
--   * 'ADOPTED' cannot exist without a named principal, a timestamp and a receipt.
--   * 'ADOPTED' cannot exist without an assessment, revision, objective, question
--     and question version — an adopted rule that does not say what it applies to
--     is not a rule, it is a sentence.
--   * At most one ACTIVE rule per (assessment, question). Two active rules for
--     one question is a conflict, and the database refuses it rather than leaving
--     the engine to pick one.
--   * A TEST ONLY rule is marked in the column *and* in its receipt, in both
--     directions, so a fixture cannot be read as a scientific adoption.
--
-- No backfill, deliberately. There is no earlier table to migrate from, and the
-- candidates recorded in round 4 are written by the harness under its own call
-- identity; inventing rows for them here would claim a persistence event that
-- did not happen.

BEGIN;
SET LOCAL lock_timeout = '5s';

-- The same explicit-target guard the CQ schema uses: a migration that does not
-- know which database it is running against is a migration that can run against
-- the wrong one.
DO $$ BEGIN
  IF current_setting('project1.rd_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.rd_migration_receipt', true), '') IS NULL
     OR coalesce(current_setting('project1.rd_migration_sha256', true), '') !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'Explicit target, operator receipt and verified migration hash required';
  END IF;
END $$;

CREATE SCHEMA IF NOT EXISTS project1;

CREATE TABLE IF NOT EXISTS project1.rd_schema_migrations (
    version            text PRIMARY KEY,
    migration_sha256   varchar(64) NOT NULL,
    receipt            text NOT NULL,
    created_at         timestamptz NOT NULL DEFAULT now()
);

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM project1.rd_schema_migrations
              WHERE version = '20261129_02'
                AND migration_sha256 <> current_setting('project1.rd_migration_sha256')) THEN
    RAISE EXCEPTION 'Recorded migration hash differs';
  END IF;
END $$;

-- ---------------------------------------------------------------------------
-- Candidates
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS project1.routing_design_candidates (
    id                      uuid        PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Provenance. Copied from the dispatch evidence record so a stored candidate
    -- can be traced to one provider call without the evidence file being present.
    call_id                 text        NOT NULL,
    configuration_id        text        NOT NULL,
    candidate_id            text        NOT NULL,
    contract_version        text        NOT NULL,
    prompt_version          text        NOT NULL,
    prompt_fingerprint      text        NOT NULL,
    context_digest          text        NOT NULL,
    request_sha256          text        NOT NULL,
    source                  text        NOT NULL DEFAULT 'CLOUD_PROVIDER',
    answer_origin           text        NOT NULL DEFAULT 'CLOUD_PROVIDER',

    -- Binding. Nullable because an evaluation candidate is not produced for a
    -- live assessment; an ADOPTED candidate is required to have them (see the
    -- adoption_binding_chk constraint below).
    assessment_id           uuid,
    assessment_revision     integer,
    business_context_id     text,
    objective_id            text,
    question_id             text,
    question_version        text,

    -- The candidate itself. `payload` is jsonb because the contract is versioned
    -- and a 1.3 shape must be storable without a migration; contract_version is
    -- what a reader uses to know which shape to expect. The four extracted
    -- columns exist so the engine and the reviewer can query without parsing.
    decision                text        NOT NULL,
    payload                 jsonb       NOT NULL,
    conditions              jsonb       NOT NULL DEFAULT '[]'::jsonb,
    logical_operator        text        NOT NULL DEFAULT 'ALL',
    routing_effects         jsonb       NOT NULL DEFAULT '[]'::jsonb,
    presentation            jsonb       NOT NULL DEFAULT '{}'::jsonb,
    -- A hash of conditions + operator + effects. Used for currentness: if the
    -- rule's meaning changes, the fingerprint changes, and an adoption that
    -- referred to the old meaning is stale rather than silently reused.
    rule_fingerprint        varchar(64) NOT NULL,

    -- Findings, stored so a reviewer reads the same defects the validator saw.
    validation_findings     jsonb       NOT NULL DEFAULT '[]'::jsonb,
    semantic_state          text        NOT NULL DEFAULT 'UNRESOLVED',
    reference_rule_id       text,
    reference_outcome       text,
    reference_match         boolean,

    -- Review and adoption.
    status                  text        NOT NULL DEFAULT 'CANDIDATE',
    owner_review_required   boolean     NOT NULL DEFAULT TRUE,
    scientifically_reviewed boolean     NOT NULL DEFAULT FALSE,
    reviewed_by             text,
    reviewed_at             timestamptz,
    review_receipt          text,
    adopted_by              text,
    adopted_at              timestamptz,
    adoption_receipt        text,

    -- Held disabled for this programme.
    publication_state       text        NOT NULL DEFAULT 'DISABLED',
    fielding_state          text        NOT NULL DEFAULT 'DISABLED',

    pretest_evidence        jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at              timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT rd_candidates_decision_chk
        CHECK (decision IN ('PROPOSE', 'ABSTAIN_NEEDS_REVIEW')),

    CONSTRAINT rd_candidates_status_chk
        CHECK (status IN ('CANDIDATE', 'UNDER_REVIEW', 'ADOPTED',
                          'REJECTED', 'WITHDRAWN', 'SUPERSEDED', 'STALE')),

    CONSTRAINT rd_candidates_semantic_state_chk
        CHECK (semantic_state IN ('VALID', 'UNRESOLVED', 'INVALID')),

    CONSTRAINT rd_candidates_publication_disabled_chk
        CHECK (publication_state = 'DISABLED'),

    CONSTRAINT rd_candidates_fielding_disabled_chk
        CHECK (fielding_state = 'DISABLED'),

    -- An abstention has no design, so it cannot be adopted.
    CONSTRAINT rd_candidates_abstain_not_adoptable_chk
        CHECK (decision <> 'ABSTAIN_NEEDS_REVIEW' OR status <> 'ADOPTED'),

    -- Adoption requires a *resolved* semantic finding, not merely the absence of
    -- a disqualifying one. 'UNRESOLVED' means the causal claim has not been
    -- determined; adopting it would put a rule in front of respondents whose
    -- scientific status nobody established. Written as an equality so that a
    -- future third state cannot silently become adoptable by default.
    CONSTRAINT rd_candidates_semantics_resolved_to_adopt_chk
        CHECK (status <> 'ADOPTED' OR semantic_state = 'VALID'),

    -- Adoption is a recorded act with a principal and a receipt, or it is not
    -- adoption. Retiring an adopted candidate keeps its complete historical
    -- receipt: the repository's COALESCE update deliberately never erases it.
    -- Partial receipts or receipts attached to pre-adoption states are refused.
    CONSTRAINT rd_candidates_adoption_evidence_chk
        CHECK ((status <> 'ADOPTED'
                AND adopted_by IS NULL AND adopted_at IS NULL
                AND adoption_receipt IS NULL)
               OR
               (status IN ('ADOPTED', 'SUPERSEDED', 'WITHDRAWN', 'STALE')
                AND adopted_by IS NOT NULL AND adopted_at IS NOT NULL
                AND adoption_receipt IS NOT NULL
                AND length(btrim(adoption_receipt)) >= 8)),

    -- An adopted rule must say what it applies to. Without this, "adopted" would
    -- be a status with no binding, and the engine could not tell what to apply.
    CONSTRAINT rd_candidates_adoption_binding_chk
        CHECK (status <> 'ADOPTED' OR
               (assessment_id IS NOT NULL AND assessment_revision IS NOT NULL
                AND business_context_id IS NOT NULL AND objective_id IS NOT NULL
                AND question_id IS NOT NULL AND question_version IS NOT NULL)),

    -- Review evidence has the same shape as adoption evidence: a named reviewer
    -- and a receipt. Required for every status that means a reviewer acted.
    -- One-way on purpose: SUPERSEDED, WITHDRAWN and STALE can follow a review, so
    -- review evidence may exist without one of these statuses, but these statuses
    -- cannot exist without it.
    CONSTRAINT rd_candidates_review_evidence_chk
        CHECK (status NOT IN ('UNDER_REVIEW', 'ADOPTED', 'REJECTED')
               OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL
                   AND review_receipt IS NOT NULL)),

    CONSTRAINT rd_candidates_fingerprint_chk
        CHECK (rule_fingerprint ~ '^[0-9a-f]{64}$'),

    CONSTRAINT rd_candidates_call_candidate_uniq
        UNIQUE (call_id, candidate_id)
);

-- ---------------------------------------------------------------------------
-- Adopted rules
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS project1.routing_design_rules (
    id                      uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id            uuid        NOT NULL
                            REFERENCES project1.routing_design_candidates(id),

    -- The binding. Every column here is part of what makes the rule current.
    assessment_id           uuid        NOT NULL,
    assessment_revision     integer     NOT NULL,
    business_context_id     text        NOT NULL,
    objective_id            text        NOT NULL,
    question_id             text        NOT NULL,
    question_version        text        NOT NULL,
    -- The stimulus versions the rule depends on, so a new menu version makes the
    -- rule stale rather than silently applying to a stimulus it never saw.
    stimulus_versions       jsonb       NOT NULL DEFAULT '{}'::jsonb,

    conditions              jsonb       NOT NULL,
    logical_operator        text        NOT NULL,
    effect                  text        NOT NULL,
    measurement_implications text       NOT NULL DEFAULT '',

    -- Hash over every currentness input. Recomputed at read time; a mismatch is
    -- STALE, and a stale rule is never applied.
    binding_fingerprint     varchar(64) NOT NULL,

    status                  text        NOT NULL DEFAULT 'ACTIVE',
    adopted_by              text        NOT NULL,
    adopted_at              timestamptz NOT NULL DEFAULT now(),
    adoption_receipt        text        NOT NULL,

    -- A TEST ONLY rule exists so the runtime can be exercised without an accepted
    -- design. It is never a scientific adoption, and the report layer must not be
    -- able to present one as an applied adaptive rule.
    is_test_only            boolean     NOT NULL DEFAULT false,

    superseded_by           uuid        REFERENCES project1.routing_design_rules(id),
    created_at              timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT rd_rules_status_chk
        CHECK (status IN ('ACTIVE', 'SUPERSEDED', 'WITHDRAWN', 'STALE')),

    CONSTRAINT rd_rules_effect_chk
        CHECK (effect IN ('ADMIT', 'WITHHOLD')),

    CONSTRAINT rd_rules_receipt_chk
        CHECK (length(btrim(adoption_receipt)) >= 8),

    -- The marker and the receipt must agree in both directions. A test rule with
    -- a scientific-looking receipt is a fixture that can be mistaken for an
    -- adoption; a real adoption carrying the marker is hidden from the report.
    -- Parenthesised because '=' and 'LIKE' share a precedence class and would
    -- otherwise associate left, comparing a boolean to a string.
    CONSTRAINT rd_rules_test_only_marker_chk
        CHECK (is_test_only = (adoption_receipt LIKE 'TESTONLY-%')),

    CONSTRAINT rd_rules_fingerprint_chk
        CHECK (binding_fingerprint ~ '^[0-9a-f]{64}$'),

    CONSTRAINT rd_rules_superseded_chk
        CHECK ((status = 'SUPERSEDED') = (superseded_by IS NOT NULL))
);

-- At most one ACTIVE rule per question per assessment. Two active rules for one
-- question is a conflict the engine would otherwise have to resolve silently.
CREATE UNIQUE INDEX IF NOT EXISTS rd_rules_one_active_per_question
    ON project1.routing_design_rules (assessment_id, question_id)
    WHERE status = 'ACTIVE';

-- ---------------------------------------------------------------------------
-- Lifecycle history
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS project1.routing_design_events (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id    uuid        NOT NULL
                    REFERENCES project1.routing_design_candidates(id),
    from_status     text,
    to_status       text        NOT NULL,
    actor           text        NOT NULL,
    receipt         text        NOT NULL,
    detail          jsonb       NOT NULL DEFAULT '{}'::jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT rd_events_from_status_chk
        CHECK (from_status IS NULL OR from_status IN
               ('CANDIDATE', 'UNDER_REVIEW', 'ADOPTED', 'REJECTED',
                'WITHDRAWN', 'SUPERSEDED', 'STALE')),

    CONSTRAINT rd_events_to_status_chk
        CHECK (to_status IN ('CANDIDATE', 'UNDER_REVIEW', 'ADOPTED', 'REJECTED',
                             'WITHDRAWN', 'SUPERSEDED', 'STALE'))
);

CREATE INDEX IF NOT EXISTS rd_events_candidate_idx
    ON project1.routing_design_events (candidate_id, created_at);

-- Append-only. A lifecycle record that can be edited is not a record.
CREATE OR REPLACE FUNCTION project1.rd_immutable_record()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'routing design lifecycle history is append-only';
END $$;

DROP TRIGGER IF EXISTS rd_events_append_only ON project1.routing_design_events;
CREATE TRIGGER rd_events_append_only
    BEFORE UPDATE OR DELETE ON project1.routing_design_events
    FOR EACH ROW EXECUTE FUNCTION project1.rd_immutable_record();

-- ---------------------------------------------------------------------------
-- Indexes and comments
-- ---------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS rd_candidates_status_idx
    ON project1.routing_design_candidates (status, owner_review_required);

CREATE INDEX IF NOT EXISTS rd_candidates_call_idx
    ON project1.routing_design_candidates (call_id);

CREATE INDEX IF NOT EXISTS rd_candidates_assessment_idx
    ON project1.routing_design_candidates (assessment_id, question_id)
    WHERE assessment_id IS NOT NULL;

COMMENT ON TABLE project1.routing_design_candidates IS
    'Admitted routing-design candidates from a synthetic evaluation. Not published, not fielded.';
COMMENT ON COLUMN project1.routing_design_candidates.status IS
    'Review lifecycle. CANDIDATE is the only status the harness may write; every later status requires a named principal.';
COMMENT ON COLUMN project1.routing_design_candidates.rule_fingerprint IS
    'sha256 over conditions, operator and effects. A change here means the rule means something different.';
COMMENT ON COLUMN project1.routing_design_candidates.semantic_state IS
    'VALID, UNRESOLVED (a finding that is not a disqualification) or INVALID (wrong construct or unclassified fact).';
COMMENT ON TABLE project1.routing_design_rules IS
    'Adopted routing rules, bound to an assessment revision and question version. Stale rules are never applied.';
COMMENT ON TABLE project1.routing_design_events IS
    'Append-only lifecycle history. The status column says where a candidate is; this says how it got there.';

-- ---------------------------------------------------------------------------
-- Privileges and row-level security
-- ---------------------------------------------------------------------------
-- RLS is enabled and PUBLIC is revoked, so no role other than the application
-- role can read these tables at all. Per-row ownership (which entrepreneur owns
-- which assessment) is enforced in the API, where the authenticated principal is
-- available; the database control here is which role may touch the tables, which
-- is the part the database can actually decide.

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['routing_design_candidates', 'routing_design_rules',
                           'routing_design_events'] LOOP
    EXECUTE format('ALTER TABLE project1.%I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('REVOKE ALL ON project1.%I FROM PUBLIC', t);
  END LOOP;
END $$;

DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sitewise_e2e') THEN
    -- USAGE on the schema, not only privileges on the tables. Without it every
    -- statement fails with "permission denied for schema project1" before the
    -- table grant is ever consulted, and the migration would look correct while
    -- the application could not reach a single row it had just been granted.
    GRANT USAGE ON SCHEMA project1 TO sitewise_e2e;

    GRANT SELECT, INSERT, UPDATE ON project1.routing_design_candidates TO sitewise_e2e;
    GRANT SELECT, INSERT, UPDATE ON project1.routing_design_rules TO sitewise_e2e;
    GRANT SELECT, INSERT ON project1.routing_design_events TO sitewise_e2e;
    GRANT SELECT ON project1.rd_schema_migrations TO sitewise_e2e;

    DROP POLICY IF EXISTS rd_candidates_app ON project1.routing_design_candidates;
    CREATE POLICY rd_candidates_app ON project1.routing_design_candidates
        TO sitewise_e2e USING (true) WITH CHECK (true);

    DROP POLICY IF EXISTS rd_rules_app ON project1.routing_design_rules;
    CREATE POLICY rd_rules_app ON project1.routing_design_rules
        TO sitewise_e2e USING (true) WITH CHECK (true);

    DROP POLICY IF EXISTS rd_events_app ON project1.routing_design_events;
    CREATE POLICY rd_events_app ON project1.routing_design_events
        TO sitewise_e2e USING (true) WITH CHECK (true);
  END IF;
END $$;

INSERT INTO project1.rd_schema_migrations (version, migration_sha256, receipt)
VALUES ('20261129_02',
        current_setting('project1.rd_migration_sha256'),
        current_setting('project1.rd_migration_receipt'))
ON CONFLICT (version) DO NOTHING;

COMMIT;
