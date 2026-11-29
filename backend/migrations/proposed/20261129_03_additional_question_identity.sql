-- An additional routing-design rule may not be adopted onto a governed
-- fixed-core question.
--
-- Why this is a schema constraint and not only a service check
-- -----------------------------------------------------------
-- At CP-ARD-43 the TEST ONLY fixture carried an ACTIVE rule whose question_id was
-- 'Q05' — a governed fixed-core question. Nothing refused it, and the report
-- rendered two different show conditions for Q05: the contract's (CONCEPT /
-- Q01_ELIGIBLE) and the additional rule's ("shown when the presence-frequency
-- question is shown and the existing-use answer is substantive and non-zero").
--
-- The additional rule was never honoured by the runtime: cq_runtime resolves a
-- fixed item's gate from policy['item_show_gate'], not from
-- project1.routing_design_rules. So the report claimed a rule the instrument did
-- not implement. That is the defect this constraint closes.
--
-- The constraint is limited to ACTIVE rows on purpose
-- ---------------------------------------------------
-- A superseded or withdrawn rule is history. Rewriting it would destroy the
-- record of what was once in force, and the project does not rewrite evidence.
-- Only an ACTIVE rule can change what the report presents, so only an ACTIVE rule
-- is refused. Historical rows keep their question_id and their status.
--
-- Status: PROPOSED. Applying it is an owner step. It refuses to apply while an
-- offending ACTIVE row exists, and names it, rather than silently superseding
-- anything.

BEGIN;
SET LOCAL lock_timeout = '5s';

DO $$ BEGIN
  IF current_setting('project1.rd_migration_target', true) IS DISTINCT FROM current_database()
     OR nullif(current_setting('project1.rd_migration_receipt', true), '') IS NULL
     OR coalesce(current_setting('project1.rd_migration_sha256', true), '') !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'Explicit target, operator receipt and verified migration hash required';
  END IF;
END $$;

-- Pre-flight: refuse rather than repair. An ACTIVE rule on a governed question is
-- a real record that somebody adopted, and a migration is not the place to decide
-- it should disappear.
DO $$
DECLARE
  offenders text;
BEGIN
  SELECT string_agg(format('%s (rule %s, question %s, receipt %s)',
                           c.candidate_id, r.id, r.question_id, r.adoption_receipt),
                    '; ')
    INTO offenders
    FROM project1.routing_design_rules r
    JOIN project1.routing_design_candidates c ON c.id = r.candidate_id
   WHERE r.status = 'ACTIVE'
     AND r.question_id IN ('Q01','Q02','Q03','Q04','Q05','Q06','Q07',
                           'Q08','Q09','Q10','Q11','Q12','Q13');

  IF offenders IS NOT NULL THEN
    RAISE EXCEPTION
      'ACTIVE additional rule(s) target a governed fixed-core question: %. '
      'Supersede them before applying this migration; do not delete them.',
      offenders;
  END IF;
END $$;

ALTER TABLE project1.routing_design_rules
  DROP CONSTRAINT IF EXISTS rd_rules_fixed_core_exclusion_chk;

ALTER TABLE project1.routing_design_rules
  ADD CONSTRAINT rd_rules_fixed_core_exclusion_chk
  CHECK (
    status <> 'ACTIVE'
    OR question_id NOT IN ('Q01','Q02','Q03','Q04','Q05','Q06','Q07',
                           'Q08','Q09','Q10','Q11','Q12','Q13')
  );

-- The same rule for candidates, but only for candidates that could still become a
-- rule. A candidate is inert until adopted, so constraining every row would
-- rewrite pretest evidence — R4-03 names a real pretest question and must keep
-- its identity. An adoptable candidate, though, must already name a question an
-- additional rule is allowed to route.
ALTER TABLE project1.routing_design_candidates
  DROP CONSTRAINT IF EXISTS rd_candidates_fixed_core_adoptable_chk;

