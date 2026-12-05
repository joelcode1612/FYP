-- CP-QG-13B: PROPOSED. Requires owner approval. No data backfill.
-- Reviewed 2026-12-05: preserve v1 history and bind current v2 recovery slots.
BEGIN;
SET LOCAL lock_timeout='5s';
SET LOCAL statement_timeout='30s';
-- Preserve existing finding mappings; future additional findings must match
-- their own confirmed packet. No approval is created by this migration.
ALTER TABLE public.m2_restored_v3_justification_decisions DROP CONSTRAINT m2_restored_v3_justification_decisions_check;
ALTER TABLE public.m2_restored_v3_justification_decisions ADD CONSTRAINT m2_restored_v3_justification_decisions_check CHECK (
 (finding_key='BP03' AND objective_id='AO01') OR (finding_key='BP05' AND objective_id='AO03')
 OR (finding_key='BP07' AND objective_id='AO02') OR (objective_id ~ '^AO0[4-7]$' AND length(finding_key)>0));
CREATE FUNCTION public.cp13b_additional_finding_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
 IF NEW.objective_id ~ '^AO0[4-7]$' AND NOT EXISTS (
   SELECT 1 FROM public.m2_business_contexts c,
   LATERAL jsonb_array_elements(c.packet_json->'deterministic_findings') f
   WHERE c.context_id=NEW.context_id AND c.assessment_id=NEW.assessment_id
     AND f->>'id'=NEW.finding_key AND f->>'map'=NEW.objective_id
 ) THEN RAISE EXCEPTION 'Additional approval requires its confirmed finding' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.cp13b_additional_finding_guard() FROM PUBLIC;
CREATE TRIGGER cp13b_additional_finding_guard BEFORE INSERT ON public.m2_restored_v3_justification_decisions
 FOR EACH ROW EXECUTE FUNCTION public.cp13b_additional_finding_guard();
ALTER TABLE public.m2_qg_v7_execution_consents ADD COLUMN restored_decision_id uuid
 REFERENCES public.m2_restored_v3_justification_decisions(decision_id);
ALTER TABLE public.m2_qg_authorizations ADD COLUMN restored_decision_id uuid
 REFERENCES public.m2_restored_v3_justification_decisions(decision_id);
