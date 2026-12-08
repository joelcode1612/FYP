-- Stage 1 -> Stage 2 verification (read-only).
--
-- Answers exactly the two facts the Stage 2 hand-off depends on:
--   stage_1_complete  : fyp.assessment.property_selected_at IS NOT NULL
--   stage_2_complete  : a *current* owner-bound M2 confirmation exists
--                       (confirmation.assessment_revision = m2.revision
--                        = m2.confirmed_revision)
--   stage_3_enterable : stage_1 AND stage_2, which is the predicate
--                       assessment_workflow_readiness uses when interim
--                       enforcement is active (PROJECT1_INTERIM_TESTING unset).
--
-- Nothing outside stages 1-2 is read: no objectives, no questions, no report.

WITH scoped AS (
    SELECT a.assessment_id,
           a.user_id,
           a.property_id,
           a.status,
           a.property_selected_at,
           a.updated_at
      FROM fyp.assessment a
)

SELECT
    s.assessment_id,
    s.property_id,
    (s.property_selected_at IS NOT NULL)                    AS stage_1_complete,
    s.property_selected_at,
    l.m2_assessment_id,
    m.revision                                              AS m2_revision,
    m.confirmed_revision,
    c.id                                                    AS confirmation_id,
    c.assessment_revision                                   AS confirmation_revision,
    COALESCE(c.assessment_revision = m.confirmed_revision
             AND c.assessment_revision = m.revision, false) AS stage_2_complete,
    COALESCE(s.property_selected_at IS NOT NULL
             AND c.assessment_revision = m.confirmed_revision
             AND c.assessment_revision = m.revision, false) AS stage_3_enterable,
    c.created_at                                            AS confirmed_at,
    s.updated_at
FROM scoped s
LEFT JOIN public.m2_assessment_links l
       ON l.marketplace_assessment_id = s.assessment_id
      AND l.user_id = s.user_id
      AND l.revoked_at IS NULL
LEFT JOIN public.m2_assessments m
       ON m.id = l.m2_assessment_id
      AND m.owner_user_id = s.user_id
LEFT JOIN LATERAL (
    SELECT cs.id, cs.assessment_revision, cs.created_at
      FROM public.m2_confirmation_snapshots cs
     WHERE cs.assessment_id = m.id
       AND cs.actor_user_id = s.user_id
     ORDER BY cs.created_at DESC NULLS LAST, cs.assessment_revision DESC
     LIMIT 1
) c ON true
ORDER BY s.updated_at DESC
LIMIT 20;
