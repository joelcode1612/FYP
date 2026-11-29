-- DD-149: one narrowly scoped, owner-authorised recovery exception.
--
-- Why this exists
-- ---------------
-- Objective O3 (proposal 91d9da52) spent its single attempt (authorization
-- 6901eae4) and its single permitted recovery (authorization 64412bbe) on two
-- identified *server-side* defects, not on a model answer or a research
-- judgement:
--
--   * DD-146 — the generation stimulus was not derived from the confirmed
--     packet, so the attempt was refused before dispatch with
--     REQUIRED_STIMULUS_NOT_INVENTED even though M2V2-14 records the product,
--     size and price.
--   * DD-147 — a structurally complete ``fixed_measurement`` carrying no
--     contract-2.0 projection failed ``len(response_codes) < 2`` and raised
--     QG_RESPONSE_CODING_DRIFT *after* a paid dispatch.
--
-- Both defects are fixed on the live path (``qg_fixed_options.project_option_set``
-- and ``qg_binding.resolve_authorized`` -> ``measurement_stimulus.from_packet``).
-- The owner therefore authorised exactly ONE further attempt.
--
-- What this is NOT
-- ----------------
--   * not a global disable of ``QG_RECOVERY_CHAIN_REFUSED``;
--   * not an unlimited retry mechanism;
--   * not a reset, deletion or re-spend of either historical authorization.
--
-- The general rule — a recovery of a recovery is refused — is unchanged. This
-- table records a single, named, revocable exception keyed to ONE prior
-- authorization for ONE objective.
--
-- How the exception stays bounded
-- -------------------------------
--   * at most one active row per prior authorization (partial unique index);
--   * ``max_additional_attempts = 1`` (CHECK) — the exception can never mean two;
--   * the recovery it funds is still addressed by the deterministic
--     ``uuid5('recovery:<prior>')`` request id, and ``uq_qg_auth_request`` keeps
--     that to one row;
--   * the funded row is itself a recovery, so any further recovery of it meets
--     QG_RECOVERY_CHAIN_REFUSED unless another exception names it — none does.
--
-- Revocation (reversibility without dropping history):
--   UPDATE public.m2_qg_recovery_exceptions
--      SET revoked_at = now(), revoked_reason = '...'
--    WHERE prior_authorization_id = '<prior>' AND revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS public.m2_qg_recovery_exceptions (
    exception_id            uuid         PRIMARY KEY DEFAULT gen_random_uuid(),
    assessment_id           uuid         NOT NULL,
    objective_id            varchar(64)  NOT NULL
        CHECK (length(btrim(objective_id)) > 0),
    objective_decision_id   uuid         NOT NULL,
    -- The spent attempt whose chain is otherwise closed. The exception is a
    -- property of this exact row, never of "the objective" in general.
    prior_authorization_id  uuid         NOT NULL
        REFERENCES public.m2_qg_authorizations (authorization_id),
    authorized_by           uuid         NOT NULL,
    authorized_at           timestamptz  NOT NULL DEFAULT now(),
    reason                  text         NOT NULL
        CHECK (length(btrim(reason)) > 0),
    -- Exactly one further attempt. A value other than 1 is a different policy,
    -- which must be a new contract rather than a row in this table.
    max_additional_attempts integer      NOT NULL DEFAULT 1
        CHECK (max_additional_attempts = 1),
    revoked_at              timestamptz,
    revoked_reason          text,
    created_at              timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT ck_qg_recovery_exception_revocation
        CHECK ((revoked_at IS NULL) = (revoked_reason IS NULL))
);

COMMENT ON TABLE public.m2_qg_recovery_exceptions IS
  'Owner-authorised, narrowly scoped exception to the one-recovery-per-attempt '
  'rule. Each row names the spent prior authorization it applies to, one '
  'objective, the owner who authorised it and why. At most one active row per '
  'prior attempt. Never a global policy change; revocable; historical attempts '
  'untouched.';

CREATE UNIQUE INDEX IF NOT EXISTS uq_qg_recovery_exception_active
    ON public.m2_qg_recovery_exceptions (prior_authorization_id)
    WHERE revoked_at IS NULL;

CREATE INDEX IF NOT EXISTS ix_qg_recovery_exception_scope
    ON public.m2_qg_recovery_exceptions
       (assessment_id, objective_id, objective_decision_id);

ALTER TABLE public.m2_qg_recovery_exceptions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.m2_qg_recovery_exceptions FROM PUBLIC;