ALTER TABLE public.m2_qg_v7_execution_consents ALTER COLUMN registry_authority_id DROP NOT NULL;
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT m2_qg_v7_execution_consents_objective_id_check;
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT m2_qg_v7_execution_consents_objective_id_check CHECK (objective_id ~ '^(O0[1-6]|AO0[1-7])$');
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT m2_qg_v7_execution_consents_consent_block_check1;
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT m2_qg_v7_execution_consents_consent_block_check1 CHECK ((
 consent_block @> '{"granted":true,"max_attempts":1,"automatic_retries":false}'::jsonb
 AND consent_block->>'contract_version' IN ('qg-v7-execution-consent/1','qg-v7-execution-consent/2')
) IS TRUE);
-- v2 slots are single-use and exact. An omitted or extra slot field must not
-- broaden a consent; v1 retains its original descriptor without invented slots.
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT cp13b_consent_slot_binding CHECK ((
 consent_block->>'contract_version'='qg-v7-execution-consent/1'
 OR (
   consent_block->>'contract_version'='qg-v7-execution-consent/2'
   AND jsonb_typeof(consent_block->'call'->'round')='number'
   AND consent_block->'call'->>'round' ~ '^[0-2]$'
   AND jsonb_typeof(consent_block->'call'->'ordinal')='number'
   AND consent_block->'call'->>'ordinal' ~ '^(0|[1-9][0-9]*)$'
   AND consent_block->'call'->>'purpose' IN ('VALIDATION','EXPLORATION')
   AND consent_block->'round'=consent_block->'call'->'round'
   AND consent_block->'recovery_round'=to_jsonb(consent_block->'call'->'round'<>'0'::jsonb)
   AND consent_block->'maximum_recovery_rounds'='2'::jsonb
 )
) IS TRUE);
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT cp13b_consent_authority CHECK ((
 (objective_id ~ '^O0[1-6]$' AND registry_authority_id IS NOT NULL AND restored_decision_id IS NULL)
 OR (objective_id ~ '^AO0[1-7]$' AND registry_authority_id IS NULL AND restored_decision_id IS NOT NULL
     AND (consent_block->'call'->>'measurement_intent_id') ~
       (CASE WHEN objective_id IN ('AO01','AO03') THEN '^'||objective_id||'-I0[1-4]$' ELSE '^'||objective_id||'-I01$' END))
) IS TRUE);
ALTER TABLE public.m2_qg_v7_execution_consents DROP CONSTRAINT m2_qg_v7_execution_consents_check4;
ALTER TABLE public.m2_qg_v7_execution_consents ADD CONSTRAINT m2_qg_v7_execution_consents_check4 CHECK ((
 (consent_block->'call')=(
  jsonb_build_object('assessment_id',assessment_id::text,'confirmation_id',confirmation_id::text,
   'revision',assessment_revision,'context_id',context_id::text,'bcb_fingerprint',context_packet_hash,
   'objective_id',objective_id,'registry_authority_id',registry_authority_id,'input_sha256',input_sha256,
   'prompt_version',prompt_version,'prompt_sha256',prompt_sha256,'model',model,'endpoint',endpoint,'quantity',quantity)
  || CASE WHEN restored_decision_id IS NULL THEN '{}'::jsonb ELSE
   jsonb_build_object('restored_decision_id',restored_decision_id::text,
    'measurement_intent_id',consent_block->'call'->>'measurement_intent_id') END
  || CASE WHEN consent_block->>'contract_version'='qg-v7-execution-consent/2' THEN
   jsonb_build_object('round',consent_block->'call'->'round',
    'purpose',consent_block->'call'->'purpose','ordinal',consent_block->'call'->'ordinal') ELSE '{}'::jsonb END
 )
) IS TRUE);
ALTER TABLE public.m2_qg_authorizations DROP CONSTRAINT m2_qg_authorizations_authority_present;
ALTER TABLE public.m2_qg_authorizations ADD CONSTRAINT m2_qg_authorizations_authority_present CHECK ((
 (restored_decision_id IS NULL AND (((v7_consent_id IS NULL) AND ((objective_admission_id IS NOT NULL) OR (objective_decision_id IS NOT NULL))) OR ((v7_consent_id IS NOT NULL) AND (objective_admission_id IS NULL) AND (objective_decision_id IS NULL) AND (objective_kind IS NOT NULL) AND ((objective_kind)::text = 'MANDATORY_REGISTRY_OBJECTIVE'::text) AND (measurement_basis IS NOT NULL) AND ((measurement_basis)::text = ANY (ARRAY[('PROPOSED_NOT_CONFIRMED'::character varying)::text, ('APPROVED_SPECIFICATION'::character varying)::text])) AND ((objective_id)::text = ANY (ARRAY[('O01'::character varying)::text, ('O02'::character varying)::text, ('O03'::character varying)::text, ('O04'::character varying)::text, ('O05'::character varying)::text, ('O06'::character varying)::text])) AND (consent_version IS NOT NULL) AND (consent_digest IS NOT NULL))))
 OR (restored_decision_id IS NOT NULL AND v7_consent_id IS NOT NULL
     AND objective_admission_id IS NULL AND objective_decision_id IS NULL
     AND objective_kind='ADDITIONAL_ASSESSMENT_OBJECTIVE' AND objective_id ~ '^AO0[1-7]$'
     AND measurement_basis IN ('PROPOSED_NOT_CONFIRMED','APPROVED_SPECIFICATION')
     AND consent_version IN ('qg-v7-execution-consent/1','qg-v7-execution-consent/2') AND consent_digest IS NOT NULL)
) IS TRUE);
CREATE FUNCTION public.cp13b_restored_authority_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
DECLARE actor uuid;
BEGIN
 IF TG_OP='UPDATE' THEN
  IF (to_jsonb(NEW)-'consumed_at'-'revoked_at'-'consumed_candidate_id') IS DISTINCT FROM
     (to_jsonb(OLD)-'consumed_at'-'revoked_at'-'consumed_candidate_id') THEN
   RAISE EXCEPTION 'Restored approval binding is immutable' USING ERRCODE='55000';
  END IF;
  RETURN NEW;
 END IF;
 IF NEW.restored_decision_id IS NULL THEN RETURN NEW; END IF;
 IF TG_TABLE_NAME='m2_qg_v7_execution_consents' THEN actor:=NEW.owner_user_id;
 ELSE actor:=NEW.issued_by; END IF;
 IF NOT EXISTS (
  SELECT 1 FROM public.m2_restored_v3_justification_decisions d
  WHERE d.decision_id=NEW.restored_decision_id AND d.assessment_id=NEW.assessment_id
    AND d.objective_id=NEW.objective_id AND d.decision='APPROVED' AND d.decided_by=actor
    AND NOT EXISTS (SELECT 1 FROM public.m2_restored_v3_justification_decisions newer
      WHERE newer.assessment_id=d.assessment_id AND newer.objective_id=d.objective_id
        AND newer.decided_at>d.decided_at)
 ) THEN RAISE EXCEPTION 'Restored approval is not current or belongs to another scope' USING ERRCODE='23514'; END IF;
 IF TG_TABLE_NAME='m2_qg_authorizations' THEN
  IF NOT EXISTS (SELECT 1 FROM public.m2_qg_v7_execution_consents g
    WHERE g.consent_id=NEW.v7_consent_id AND g.restored_decision_id=NEW.restored_decision_id
      AND g.consent_block->>'contract_version'=NEW.consent_version)
  THEN RAISE EXCEPTION 'Restored approval does not match consent' USING ERRCODE='23514'; END IF;
 END IF;
 RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION public.cp13b_restored_authority_guard() FROM PUBLIC;
CREATE TRIGGER cp13b_restored_authority_guard BEFORE INSERT OR UPDATE ON public.m2_qg_v7_execution_consents
 FOR EACH ROW EXECUTE FUNCTION public.cp13b_restored_authority_guard();
CREATE TRIGGER cp13b_restored_authority_guard BEFORE INSERT OR UPDATE ON public.m2_qg_authorizations
 FOR EACH ROW EXECUTE FUNCTION public.cp13b_restored_authority_guard();
-- Preserve every existing binding/currentness check, accepting only the exact
-- consent version recorded on the matched grant (legacy v1 or current v2).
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
    AND NEW.consent_version IN ('qg-v7-execution-consent/1','qg-v7-execution-consent/2')
    AND NEW.consent_version=g.consent_block->>'contract_version'
    AND g.consumed_at IS NULL AND g.revoked_at IS NULL AND g.expires_at>now() AND NEW.expires_at<=g.expires_at) THEN
  RAISE EXCEPTION 'V7 execution authority does not match consent' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;

COMMIT;
