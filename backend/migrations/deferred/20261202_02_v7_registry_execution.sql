-- Owner authorized 2026-12-02, conditional on CP01 review. No backfill or question approval.
-- This stores execution consent independently of unrelated V6 BDJ proposals.
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '30s';
CREATE TABLE public.m2_qg_v7_execution_consents (
 consent_id uuid PRIMARY KEY, owner_user_id uuid NOT NULL,
 assessment_id uuid NOT NULL REFERENCES public.m2_assessments(id),
 confirmation_id uuid NOT NULL REFERENCES public.m2_confirmation_snapshots(id),
 assessment_revision integer NOT NULL CHECK (assessment_revision>=1),
 context_id uuid NOT NULL REFERENCES public.m2_business_contexts(context_id),
 context_packet_hash text NOT NULL CHECK (context_packet_hash ~ '^[a-f0-9]{64}$'),
 objective_id text NOT NULL CHECK (objective_id IN ('O01','O02','O03','O04','O05','O06')),
 registry_authority_id text NOT NULL CHECK (registry_authority_id ~ '^[a-f0-9]{64}$'),
 input_sha256 text NOT NULL CHECK (input_sha256 ~ '^[a-f0-9]{64}$'),
 prompt_version text NOT NULL, prompt_sha256 text NOT NULL CHECK (prompt_sha256 ~ '^[a-f0-9]{64}$'),
 model text NOT NULL, endpoint text NOT NULL, quantity integer NOT NULL CHECK (quantity BETWEEN 1 AND 20),
 manifest_sha256 text NOT NULL CHECK (manifest_sha256 ~ '^[a-f0-9]{64}$'),
 consent_digest text NOT NULL CHECK (consent_digest ~ '^[a-f0-9]{64}$'),
 consent_block jsonb NOT NULL CHECK (jsonb_typeof(consent_block)='object'), request_id uuid NOT NULL,
 granted_at timestamptz NOT NULL DEFAULT now(), expires_at timestamptz NOT NULL CHECK (expires_at>granted_at),
 consumed_at timestamptz, revoked_at timestamptz,
 UNIQUE(assessment_id,request_id,objective_id),
 CHECK ((consent_block @> '{"contract_version":"qg-v7-execution-consent/1","granted":true,"max_attempts":1,"automatic_retries":false}'::jsonb) IS TRUE),
 CHECK ((consent_block->>'granted_by'=owner_user_id::text) IS TRUE),
 CHECK ((consent_block->>'consent_digest'=consent_digest) IS TRUE),
 CHECK ((consent_block->>'manifest_sha256'=manifest_sha256) IS TRUE),
 CHECK ((consent_block->'call'=jsonb_build_object(
   'assessment_id',assessment_id::text,'confirmation_id',confirmation_id::text,
   'revision',assessment_revision,'context_id',context_id::text,'bcb_fingerprint',context_packet_hash,
   'objective_id',objective_id,'registry_authority_id',registry_authority_id,
   'input_sha256',input_sha256,'prompt_version',prompt_version,'prompt_sha256',prompt_sha256,
   'model',model,'endpoint',endpoint,'quantity',quantity)) IS TRUE)
);
ALTER TABLE public.m2_qg_v7_execution_consents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.m2_qg_v7_execution_consents FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_scope ON public.m2_qg_v7_execution_consents
USING(owner_user_id=project1_actor() AND EXISTS (
 SELECT 1 FROM public.m2_assessments a WHERE a.id=assessment_id AND a.owner_user_id=project1_actor()))
