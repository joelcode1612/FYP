-- Owner authorized this additive migration on development DB port 5544.
-- Review copy ends ROLLBACK; apply_development_migration.py controls commit.
-- No instrument activation, legacy changes or historical deletion.
BEGIN;
CREATE TABLE public.m2_restored_v3_justification_decisions (
    decision_id uuid PRIMARY KEY,
    assessment_id uuid NOT NULL REFERENCES public.m2_assessments(id),
    confirmation_id uuid NOT NULL REFERENCES public.m2_confirmation_snapshots(id),
    assessment_revision integer NOT NULL CHECK (assessment_revision >= 0),
    finding_key varchar(16) NOT NULL,
    objective_id varchar(4) NOT NULL,
    objective_catalogue_version varchar(100) NOT NULL,
    context_id uuid NOT NULL,
    rules_source_sha256 char(64) NOT NULL,
    justification_sha256 char(64) NOT NULL,
    context_packet_hash char(64) NOT NULL,
    decision varchar(8) NOT NULL CHECK (decision IN ('APPROVED','REJECTED')),
    decided_by uuid NOT NULL,
    decided_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (assessment_id, confirmation_id, finding_key),
    FOREIGN KEY (context_id, confirmation_id, assessment_id, assessment_revision, decided_by)
      REFERENCES public.m2_business_contexts(context_id,confirmation_id,assessment_id,assessment_revision,owner_user_id),
    CHECK ((finding_key='BP03' AND objective_id='AO01') OR (finding_key='BP05' AND objective_id='AO03') OR (finding_key='BP07' AND objective_id='AO02')),
    FOREIGN KEY (confirmation_id, assessment_id, assessment_revision, decided_by)
      REFERENCES public.m2_confirmation_snapshots(id, assessment_id, assessment_revision, actor_user_id),
    CHECK (rules_source_sha256 ~ '^[0-9a-f]{64}$' AND justification_sha256 ~ '^[0-9a-f]{64}$'
      AND context_packet_hash ~ '^[0-9a-f]{64}$')
);
ALTER TABLE public.m2_restored_v3_justification_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.m2_restored_v3_justification_decisions FORCE ROW LEVEL SECURITY;
CREATE POLICY owned_decisions ON public.m2_restored_v3_justification_decisions
 USING (EXISTS (SELECT 1 FROM public.m2_assessments a
  WHERE a.id=m2_restored_v3_justification_decisions.assessment_id AND a.owner_user_id=
   public.project1_actor()))
 WITH CHECK (m2_restored_v3_justification_decisions.decided_by=public.project1_actor()
  AND EXISTS (SELECT 1 FROM public.m2_assessments a
    JOIN public.m2_confirmation_snapshots c ON c.assessment_id=a.id
   WHERE a.id=m2_restored_v3_justification_decisions.assessment_id
     AND c.id=m2_restored_v3_justification_decisions.confirmation_id
     AND c.assessment_revision=m2_restored_v3_justification_decisions.assessment_revision
     AND a.revision=m2_restored_v3_justification_decisions.assessment_revision
     AND a.confirmed_revision=m2_restored_v3_justification_decisions.assessment_revision
     AND a.owner_user_id=m2_restored_v3_justification_decisions.decided_by));
CREATE FUNCTION public.m2_restored_v3_decisions_immutable() RETURNS trigger
 LANGUAGE plpgsql AS $$ BEGIN
 RAISE EXCEPTION 'Restored V3 justification decisions are append-only';
 END $$;
CREATE TRIGGER immutable_decisions BEFORE UPDATE OR DELETE
 ON public.m2_restored_v3_justification_decisions FOR EACH ROW
 EXECUTE FUNCTION public.m2_restored_v3_decisions_immutable();
-- Minimum privileges for the existing owner-scoped M2 application principal.
-- No access to catalogue data, no UPDATE/DELETE, no changes to legacy grants.
GRANT SELECT, INSERT ON public.m2_restored_v3_justification_decisions TO p1_m2_runtime;
-- Service must additionally validate exact BCB hash, finding membership,
-- source/rules digest, owner and applicability under the creation lock.
-- Unique key refuses second/reversed decisions. Service returns the original
-- receipt for an identical retry; conflicting retries must return HTTP 409.
-- Prior decisions stay historical after a new confirmation; never auto-approve
-- a changed justification. Revalidation is a separate read verdict.
ROLLBACK;