ALTER TABLE project1.routing_design_candidates
  ADD CONSTRAINT rd_candidates_fixed_core_adoptable_chk
  CHECK (
    status IN ('REJECTED', 'WITHDRAWN', 'SUPERSEDED', 'STALE')
    OR status = 'ADOPTED'
    OR question_id IS NULL
    OR question_id NOT IN ('Q01','Q02','Q03','Q04','Q05','Q06','Q07',
                           'Q08','Q09','Q10','Q11','Q12','Q13')
  );

COMMENT ON CONSTRAINT rd_rules_fixed_core_exclusion_chk
    ON project1.routing_design_rules IS
    'An ACTIVE additional rule may not route a governed fixed-core question. '
    'The fixed core is routed by CUST03 routing_model.item_show_gate.';

COMMENT ON CONSTRAINT rd_candidates_fixed_core_adoptable_chk
    ON project1.routing_design_candidates IS
    'A candidate that can still be adopted must name an additional-question '
    'identity, not a governed fixed-core question.';

-- ---------------------------------------------------------------------------
-- Make ADOPTED -> SUPERSEDED reachable
-- ---------------------------------------------------------------------------
-- ``rd_candidates_adoption_evidence_chk`` is a biconditional:
--
--     (status = 'ADOPTED') = (adopted_by IS NOT NULL AND ... adoption_receipt ...)
--
-- ``check_transition`` permits ADOPTED -> SUPERSEDED, so the lifecycle says a
-- design can be retired. The biconditional then requires the retirement to NULL
-- out the adoption evidence — which erases the record that the design was ever
-- adopted. The two cannot both be satisfied, so the transition fails at the
-- database. Found at CP-ARD-43 while retiring a misbound rule: the rule row
-- superseded cleanly and the candidate row raised a CheckViolation.
--
-- The constraint's stated purpose is "adoption by default must be impossible".
-- That only needs one direction. The replacement keeps it and adds the other:
-- evidence, if present at all, must still be complete. This mirrors
-- ``rd_candidates_review_evidence_chk``, which is already documented as one-way
-- on purpose for exactly this reason.
ALTER TABLE project1.routing_design_candidates
  DROP CONSTRAINT IF EXISTS rd_candidates_adoption_evidence_chk;

ALTER TABLE project1.routing_design_candidates
  DROP CONSTRAINT IF EXISTS rd_candidates_adoption_requires_evidence_chk;

ALTER TABLE project1.routing_design_candidates
  ADD CONSTRAINT rd_candidates_adoption_requires_evidence_chk
  CHECK (
    status <> 'ADOPTED'
    OR (adopted_by IS NOT NULL AND adopted_at IS NOT NULL
        AND adoption_receipt IS NOT NULL
        AND length(btrim(adoption_receipt)) >= 8)
  );

ALTER TABLE project1.routing_design_candidates
  DROP CONSTRAINT IF EXISTS rd_candidates_adoption_evidence_complete_chk;

ALTER TABLE project1.routing_design_candidates
  ADD CONSTRAINT rd_candidates_adoption_evidence_complete_chk
  CHECK (
    adoption_receipt IS NULL
    OR (adopted_by IS NOT NULL AND adopted_at IS NOT NULL
        AND length(btrim(adoption_receipt)) >= 8)
  );

COMMENT ON CONSTRAINT rd_candidates_adoption_requires_evidence_chk
    ON project1.routing_design_candidates IS
    'ADOPTED requires a named principal, a timestamp and a receipt. Replaces the '
    'biconditional that made ADOPTED -> SUPERSEDED unreachable.';

INSERT INTO project1.rd_schema_migrations (version, migration_sha256, receipt)
VALUES ('20261129_03',
        current_setting('project1.rd_migration_sha256'),
        current_setting('project1.rd_migration_receipt'))
ON CONFLICT (version) DO NOTHING;

COMMIT;
