-- STATUS: DEFERRED_BY_OWNER on 2026-12-03. DO NOT APPLY without fresh authorization.
-- Prepared only: requires owner authorization before application.
-- No approval, delegation, invitation or FIELDING event is created.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='20s';
CREATE TABLE public.cq_privacy_delegations (
 id uuid PRIMARY KEY,
 owner_user_id uuid NOT NULL,
 assessment_id uuid NOT NULL REFERENCES public.m2_assessments(id),
 delegating_authority text NOT NULL CHECK(length(trim(delegating_authority))>=3),
 decision_reference text NOT NULL CHECK(length(trim(decision_reference))>=3),
 valid_until timestamptz NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.cq_privacy_policy_versions (
 event_no bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 id uuid NOT NULL UNIQUE,
 campaign_id uuid NOT NULL REFERENCES public.cq_campaigns(id),
 release_id uuid NOT NULL REFERENCES public.cq_manifest_releases(id),
 assessment_id uuid NOT NULL REFERENCES public.m2_assessments(id),
 owner_user_id uuid NOT NULL,
 manifest_hash text NOT NULL CHECK(manifest_hash ~ '^[a-f0-9]{64}$'),
 policy_json jsonb NOT NULL CHECK(jsonb_typeof(policy_json)='object'),
 policy_hash text NOT NULL CHECK(policy_hash ~ '^[a-f0-9]{64}$'),
 state text NOT NULL CHECK(state IN ('DRAFT','APPROVED')),
 delegation_id uuid REFERENCES public.cq_privacy_delegations(id),
 decision_reference text,
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(state='DRAFT' OR (delegation_id IS NOT NULL AND length(trim(decision_reference))>=3))
);
CREATE INDEX ON public.cq_privacy_policy_versions(campaign_id,event_no DESC);
ALTER TABLE public.cq_privacy_delegations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cq_privacy_delegations FORCE ROW LEVEL SECURITY;
ALTER TABLE public.cq_privacy_policy_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cq_privacy_policy_versions FORCE ROW LEVEL SECURITY;
CREATE POLICY privacy_delegation_owner_read ON public.cq_privacy_delegations FOR SELECT
 USING(owner_user_id=public.project1_actor());
CREATE POLICY privacy_policy_read ON public.cq_privacy_policy_versions FOR SELECT
 USING(owner_user_id=public.project1_actor() OR (state='APPROVED' AND EXISTS(
 SELECT 1 FROM public.cq_participants p WHERE p.campaign_id=cq_privacy_policy_versions.campaign_id
 AND p.respondent_user_id=public.project1_actor())));
CREATE POLICY privacy_policy_owner_insert ON public.cq_privacy_policy_versions FOR INSERT
 WITH CHECK(owner_user_id=public.project1_actor() AND EXISTS(
 SELECT 1 FROM public.cq_campaigns c JOIN public.cq_manifest_releases r ON r.id=c.release_id
 WHERE c.id=campaign_id AND c.release_id=cq_privacy_policy_versions.release_id
 AND c.assessment_id=cq_privacy_policy_versions.assessment_id AND c.owner_user_id=public.project1_actor()
 AND r.manifest_hash=cq_privacy_policy_versions.manifest_hash)
 AND (state='DRAFT' OR EXISTS(SELECT 1 FROM public.cq_privacy_delegations d
 WHERE d.id=delegation_id AND d.owner_user_id=public.project1_actor()
 AND d.assessment_id=cq_privacy_policy_versions.assessment_id AND d.valid_until>now())));
CREATE TRIGGER immutable_privacy_versions BEFORE UPDATE OR DELETE ON public.cq_privacy_policy_versions
 FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();
CREATE TRIGGER immutable_privacy_delegations BEFORE UPDATE OR DELETE ON public.cq_privacy_delegations
 FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();
GRANT SELECT ON public.cq_privacy_delegations TO p1_ee01_runtime;
GRANT SELECT,INSERT ON public.cq_privacy_policy_versions TO p1_ee01_runtime;
GRANT USAGE,SELECT ON SEQUENCE public.cq_privacy_policy_versions_event_no_seq TO p1_ee01_runtime;
COMMIT;
