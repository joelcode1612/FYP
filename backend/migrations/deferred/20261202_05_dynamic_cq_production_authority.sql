-- REVIEW ONLY. Owner authorization required; no grants/decisions/data backfill.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='20s';
ALTER TABLE public.cq_question_assignments DROP CONSTRAINT cq_question_assignments_question_id_check;
ALTER TABLE public.cq_question_assignments ADD CONSTRAINT cq_question_assignments_question_id_check
 CHECK(question_id ~ '^Q(0[1-9]|1[0-3])$' OR
       question_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$' OR
       question_id ~ '^v7:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$') NOT VALID;
ALTER TABLE public.cq_question_assignments VALIDATE CONSTRAINT cq_question_assignments_question_id_check;
CREATE TABLE public.cq_release_authority_events (
 event_no bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 event_id uuid NOT NULL UNIQUE,
 campaign_id uuid NOT NULL REFERENCES public.cq_campaigns(id),
 release_id uuid NOT NULL REFERENCES public.cq_manifest_releases(id),
 assessment_id uuid NOT NULL REFERENCES public.m2_assessments(id),
 owner_user_id uuid NOT NULL,
 manifest_hash text NOT NULL CHECK(manifest_hash ~ '^[a-f0-9]{64}$'),
 scope text NOT NULL CHECK(scope IN ('FIELDING','MEASUREMENT','REPORT_MAPPING')),
 action text NOT NULL CHECK(action IN ('AUTHORIZE','REVOKE')),
 policy_json jsonb NOT NULL CHECK(jsonb_typeof(policy_json)='object'),
 policy_hash text NOT NULL CHECK(policy_hash ~ '^[a-f0-9]{64}$'),
 receipt text NOT NULL CHECK(length(trim(receipt)) BETWEEN 8 AND 1000),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON public.cq_release_authority_events(campaign_id,scope,event_no DESC);
ALTER TABLE public.cq_release_authority_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cq_release_authority_events FORCE ROW LEVEL SECURITY;
CREATE POLICY cq_authority_owner ON public.cq_release_authority_events
 USING(owner_user_id=project1_actor() OR (scope='FIELDING' AND EXISTS(SELECT 1 FROM public.cq_participants p
       WHERE p.campaign_id=cq_release_authority_events.campaign_id AND p.respondent_user_id=project1_actor())))
 WITH CHECK(owner_user_id=project1_actor() AND EXISTS(SELECT 1 FROM public.cq_campaigns c
       WHERE c.id=campaign_id AND c.owner_user_id=project1_actor()
       AND c.release_id=cq_release_authority_events.release_id
       AND c.assessment_id=cq_release_authority_events.assessment_id));
CREATE FUNCTION public.cq_release_authority_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NOT EXISTS(SELECT 1 FROM public.cq_campaigns c JOIN public.cq_manifest_releases r ON r.id=c.release_id
  WHERE c.id=NEW.campaign_id AND c.release_id=NEW.release_id AND c.assessment_id=NEW.assessment_id
  AND c.owner_user_id=NEW.owner_user_id AND NEW.owner_user_id=public.project1_actor()
  AND r.manifest_hash=NEW.manifest_hash AND r.source_class='ADOPTED')
 THEN RAISE EXCEPTION 'CQ_AUTHORITY_RELEASE_BINDING_INVALID'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER cq_authority_binding BEFORE INSERT ON public.cq_release_authority_events
 FOR EACH ROW EXECUTE FUNCTION public.cq_release_authority_guard();
CREATE TRIGGER immutable_cq_authority BEFORE UPDATE OR DELETE ON public.cq_release_authority_events
 FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();
GRANT SELECT,INSERT ON public.cq_release_authority_events TO p1_ee01_runtime;
GRANT USAGE,SELECT ON SEQUENCE public.cq_release_authority_events_event_no_seq TO p1_ee01_runtime;
COMMIT;
