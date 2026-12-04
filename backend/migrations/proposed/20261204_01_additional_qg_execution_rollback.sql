-- Refuse rollback once additional execution evidence exists. Never delete history.
BEGIN;
SET LOCAL lock_timeout='5s';
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.m2_qg_v7_execution_consents WHERE restored_decision_id IS NOT NULL)
 OR EXISTS(SELECT 1 FROM public.m2_qg_authorizations WHERE restored_decision_id IS NOT NULL)
 OR EXISTS(SELECT 1 FROM public.m2_restored_v3_justification_decisions WHERE objective_id ~ '^AO0[4-7]$')
 THEN RAISE EXCEPTION 'CP13B rollback requires forward repair: additional evidence exists'; END IF;
END $$;
DROP TRIGGER cp13b_restored_authority_guard ON public.m2_qg_v7_execution_consents;
DROP TRIGGER cp13b_restored_authority_guard ON public.m2_qg_authorizations;
DROP FUNCTION public.cp13b_restored_authority_guard();
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT cp13b_consent_authority;
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT m2_qg_v7_execution_consents_check4;
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT m2_qg_v7_execution_consents_check4 CHECK ((((consent_block -> 'call'::text) = jsonb_build_object('assessment_id', (assessment_id)::text, 'confirmation_id', (confirmation_id)::text, 'revision', assessment_revision, 'context_id', (context_id)::text, 'bcb_fingerprint', context_packet_hash, 'objective_id', objective_id, 'registry_authority_id', registry_authority_id, 'input_sha256', input_sha256, 'prompt_version', prompt_version, 'prompt_sha256', prompt_sha256, 'model', model, 'endpoint', endpoint, 'quantity', quantity)) IS TRUE));
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT m2_qg_v7_execution_consents_objective_id_check;
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT m2_qg_v7_execution_consents_objective_id_check CHECK ((objective_id = ANY (ARRAY['O01'::text, 'O02'::text, 'O03'::text, 'O04'::text, 'O05'::text, 'O06'::text])));
ALTER TABLE public.m2_qg_authorizations DROP CONSTRAINT m2_qg_authorizations_authority_present;
ALTER TABLE public.m2_qg_authorizations ADD CONSTRAINT m2_qg_authorizations_authority_present CHECK ((((v7_consent_id IS NULL) AND ((objective_admission_id IS NOT NULL) OR (objective_decision_id IS NOT NULL))) OR ((v7_consent_id IS NOT NULL) AND (objective_admission_id IS NULL) AND (objective_decision_id IS NULL) AND (objective_kind IS NOT NULL) AND ((objective_kind)::text = 'MANDATORY_REGISTRY_OBJECTIVE'::text) AND (measurement_basis IS NOT NULL) AND ((measurement_basis)::text = ANY (ARRAY[('PROPOSED_NOT_CONFIRMED'::character varying)::text, ('APPROVED_SPECIFICATION'::character varying)::text])) AND ((objective_id)::text = ANY (ARRAY[('O01'::character varying)::text, ('O02'::character varying)::text, ('O03'::character varying)::text, ('O04'::character varying)::text, ('O05'::character varying)::text, ('O06'::character varying)::text])) AND (consent_version IS NOT NULL) AND (consent_digest IS NOT NULL))));
ALTER TABLE public.m2_qg_v7_execution_consents ALTER COLUMN registry_authority_id SET NOT NULL;
ALTER TABLE public.m2_qg_authorizations DROP COLUMN restored_decision_id;
ALTER TABLE public.m2_qg_v7_execution_consents DROP COLUMN restored_decision_id;
DROP TRIGGER cp13b_additional_finding_guard ON public.m2_restored_v3_justification_decisions;
DROP FUNCTION public.cp13b_additional_finding_guard();
ALTER TABLE public.m2_restored_v3_justification_decisions DROP CONSTRAINT m2_restored_v3_justification_decisions_check;
ALTER TABLE public.m2_restored_v3_justification_decisions ADD CONSTRAINT m2_restored_v3_justification_decisions_check CHECK (((((finding_key)::text = 'BP03'::text) AND ((objective_id)::text = 'AO01'::text)) OR (((finding_key)::text = 'BP05'::text) AND ((objective_id)::text = 'AO03'::text)) OR (((finding_key)::text = 'BP07'::text) AND ((objective_id)::text = 'AO02'::text))));
COMMIT;
