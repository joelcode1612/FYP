-- CP-INT-01a: durable, sanitized diagnostics for a rejected candidate validation.
--
-- The gap this closes
--   `BDJEngine.review` catches `(ValidationError, WorkflowHeld)` at checkpoint 4
--   and returns a result whose only record of the refusal is the closed code
--   `CANDIDATE_VALIDATION_FAILED`. `pydantic.ValidationError` carries exactly the
--   information needed to repair the prompt or the projection -- a per-error
--   `type` and a `loc` field path -- and all of it was discarded. The result was
--   a refusal an operator could not act on.
--
--   Measured 2026-11-29: assessment 1ec3e873 revision 36, result
--   31da9bbc-c609-5a48-8401-53fa3560cd5c, `review_outcome='rejected'`,
--   `validation_status='invalid'`, `finding_count=0`, and
--   `bdj_result_validations.detail='CANDIDATE_VALIDATION_FAILED'` -- no field, no
--   reason, no count. `result_payload` is NULL and `bdj_raw_responses` has no row
--   (no call site ever passes `raw_output`), so the cause was unrecoverable by any
--   means. That is why this table exists before another provider attempt.
--
-- What is stored, and what is deliberately not
--   Stored: the structural facts of the refusal.
--     * `stage`      -- 'MODEL_OUTPUT' (pydantic shape) or 'GROUNDING' (our own
--                       closed refusal codes). Two stages, because a shape error
--                       and a grounding error need different repairs.
--     * `error_type` -- pydantic's own `type` code (`missing`, `string_too_short`,
--                       `literal_error`, ...) or, for the grounding stage, the
--                       `WorkflowHeld` code. Both are closed vocabularies.
--     * `field_path` -- the `loc` tuple joined with '.', e.g.
--                       `issues.0.source_refs.1.item_key`. Field names and list
--                       indices only.
--     * `detail_code`-- the refusal code the caller already sees.
--     * `ordinal`    -- position in the error list, so order is preserved without
--                       relying on insertion order.
--
--   NOT stored, on purpose:
--     * pydantic's `msg`. It interpolates input values, so it can echo the
--       model's own text -- which is exactly the content this system refuses to
--       retain outside custody.
--     * pydantic's `input` / `ctx`. Same reason, worse.
--     * any quoted declaration span, finding text or business wording.
--   `field_path` is additionally constrained below to a character class that
--   cannot carry free text, so a hostile or malformed `loc` cannot smuggle
--   content through it. The writer sanitizes further (see
--   `validation_diagnostics.sanitize`).
--
-- Why a separate table and not a column on bdj_result_validations
--   `bdj_result_validations` is one row per *check*, and its `detail` column is
--   documented as a closed code with no payload. A refusal can carry many
--   individual errors, so the cardinality is 1:N. Adding an array column would
--   have changed the meaning of an existing contract to hold data it was
--   designed to exclude.
--
-- Idempotent: CREATE TABLE / INDEX / POLICY are guarded, so re-running is a no-op.
-- No existing row is rewritten. No existing table is altered.
-- Rollback: 20261129_02_bdj_validation_diagnostics_rollback.sql

BEGIN;

CREATE TABLE IF NOT EXISTS project1_ai.bdj_validation_diagnostics (
    result_id      uuid    NOT NULL
                   REFERENCES project1_ai.bdj_results(result_id),
    owner_user_id  uuid    NOT NULL,
    check_no       integer NOT NULL,
    ordinal        integer NOT NULL,
    stage          text    NOT NULL,
    error_type     text    NOT NULL,
    field_path     text,
    detail_code    text,
    created_at     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT bdj_validation_diagnostics_pkey
        PRIMARY KEY (result_id, ordinal),
    -- Two stages only. A third would need a decision, not an edit.
    CONSTRAINT bdj_validation_diagnostics_stage_check
        CHECK (stage IN ('MODEL_OUTPUT', 'GROUNDING')),
    CONSTRAINT bdj_validation_diagnostics_ordinal_check
        CHECK (ordinal >= 0 AND ordinal < 200),
    CONSTRAINT bdj_validation_diagnostics_check_no_check
        CHECK (check_no >= 1 AND check_no <= 99),
    -- Closed vocabularies. Pydantic type codes and our refusal codes are both
    -- upper/lower snake or dotted identifiers; nothing else is admitted.
    CONSTRAINT bdj_validation_diagnostics_error_type_check
        CHECK (error_type ~ '^[A-Za-z][A-Za-z0-9_.:-]{0,63}$'),
    -- Structural path only: identifiers, digits, dots, brackets, hyphens. No
    -- spaces, no quotes, no punctuation that could carry a sentence.
    CONSTRAINT bdj_validation_diagnostics_field_path_check
        CHECK (field_path IS NULL OR field_path ~ '^[A-Za-z0-9_.\[\]-]{0,200}$'),
    CONSTRAINT bdj_validation_diagnostics_detail_code_check
        CHECK (detail_code IS NULL OR detail_code ~ '^[A-Z][A-Z0-9_]{0,63}$')
);

CREATE INDEX IF NOT EXISTS ix_bdj_validation_diagnostics_result
    ON project1_ai.bdj_validation_diagnostics (result_id, stage, ordinal);

ALTER TABLE project1_ai.bdj_validation_diagnostics ENABLE ROW LEVEL SECURITY;

-- Mirror the sibling posture exactly: owner-scoped writes, plus the technical
-- audit read that every other result satellite already grants.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies
                    WHERE schemaname='project1_ai'
                      AND tablename='bdj_validation_diagnostics'
                      AND policyname='owner_scope') THEN
        CREATE POLICY owner_scope ON project1_ai.bdj_validation_diagnostics
            FOR ALL
            USING (owner_user_id =
                   (NULLIF(current_setting('project1.actor_id', true), ''))::uuid);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies
                    WHERE schemaname='project1_ai'
                      AND tablename='bdj_validation_diagnostics'
                      AND policyname='technical_audit_read') THEN
        CREATE POLICY technical_audit_read ON project1_ai.bdj_validation_diagnostics
            FOR SELECT USING (true);
    END IF;
END $$;

-- Append-only, like its siblings: the runtime inserts and reads, never rewrites.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'p1ai_runtime') THEN
        GRANT SELECT, INSERT ON project1_ai.bdj_validation_diagnostics TO p1ai_runtime;
    END IF;
END $$;

COMMIT;
