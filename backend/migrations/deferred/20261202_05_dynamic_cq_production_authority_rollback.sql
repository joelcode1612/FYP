-- Separately authorized rollback only. Preserve authority history and dynamic assignments.
BEGIN;
SET LOCAL lock_timeout='3s';
DO $$ BEGIN
 IF EXISTS(SELECT 1 FROM public.cq_release_authority_events) OR EXISTS(SELECT 1 FROM public.cq_question_assignments WHERE question_id LIKE 'v7:%')
 THEN RAISE EXCEPTION 'Rollback refused: new evidence exists'; END IF;
END $$;
DROP TABLE public.cq_release_authority_events;
DROP FUNCTION public.cq_release_authority_guard();
ALTER TABLE public.cq_question_assignments DROP CONSTRAINT cq_question_assignments_question_id_check;
ALTER TABLE public.cq_question_assignments ADD CONSTRAINT cq_question_assignments_question_id_check CHECK ((((question_id)::text ~ '^Q(0[1-9]|1[0-3])$'::text) OR ((question_id)::text ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'::text)));
COMMIT;
