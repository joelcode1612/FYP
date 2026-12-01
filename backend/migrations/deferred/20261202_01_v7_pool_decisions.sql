-- REVIEW ONLY: requires owner approval before execution. No data backfill.
BEGIN;
CREATE TABLE public.m2_qg_v7_pool_decisions (
    event_no bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    event_id uuid NOT NULL UNIQUE,
    question_row_id uuid NOT NULL REFERENCES public.m2_qg_v7_questions(question_row_id),
    assessment_id uuid NOT NULL REFERENCES public.m2_assessments(id),
    owner_user_id uuid NOT NULL,
    confirmation_id uuid NOT NULL REFERENCES public.m2_confirmation_snapshots(id),
    assessment_revision integer NOT NULL,
    context_packet_hash text NOT NULL,
    question_sha256 text NOT NULL,
    action text NOT NULL CHECK (action IN ('SELECT','CONFIRM','DESELECT')),
    expected_option_codes jsonb NOT NULL CHECK (jsonb_typeof(expected_option_codes) = 'array'),
    rationale text NOT NULL CHECK (length(trim(rationale)) > 0),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON public.m2_qg_v7_pool_decisions (assessment_id, question_row_id, event_no DESC);
ALTER TABLE public.m2_qg_v7_pool_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.m2_qg_v7_pool_decisions FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_scope ON public.m2_qg_v7_pool_decisions
USING (owner_user_id = project1_actor() AND EXISTS (
 SELECT 1 FROM public.m2_assessments a WHERE a.id = assessment_id AND a.owner_user_id = project1_actor()))
WITH CHECK (owner_user_id = project1_actor() AND EXISTS (
 SELECT 1 FROM public.m2_qg_v7_questions q WHERE q.question_row_id = m2_qg_v7_pool_decisions.question_row_id
 AND q.assessment_id = m2_qg_v7_pool_decisions.assessment_id AND q.owner_user_id = project1_actor()));
CREATE TRIGGER immutable_pool_decisions BEFORE UPDATE OR DELETE ON public.m2_qg_v7_pool_decisions
FOR EACH ROW EXECUTE FUNCTION public.m2_qg_v7_runs_append_only();
GRANT SELECT, INSERT ON public.m2_qg_v7_pool_decisions TO p1_m2_runtime;
GRANT USAGE, SELECT ON SEQUENCE public.m2_qg_v7_pool_decisions_event_no_seq TO p1_m2_runtime;
COMMIT;
