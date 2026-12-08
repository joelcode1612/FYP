-- READ-ONLY verification for the P0 controlled-distribution assignment.
-- Target: Final_Location_Analysis (PostgreSQL 5432), discovered at run time.
-- No credentials or DSNs are stored in this file or its results.
-- Every statement is schema-qualified. The runner executes this file as one
-- BEGIN READ ONLY / ROLLBACK transaction.

BEGIN READ ONLY;

-- @name db_clock
SELECT now() AS db_now, now() AT TIME ZONE 'UTC' AS utc_now;

-- @name authoritative_binding
SELECT c.id AS campaign_id, c.assessment_id, c.owner_user_id, c.release_id,
       r.source_class, r.manifest_hash, r.policy_hash, c.created_at
FROM public.cq_campaigns c
JOIN public.cq_manifest_releases r ON r.id = c.release_id
WHERE c.id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2';

-- @name manifest_policy_binding
SELECT id AS release_id,
       manifest_json->>'contract_version' AS manifest_contract,
       manifest_json->>'version' AS instrument_version,
       manifest_json->>'bank_version' AS bank_version,
       manifest_json->>'source_hash' AS source_hash,
       manifest_json->>'policy_hash' AS manifest_policy_hash,
       (manifest_json->'synthetic_test')->>'run_id' AS synthetic_run_id,
       (manifest_json->'synthetic_test')->>'origin' AS origin,
       policy_json->>'version' AS routing_policy_version,
       policy_json->'confirmed_pool_transitions'->>'design_digest' AS design_digest,
       policy_json->'confirmed_pool_transitions'->>'adopted_policy_id' AS adopted_policy_id
FROM public.cq_manifest_releases
WHERE id = '889cb1ae-4628-5365-b968-6db9aa35f96d';

-- @name question_assignment_integrity
SELECT count(*) AS assignment_count,
       count(DISTINCT slot_id) AS distinct_slots,
       count(DISTINCT question_id) AS distinct_questions,
       count(DISTINCT question_version) AS distinct_versions,
       bool_and(bank_version = 'dynamic-32521797be60cd5d86a9c5aa81ff0afab8a9addad63d77f9') AS all_bank_versions_match,
       bool_and(content_hash IS NOT NULL) AS all_content_hashes_present
FROM public.cq_question_assignments
WHERE release_id = '889cb1ae-4628-5365-b968-6db9aa35f96d';

-- @name participant_and_ownership
WITH participants AS (
  SELECT count(*) AS participant_count
  FROM public.cq_participants
  WHERE campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
), sessions AS (
  SELECT count(*) AS session_count,
         count(*) FILTER (
           WHERE NOT EXISTS (
             SELECT 1 FROM public.cq_participants p
             WHERE p.campaign_id = s.campaign_id
               AND p.respondent_user_id = s.respondent_user_id
           )
         ) AS ownership_violations
  FROM public.cq_sessions s
  WHERE s.campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
)
SELECT p.participant_count, s.session_count, s.ownership_violations
FROM participants p CROSS JOIN sessions s;

-- @name session_state_counts
SELECT state, count(*) AS session_count
FROM public.cq_sessions
WHERE campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
GROUP BY state ORDER BY state;

-- @name second_account_current_release_state
SELECT u.email, u.user_id, u.role, u.account_status,
       EXISTS (
         SELECT 1 FROM public.cq_participants p
         WHERE p.campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
           AND p.respondent_user_id = u.user_id
       ) AS current_campaign_participant,
       (
         SELECT count(*) FROM public.cq_sessions s
         WHERE s.campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
           AND s.respondent_user_id = u.user_id
       ) AS current_campaign_sessions
FROM public.users u
WHERE lower(u.email) = lower('tabhello1612@gmail.com');

-- @name withdrawn_session_preserved
SELECT s.id, s.state, s.revision, s.consented, s.created_at,
       count(DISTINCT a.id) AS answer_revisions,
       count(DISTINCT r.id) AS submission_receipts
FROM public.cq_sessions s
LEFT JOIN public.cq_answer_revisions a ON a.session_id = s.id
LEFT JOIN public.cq_submission_receipts r ON r.session_id = s.id
WHERE s.id = '3a39db4a-bf9f-5f38-b0e8-c598932a3f92'
GROUP BY s.id, s.state, s.revision, s.consented, s.created_at;

-- @name answer_revision_identity
SELECT count(*) AS total_answer_revisions,
       count(DISTINCT (session_id::text || ':' || request_id::text)) AS distinct_session_requests,
       count(DISTINCT (session_id::text || ':' || request_hash)) AS distinct_session_request_hashes,
       count(DISTINCT session_id) AS sessions_with_answers,
       min(a.created_at) AS first_answer_at,
       max(a.created_at) AS last_answer_at
FROM public.cq_answer_revisions a
JOIN public.cq_sessions s ON s.id = a.session_id
WHERE s.campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2';

-- @name answer_revision_duplicates
SELECT
  (SELECT count(*) FROM (
     SELECT session_id, request_id FROM public.cq_answer_revisions
     GROUP BY session_id, request_id HAVING count(*) > 1
   ) d) AS duplicate_request_ids,
  (SELECT count(*) FROM (
     SELECT session_id, request_hash FROM public.cq_answer_revisions
     GROUP BY session_id, request_hash HAVING count(*) > 1
   ) d) AS duplicate_request_hashes,
  (SELECT count(*) FROM (
     SELECT session_id, revision FROM public.cq_answer_revisions
     GROUP BY session_id, revision HAVING count(*) > 1
   ) d) AS duplicate_session_revisions;

-- @name answer_state_counts
SELECT a.state, count(*) AS revisions
FROM public.cq_answer_revisions a
JOIN public.cq_sessions s ON s.id = a.session_id
WHERE s.campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
GROUP BY a.state ORDER BY a.state;

