-- REVIEW ONLY. Apply only after explicit owner migration authorization.
-- Adds lineage only; existing questions, runs, decisions and responses unchanged.
BEGIN;
CREATE TABLE public.m2_qg_live_question_revisions (
 revision_id uuid PRIMARY KEY,
 parent_question_id uuid NOT NULL UNIQUE REFERENCES public.m2_qg_v7_questions(question_row_id),
 child_question_id uuid NOT NULL UNIQUE REFERENCES public.m2_qg_v7_questions(question_row_id),
 owner_user_id uuid NOT NULL,
 assessment_id uuid NOT NULL REFERENCES public.m2_assessments(id),
 parent_sha256 text NOT NULL CHECK(parent_sha256 ~ '^[a-f0-9]{64}$'),
 child_sha256 text NOT NULL CHECK(child_sha256 ~ '^[a-f0-9]{64}$'),
 correction_kind text NOT NULL CHECK(correction_kind='MEASUREMENT_INTERPRETATION'),
 rationale text NOT NULL CHECK(length(trim(rationale)) BETWEEN 8 AND 1000),
 validation_json jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(parent_question_id<>child_question_id)
);
ALTER TABLE public.m2_qg_live_question_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.m2_qg_live_question_revisions FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_scope ON public.m2_qg_live_question_revisions
 USING(owner_user_id=public.project1_actor() AND EXISTS(
  SELECT 1 FROM public.m2_assessments a WHERE a.id=assessment_id AND a.owner_user_id=public.project1_actor()))
 WITH CHECK(owner_user_id=public.project1_actor() AND EXISTS(
  SELECT 1 FROM public.m2_assessments a WHERE a.id=assessment_id AND a.owner_user_id=public.project1_actor()));
CREATE FUNCTION public.m2_qg_live_revision_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE p public.m2_qg_v7_questions; c public.m2_qg_v7_questions;
BEGIN
 SELECT * INTO p FROM public.m2_qg_v7_questions WHERE question_row_id=NEW.parent_question_id;
 SELECT * INTO c FROM public.m2_qg_v7_questions WHERE question_row_id=NEW.child_question_id;
 IF p.question_row_id IS NULL OR c.question_row_id IS NULL
 OR p.owner_user_id<>public.project1_actor() OR c.owner_user_id<>p.owner_user_id
 OR NEW.owner_user_id<>p.owner_user_id OR NEW.assessment_id<>p.assessment_id
 OR c.assessment_id<>p.assessment_id OR c.confirmation_id<>p.confirmation_id
 OR c.assessment_revision<>p.assessment_revision OR c.objective_id<>p.objective_id
 OR c.run_id<>p.run_id OR c.state<>'UNDER_REVIEW'
 OR p.question_sha256<>NEW.parent_sha256 OR c.question_sha256<>NEW.child_sha256
 OR (p.question_json-'temp_key' #- '{measurement_rules,interpretation}'
      #- '{legacy_candidate,fixed_measurement,interpretation}'
      #- '{legacy_candidate,construct_interpretation}')
    IS DISTINCT FROM
    (c.question_json-'temp_key' #- '{measurement_rules,interpretation}'
      #- '{legacy_candidate,fixed_measurement,interpretation}'
      #- '{legacy_candidate,construct_interpretation}')
 OR NEW.validation_json->>'result' IS DISTINCT FROM 'VALID'
 OR NOT EXISTS(SELECT 1 FROM public.m2_assessments a WHERE a.id=p.assessment_id
   AND a.owner_user_id=public.project1_actor() AND a.revision=p.assessment_revision AND a.confirmed_revision=a.revision)
 OR NOT EXISTS(SELECT 1 FROM public.m2_qg_v7_runs r WHERE r.run_id=p.run_id AND r.execution_mode='LIVE')
 THEN RAISE EXCEPTION 'QG_LIVE_REVISION_BINDING_INVALID'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER live_revision_binding BEFORE INSERT ON public.m2_qg_live_question_revisions
 FOR EACH ROW EXECUTE FUNCTION public.m2_qg_live_revision_guard();
CREATE TRIGGER immutable_live_revision BEFORE UPDATE OR DELETE ON public.m2_qg_live_question_revisions
 FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();
GRANT SELECT,INSERT ON public.m2_qg_live_question_revisions TO p1_m2_runtime;
COMMIT;