WITH CHECK(owner_user_id=project1_actor() AND EXISTS (
 SELECT 1 FROM public.m2_assessments a
 JOIN public.m2_confirmation_snapshots s ON s.assessment_id=a.id
 JOIN public.m2_business_contexts c ON c.assessment_id=a.id AND c.confirmation_id=s.id
 JOIN public.m2_business_context_builds b ON b.assessment_id=a.id AND b.confirmation_id=s.id AND b.context_id=c.context_id
 JOIN public.m2_instrument_versions i ON i.id=a.instrument_id AND i.approval_state='AUTHORIZED'
 WHERE a.id=m2_qg_v7_execution_consents.assessment_id AND a.owner_user_id=project1_actor()
 AND a.revision=m2_qg_v7_execution_consents.assessment_revision AND a.confirmed_revision=a.revision
 AND s.id=m2_qg_v7_execution_consents.confirmation_id AND s.assessment_revision=a.revision
 AND c.context_id=m2_qg_v7_execution_consents.context_id
 AND c.packet_hash=m2_qg_v7_execution_consents.context_packet_hash
 AND c.snapshot_digest=s.snapshot_digest AND c.lifecycle_status='PERSISTED'
 AND c.assessment_revision=a.revision AND b.assessment_revision=a.revision AND b.status='PERSISTED'));
REVOKE ALL ON public.m2_qg_v7_execution_consents FROM PUBLIC;
GRANT SELECT,INSERT ON public.m2_qg_v7_execution_consents TO p1_m2_runtime;
GRANT UPDATE(consumed_at,revoked_at) ON public.m2_qg_v7_execution_consents TO p1_m2_runtime;
CREATE FUNCTION public.m2_qg_v7_execution_consent_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'V7 consent history is immutable' USING ERRCODE='55000'; END IF;
 IF (to_jsonb(NEW)-'consumed_at'-'revoked_at') IS DISTINCT FROM (to_jsonb(OLD)-'consumed_at'-'revoked_at') THEN
  RAISE EXCEPTION 'V7 consent binding is immutable' USING ERRCODE='55000'; END IF;
 IF NOT ((OLD.consumed_at IS NULL AND NEW.consumed_at IS NOT NULL AND OLD.revoked_at IS NULL
           AND NEW.revoked_at IS NOT DISTINCT FROM OLD.revoked_at)
      OR (OLD.revoked_at IS NULL AND NEW.revoked_at IS NOT NULL
           AND NEW.consumed_at IS NOT DISTINCT FROM OLD.consumed_at)) THEN
  RAISE EXCEPTION 'Only one-way consumption or revocation is allowed' USING ERRCODE='55000'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER v7_execution_consent_guard BEFORE UPDATE OR DELETE ON public.m2_qg_v7_execution_consents
FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_execution_consent_guard();
ALTER TABLE public.m2_qg_authorizations ADD COLUMN v7_consent_id uuid
 REFERENCES public.m2_qg_v7_execution_consents(consent_id);
CREATE UNIQUE INDEX uq_qg_authorization_v7_consent ON public.m2_qg_authorizations(v7_consent_id)
 WHERE v7_consent_id IS NOT NULL;
ALTER TABLE public.m2_qg_authorizations DROP CONSTRAINT m2_qg_authorizations_authority_present;
ALTER TABLE public.m2_qg_authorizations ADD CONSTRAINT m2_qg_authorizations_authority_present CHECK (
 (v7_consent_id IS NULL AND (objective_admission_id IS NOT NULL OR objective_decision_id IS NOT NULL))
 OR (v7_consent_id IS NOT NULL AND objective_admission_id IS NULL AND objective_decision_id IS NULL
     AND objective_kind IS NOT NULL AND objective_kind='MANDATORY_REGISTRY_OBJECTIVE'
     AND measurement_basis IS NOT NULL AND measurement_basis IN ('PROPOSED_NOT_CONFIRMED','APPROVED_SPECIFICATION')
     AND objective_id IN ('O01','O02','O03','O04','O05','O06')
     AND consent_version IS NOT NULL AND consent_digest IS NOT NULL));
-- Keep the existing legacy immutable-binding guard and validate the new path.
CREATE FUNCTION public.m2_qg_v7_authority_guard() RETURNS trigger LANGUAGE plpgsql AS $$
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
CREATE TRIGGER v7_authority_guard BEFORE INSERT OR UPDATE ON public.m2_qg_authorizations
FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_authority_guard();
COMMIT;