-- @name pause_resume_lifecycle_evidence
SELECT action, revision, request_id, created_at
FROM public.cq_lifecycle_events
WHERE session_id = '3a39db4a-bf9f-5f38-b0e8-c598932a3f92'
  AND action IN ('PAUSE', 'RESUME')
ORDER BY revision;

-- @name pause_resume_synthetic_evidence
SELECT operation, revision, lifecycle_status, created_at
FROM public.cq_synthetic_execution_events
WHERE session_id = '3a39db4a-bf9f-5f38-b0e8-c598932a3f92'
  AND operation IN ('pause', 'resume', 'withdraw')
ORDER BY created_at;

-- @name submission_receipt_integrity
SELECT count(*) AS receipt_count,
       count(DISTINCT r.request_id) AS distinct_requests,
       count(DISTINCT r.receipt_hash) AS distinct_receipt_hashes,
       min(r.created_at) AS first_receipt_at,
       max(r.created_at) AS last_receipt_at
FROM public.cq_submission_receipts r
JOIN public.cq_sessions s ON s.id = r.session_id
WHERE s.campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2';

-- @name ee01_snapshot_integrity
SELECT count(*) AS snapshot_count,
       count(DISTINCT fingerprint) AS distinct_fingerprints,
       count(DISTINCT (slot_id::text || ':' || question_version)) AS distinct_item_versions,
       count(*) FILTER (WHERE scope = 'ISOLATED_TEST') AS isolated_scope,
       count(*) FILTER (WHERE metadata_json->>'origin' = 'SYNTHETIC_TEST') AS synthetic_origin,
       count(*) FILTER (WHERE metadata_json->>'real_reportable' = 'false') AS metadata_real_reportable_false,
       count(*) FILTER (WHERE status = 'WITHHELD_NOT_AUTHORIZED') AS withheld_status,
       min(created_at) AS first_snapshot_at,
       max(created_at) AS last_snapshot_at
FROM public.ee01_measurement_snapshots
WHERE campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2';

-- @name ee01_snapshot_bindings
SELECT id, slot_id, question_version, fingerprint, scope, status, q, s, a, v,
       metadata_json->>'manifest_hash' AS manifest_hash,
       metadata_json->>'synthetic_run_id' AS synthetic_run_id,
       metadata_json->>'real_reportable' AS real_reportable,
       created_at
FROM public.ee01_measurement_snapshots
WHERE campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
ORDER BY slot_id;

-- @name explanation_fingerprints
SELECT result_id, question_id, source_fingerprint, registry_sha256,
       prompt_sha256, request_sha256, validation_status, outcome,
       authority, admitted, stale_reason, created_at
FROM project1_ai.explanation_results
WHERE assessment_id = '5d961aa4-a1af-4425-b21e-7c7b7cbdf60a'
  AND campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
ORDER BY result_id;

-- @name release_authority_state
SELECT scope, action, count(*) AS event_count, max(created_at) AS last_event_at
FROM public.cq_release_authority_events
WHERE campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2'
GROUP BY scope, action ORDER BY scope, action;

-- @name a10_admission_state
SELECT count(*) AS admitted_objective_rows
FROM public.m2_bdj_objective_admissions
WHERE assessment_id = '5d961aa4-a1af-4425-b21e-7c7b7cbdf60a';

-- @name collection_state
SELECT campaign_id, respondent_target, lifecycle_state, ended_at, end_reason,
       evidence_cutoff, completion_policy, state_revision, updated_at
FROM public.cq_collection_state
WHERE campaign_id = 'd7d74886-3e6d-4456-84f0-7f628a708ef2';

-- @name synthetic_runs_since_cutoff
SELECT r.run_id, r.owner_user_id, r.origin, r.effective_mode, r.real_reportable,
       r.created_at,
       (SELECT count(*) FROM public.cq_synthetic_cases k WHERE k.run_id = r.run_id) AS case_count,
       (SELECT count(*) FROM public.cq_sessions s
        JOIN public.cq_campaigns c ON c.id = s.campaign_id
        JOIN public.cq_manifest_releases rel ON rel.id = c.release_id
        WHERE rel.manifest_json->'synthetic_test'->>'run_id' = r.run_id::text) AS session_count
FROM public.cq_synthetic_import_runs r
WHERE r.created_at > '2026-12-05 22:10:00+08:00'
ORDER BY r.created_at;

-- @name new_synthetic_case_activity
SELECT k.run_id, k.case_key, k.session_id, s.state, s.revision,
       (SELECT count(*) FROM public.cq_answer_revisions a WHERE a.session_id = s.id) AS answer_revisions,
       (SELECT max(created_at) FROM public.cq_answer_revisions a WHERE a.session_id = s.id) AS last_answer_at
FROM public.cq_synthetic_cases k
JOIN public.cq_sessions s ON s.id = k.session_id
WHERE k.run_id IN ('2d4caf4e-3a64-52ad-84ca-41ed9d425613',
                   '1eeaaac7-d572-5cf3-b7aa-09d527c2a22c')
ORDER BY k.run_id, k.case_key;

-- @name database_wide_latest_activity
SELECT 'cq_sessions' AS table_name, max(created_at) AS latest_at FROM public.cq_sessions
UNION ALL SELECT 'cq_answer_revisions', max(created_at) FROM public.cq_answer_revisions
UNION ALL SELECT 'cq_lifecycle_events', max(created_at) FROM public.cq_lifecycle_events
UNION ALL SELECT 'cq_synthetic_execution_events', max(created_at) FROM public.cq_synthetic_execution_events
ORDER BY latest_at DESC;

ROLLBACK;
