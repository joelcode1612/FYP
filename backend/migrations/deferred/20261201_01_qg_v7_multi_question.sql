-- QG V7 multi-question persistence — PROPOSED, NOT APPLIED.
--
-- Why a separate store instead of relaxing the legacy index
-- --------------------------------------------------------
-- The legacy table public.m2_qg_candidates enforces three independent
-- constraints that together make it unusable for a multi-question V7 batch:
--
--   1. m2_qg_candidates_one_unresolved_additional
--        UNIQUE (assessment_id, objective_id, confirmation_id, assessment_revision)
--        WHERE objective_id LIKE 'proposal:%'
--          AND candidate_state IN ('GENERATED','STRUCTURALLY_VALID','VALIDATED','UNDER_REVIEW')
--        -> at most ONE unresolved additional question per objective.
--   2. m2_qg_candidates_authority_present
--        CHECK (objective_admission_id IS NOT NULL OR objective_decision_id IS NOT NULL)
--        -> a candidate for a permanent objective with no admission row cannot exist.
--   3. qg_authorization_id NOT NULL REFERENCES m2_qg_authorizations
--        -> one authorization per row; a 12-question batch would need 12 rows
--           naming the same single-use authorization.
--
-- Dropping (1) would be a one-line change, but (2) and (3) would still refuse
-- the batch, and relaxing (2)/(3) would weaken the authority binding that
-- historical rows rely on. The minimum change that keeps every legacy guarantee
-- intact is therefore an additive store whose uniqueness is per question rather
-- than per objective, leaving m2_qg_candidates and its index untouched.
--
-- Concurrency: the unique keys below are the concurrency control. Two workers
-- racing on the same question cannot both commit; the second raises a unique
-- violation, which the writer converts into an idempotent "already exists".
--
-- History: nothing is updated in place except the single decision transition,
-- which an append-only trigger makes irreversible.

BEGIN;

CREATE TABLE public.m2_qg_v7_runs (
    run_id                uuid        PRIMARY KEY,
    assessment_id         uuid        NOT NULL REFERENCES public.m2_assessments(id),
    owner_user_id         uuid        NOT NULL,
    confirmation_id       uuid        NOT NULL REFERENCES public.m2_confirmation_snapshots(id),
    assessment_revision   integer     NOT NULL CHECK (assessment_revision >= 0),
    context_id            uuid        NOT NULL,
    context_packet_hash   char(64)    NOT NULL CHECK (context_packet_hash ~ '^[a-f0-9]{64}$'),
    bcb_fingerprint       char(64)    NOT NULL CHECK (bcb_fingerprint ~ '^[a-f0-9]{64}$'),
    instrument_id         uuid        NOT NULL REFERENCES public.m2_instrument_versions(id),
    instrument_version    text        NOT NULL,
    bank_fingerprint      char(64)    NOT NULL CHECK (bank_fingerprint ~ '^[a-f0-9]{64}$'),
    input_sha256          char(64)    NOT NULL CHECK (input_sha256 ~ '^[a-f0-9]{64}$'),
    output_sha256         char(64)    NOT NULL CHECK (output_sha256 ~ '^[a-f0-9]{64}$'),
    prompt_version        text        NOT NULL,
    prompt_sha256         char(64)    NOT NULL CHECK (prompt_sha256 ~ '^[a-f0-9]{64}$'),
    qg_authorization_id   uuid        NOT NULL REFERENCES public.m2_qg_authorizations(authorization_id),
    execution_mode        text        NOT NULL CHECK (execution_mode IN ('LIVE','SIMULATED','DETERMINISTIC')),
    model_provider        text        NOT NULL,
    model_requested       text        NOT NULL,
    model_returned        text,
    contract_version      text        NOT NULL,
    input_adapter_version text        NOT NULL,
    receipt_json          jsonb       NOT NULL,
    created_at            timestamptz NOT NULL DEFAULT now(),
    -- One authorization is single-use, so it can back at most one run.
    CONSTRAINT m2_qg_v7_runs_authorization_once UNIQUE (qg_authorization_id)
);

CREATE TABLE public.m2_qg_v7_questions (
    question_row_id     uuid        PRIMARY KEY,
    run_id              uuid        NOT NULL REFERENCES public.m2_qg_v7_runs(run_id),
    assessment_id       uuid        NOT NULL REFERENCES public.m2_assessments(id),
    owner_user_id       uuid        NOT NULL,
    confirmation_id     uuid        NOT NULL REFERENCES public.m2_confirmation_snapshots(id),
    assessment_revision integer     NOT NULL CHECK (assessment_revision >= 0),
    objective_id        text        NOT NULL CHECK (objective_id ~ '^(O0[1-6]|AO0[1-7])$'),
    temp_key            text        NOT NULL CHECK (temp_key ~ '^TMP_[A-Z0-9_]{1,48}$'),
    question_sha256     char(64)    NOT NULL CHECK (question_sha256 ~ '^[a-f0-9]{64}$'),
    question_json       jsonb       NOT NULL,
    state               text        NOT NULL DEFAULT 'UNDER_REVIEW'
                        CHECK (state IN ('UNDER_REVIEW','APPROVED','REJECTED')),
    decided_by          uuid,
    decided_at          timestamptz,
    decision_note       text,
    created_at          timestamptz NOT NULL DEFAULT now(),
    -- A decision is a triple or nothing.
    CONSTRAINT m2_qg_v7_questions_decision_complete CHECK (
        (state = 'UNDER_REVIEW' AND decided_by IS NULL AND decided_at IS NULL)
     OR (state <> 'UNDER_REVIEW' AND decided_by IS NOT NULL AND decided_at IS NOT NULL)),
    -- Concurrency: two workers cannot both insert the same temporary key in one
    -- run, nor the same question body twice in one confirmed revision.
    CONSTRAINT m2_qg_v7_questions_run_key UNIQUE (run_id, temp_key),
    CONSTRAINT m2_qg_v7_questions_body_once UNIQUE
        (assessment_id, confirmation_id, assessment_revision, question_sha256)
);