DROP POLICY IF EXISTS owner_scope ON public.m2_qg_recovery_exceptions;
CREATE POLICY owner_scope ON public.m2_qg_recovery_exceptions
  USING (authorized_by = nullif(current_setting('project1.actor_id', true), '')::uuid)
  WITH CHECK (authorized_by = nullif(current_setting('project1.actor_id', true), '')::uuid);

-- The generation path only ever reads this table. Insertion is an owner /
-- operator act performed under the migration or an explicitly privileged
-- session, not something the runtime principal may do.
DO $grant$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'p1_m2_runtime') THEN
    GRANT SELECT ON public.m2_qg_recovery_exceptions TO p1_m2_runtime;
  END IF;
END
$grant$;

REVOKE DELETE, TRUNCATE ON public.m2_qg_recovery_exceptions FROM PUBLIC;

-- ---------------------------------------------------------------------------
-- Seed: the single exception the owner authorised for O3.
--
-- Guarded on the prior row actually existing, being spent, and describing the
-- same objective and approval. On a cluster without that history the block is a
-- no-op, so the migration is safe to apply anywhere.
-- ---------------------------------------------------------------------------
DO $seed$
DECLARE
    v_prior        uuid := '64412bbe-477a-4ff1-8200-34e7296a682c';
    v_assessment   uuid := '1ec3e873-265d-4c45-a4ed-1a121bfd66c5';
    v_objective    text := 'O3';
    v_decision     uuid := '971f364f-d280-4b22-8621-6f75bce6ae84';
    v_owner        uuid := '32ef694a-69b0-4863-a77f-b9cf6c056b56';
    v_prior_obj    text;
    v_prior_dec    uuid;
    v_prior_spent  timestamptz;
BEGIN
    SELECT objective_id, objective_decision_id, consumed_at
      INTO v_prior_obj, v_prior_dec, v_prior_spent
      FROM public.m2_qg_authorizations
     WHERE authorization_id = v_prior
       AND assessment_id = v_assessment;

    IF NOT FOUND THEN
        RAISE NOTICE 'DD-149 seed skipped: prior authorization % not present', v_prior;
        RETURN;
    END IF;
    IF v_prior_spent IS NULL THEN
        RAISE EXCEPTION 'RECOVERY_EXCEPTION_PRIOR_NOT_SPENT:%', v_prior;
    END IF;
    IF btrim(coalesce(v_prior_obj, '')) <> v_objective
       OR v_prior_dec IS DISTINCT FROM v_decision THEN
        RAISE EXCEPTION 'RECOVERY_EXCEPTION_PRIOR_SCOPE_MISMATCH:%', v_prior;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM public.m2_qg_recovery_exceptions
         WHERE prior_authorization_id = v_prior
           AND revoked_at IS NULL
    ) THEN
        INSERT INTO public.m2_qg_recovery_exceptions (
            assessment_id, objective_id, objective_decision_id,
            prior_authorization_id, authorized_by, reason, max_additional_attempts)
        VALUES (
            v_assessment, v_objective, v_decision, v_prior, v_owner,
            'DD-149: both earlier O3 attempts (6901eae4, 64412bbe) were consumed '
            'by identified server-side defects — DD-146 (stimulus not derived '
            'from the confirmed packet) and DD-147 (a complete fixed_measurement '
            'with no contract-2.0 projection failed QG_RESPONSE_CODING_DRIFT '
            'after a paid dispatch). Owner authorised exactly one further '
            'attempt. Scoped to this objective and this prior authorization; '
            'revocable; historical authorizations untouched.',
            1);
    END IF;
END
$seed$;

-- ---------------------------------------------------------------------------
-- Post-conditions.
-- ---------------------------------------------------------------------------
DO $post$
DECLARE missing text := '';
BEGIN
    IF NOT (SELECT relrowsecurity FROM pg_class
             WHERE oid = 'public.m2_qg_recovery_exceptions'::regclass) THEN
        missing := missing || ' rls';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies
                    WHERE schemaname = 'public'
                      AND tablename = 'm2_qg_recovery_exceptions'
                      AND policyname = 'owner_scope') THEN
        missing := missing || ' policy';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'p1_m2_runtime') THEN
        IF NOT has_table_privilege('p1_m2_runtime',
                                   'public.m2_qg_recovery_exceptions', 'SELECT') THEN
            missing := missing || ' grant:select';
        END IF;
        IF has_table_privilege('p1_m2_runtime',
                               'public.m2_qg_recovery_exceptions', 'INSERT') THEN
            missing := missing || ' grant:unexpected-insert';
        END IF;
    END IF;
    IF missing <> '' THEN
        RAISE EXCEPTION 'POSTCONDITION_FAILED:%', missing;
    END IF;
END
$post$;
