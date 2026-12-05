-- Refuse rollback once additional execution evidence exists. Never delete history.
BEGIN;
SET LOCAL lock_timeout='5s';
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.m2_qg_v7_execution_consents WHERE restored_decision_id IS NOT NULL)
 OR EXISTS(SELECT 1 FROM public.m2_qg_v7_execution_consents WHERE consent_block->>'contract_version'='qg-v7-execution-consent/2')
 OR EXISTS(SELECT 1 FROM public.m2_qg_authorizations WHERE restored_decision_id IS NOT NULL)
 OR EXISTS(SELECT 1 FROM public.m2_restored_v3_justification_decisions WHERE objective_id ~ '^AO0[4-7]$')
 THEN RAISE EXCEPTION 'CP13B rollback requires forward repair: additional evidence exists'; END IF;
END $$;
DROP TRIGGER cp13b_restored_authority_guard ON public.m2_qg_v7_execution_consents;
DROP TRIGGER cp13b_restored_authority_guard ON public.m2_qg_authorizations;
DROP FUNCTION public.cp13b_restored_authority_guard();
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT cp13b_consent_authority;
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT cp13b_consent_slot_binding;
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT m2_qg_v7_execution_consents_consent_block_check1;
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT m2_qg_v7_execution_consents_consent_block_check1 CHECK ((consent_block @> '{"granted":true,"max_attempts":1,"contract_version":"qg-v7-execution-consent/1","automatic_retries":false}'::jsonb) IS TRUE);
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
-- Restore the inspected legacy v1 authority guard; rollback already refuses
-- any v2 or additional-objective evidence rather than deleting it.
CREATE OR REPLACE FUNCTION public.m2_qg_v7_authority_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='UPDATE' THEN
  IF NEW.v7_consent_id IS DISTINCT FROM OLD.v7_consent_id THEN
   RAISE EXCEPTION 'V7 authority is immutable' USING ERRCODE='55000'; END IF;
  RETURN NEW;
 END IF;
 IF NEW.v7_consent_id IS NOT NULL AND NOT EXISTS (
  SELECT 1 FROM public.m2_qg_v7_execution_consents g
  JOIN public.m2_confirmation_snapshots s ON s.id=g.confirmation_id
  JOIN public.m2_assessments a ON a.id=g.assessment_id AND a.owner_user_id=g.owner_user_id
  JOIN public.m2_business_context_builds b ON b.assessment_id=a.id AND b.confirmation_id=s.id AND b.context_id=g.context_id
  JOIN public.m2_business_contexts c ON c.context_id=g.context_id AND c.assessment_id=a.id AND c.confirmation_id=s.id
  WHERE g.consent_id=NEW.v7_consent_id AND g.owner_user_id=NEW.issued_by
    AND g.assessment_id=NEW.assessment_id AND g.confirmation_id=NEW.confirmation_id
    AND g.assessment_revision=NEW.assessment_revision AND g.context_id=NEW.context_id
    AND g.context_packet_hash=NEW.context_packet_hash AND s.snapshot_digest=NEW.source_fingerprint
    AND g.objective_id=NEW.objective_id AND g.prompt_version=NEW.prompt_version
    AND a.revision=g.assessment_revision AND a.confirmed_revision=a.revision
    AND s.assessment_revision=a.revision AND c.assessment_revision=a.revision
    AND b.assessment_revision=a.revision AND b.status='PERSISTED' AND c.lifecycle_status='PERSISTED'
    AND c.packet_hash=g.context_packet_hash AND c.snapshot_digest=s.snapshot_digest
    AND g.prompt_sha256=NEW.prompt_sha256 AND g.consent_digest=NEW.consent_digest
    AND NEW.consent_version='qg-v7-execution-consent/1'
    AND g.consumed_at IS NULL AND g.revoked_at IS NULL AND g.expires_at>now() AND NEW.expires_at<=g.expires_at) THEN
  RAISE EXCEPTION 'V7 execution authority does not match consent' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;

COMMIT;