CREATE INDEX m2_qg_v7_questions_objective_idx
    ON public.m2_qg_v7_questions (assessment_id, objective_id, created_at);

CREATE OR REPLACE FUNCTION public.m2_qg_v7_questions_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'QG_V7_QUESTION_APPEND_ONLY' USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.run_id <> OLD.run_id
       OR NEW.assessment_id <> OLD.assessment_id
       OR NEW.confirmation_id <> OLD.confirmation_id
       OR NEW.assessment_revision <> OLD.assessment_revision
       OR NEW.objective_id <> OLD.objective_id
       OR NEW.temp_key <> OLD.temp_key
       OR NEW.question_sha256 <> OLD.question_sha256
       OR NEW.question_json <> OLD.question_json THEN
        RAISE EXCEPTION 'QG_V7_QUESTION_IMMUTABLE' USING ERRCODE = 'restrict_violation';
    END IF;
    IF OLD.state <> 'UNDER_REVIEW' THEN
        -- A decision is taken once. Changing it would rewrite review history.
        RAISE EXCEPTION 'QG_V7_QUESTION_ALREADY_DECIDED' USING ERRCODE = 'restrict_violation';
    END IF;
    IF NEW.state = 'UNDER_REVIEW' THEN
        RAISE EXCEPTION 'QG_V7_QUESTION_NO_TRANSITION' USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER m2_qg_v7_questions_guard
    BEFORE UPDATE OR DELETE ON public.m2_qg_v7_questions
    FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_questions_guard();

CREATE OR REPLACE FUNCTION public.m2_qg_v7_runs_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'QG_V7_RUN_APPEND_ONLY' USING ERRCODE = 'restrict_violation';
END $$;

CREATE TRIGGER m2_qg_v7_runs_append_only
    BEFORE UPDATE OR DELETE ON public.m2_qg_v7_runs
    FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();

-- Row level security mirrors m2_qg_candidates: the owner of the assessment, via
-- the project1.actor_id GUC the restricted principal already sets.
ALTER TABLE public.m2_qg_v7_runs      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.m2_qg_v7_runs      FORCE  ROW LEVEL SECURITY;
ALTER TABLE public.m2_qg_v7_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.m2_qg_v7_questions FORCE  ROW LEVEL SECURITY;

CREATE POLICY owned_runs ON public.m2_qg_v7_runs
    USING (EXISTS (SELECT 1 FROM public.m2_assessments a
                    WHERE a.id = m2_qg_v7_runs.assessment_id
                      AND a.owner_user_id = project1_actor()))
    WITH CHECK (owner_user_id = project1_actor()
                AND EXISTS (SELECT 1 FROM public.m2_assessments a
                             WHERE a.id = m2_qg_v7_runs.assessment_id
                               AND a.owner_user_id = project1_actor()));

CREATE POLICY owned_questions ON public.m2_qg_v7_questions
    USING (EXISTS (SELECT 1 FROM public.m2_assessments a
                    WHERE a.id = m2_qg_v7_questions.assessment_id
                      AND a.owner_user_id = project1_actor()))
    WITH CHECK (owner_user_id = project1_actor()
                AND EXISTS (SELECT 1 FROM public.m2_assessments a
                             WHERE a.id = m2_qg_v7_questions.assessment_id
                               AND a.owner_user_id = project1_actor()));

-- Privileges: the six runtime roles are super=F bypassrls=F CREATE=F, so new
-- tables are invisible to them until granted. These are the minimum statements;
-- they are part of the approval request, not something an agent grants itself.
GRANT SELECT, INSERT           ON public.m2_qg_v7_runs      TO p1_m2_runtime;
GRANT SELECT, INSERT, UPDATE   ON public.m2_qg_v7_questions TO p1_m2_runtime;
GRANT SELECT                   ON public.m2_qg_v7_runs      TO p1ai_engine;
GRANT SELECT                   ON public.m2_qg_v7_questions TO p1ai_engine;

COMMIT;

-- ROLLBACK (only while both tables are empty; a populated append-only store is
-- evidence and must not be dropped to undo a defect):
-- BEGIN;
--   DROP TRIGGER IF EXISTS m2_qg_v7_questions_guard ON public.m2_qg_v7_questions;
--   DROP TRIGGER IF EXISTS m2_qg_v7_runs_append_only ON public.m2_qg_v7_runs;
--   DROP FUNCTION IF EXISTS public.m2_qg_v7_questions_guard();
--   DROP FUNCTION IF EXISTS public.m2_qg_v7_runs_append_only();
--   DROP TABLE IF EXISTS public.m2_qg_v7_questions;
--   DROP TABLE IF EXISTS public.m2_qg_v7_runs;
-- COMMIT;
