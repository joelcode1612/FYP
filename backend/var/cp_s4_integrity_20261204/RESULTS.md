# CP-S4-INTEGRITY — deployed results, 4 December 2026

Branch: merge_jed_branch_2; latest dirty local tree retained. Application8090, PostgreSQL5544/project1_pg18_migrated_tests. No paid dispatch, migration, approval, publication or historical response change.

## Confirmation defect and evidence

Selection was coupled to eligibility in candidates(): selected became false whenever selection_blockers was nonempty. Historical event binding also correctly excludes revision44 decisions from revision51, but the original intended-answer projection discarded those historical planning answers. The frontend previously used separate SELECT and CONFIRM transactions, and performed DESELECT operations first; a partial refusal could therefore leave a smaller persisted subset. Draft-only choices have no durable server event until confirmation.

The original failed click did not save all HTTP response bodies or a durable draft-ID snapshot. Accordingly, this readback identifies the eight absent IDs from the prior twenty-row inventory; it does not invent an exact historical HTTP refusal for each. Six have only revision44 confirmations; four of those additionally require compatibility review. Two have no selection event. The remaining12 have current selection decisions; nine are accepted in current pool.

| Question | Latest persisted decision | Current blocker |
|---|---|---|
|v7:4ce6bf30-c414-562c-a23c-46ca329515f3|CONFIRM at revision 44|Previous-context decision only|
|v7:4b8709ef-70d9-567d-b7a3-fa26cac6d3d7|CONFIRM at revision 44|QUESTION_CONTEXT_COMPATIBILITY_REVIEW_REQUIRED|
|v7:7d89fe57-0047-550a-942e-24dfbab0592a|CONFIRM at revision 44|QUESTION_CONTEXT_COMPATIBILITY_REVIEW_REQUIRED|
|v7:a7cbab8c-9771-51d5-bc3e-95322293436f|CONFIRM at revision 44|QUESTION_CONTEXT_COMPATIBILITY_REVIEW_REQUIRED|
|v7:fdd4b1b6-5889-57ae-a63a-1cd6f5a3f5b5|CONFIRM at revision 44|QUESTION_CONTEXT_COMPATIBILITY_REVIEW_REQUIRED|
|v7:0f767905-a193-5735-8b98-a08188c4a0f3|CONFIRM at revision 44|Previous-context decision only|
|v7:42374237-bf57-55f2-86bf-1927347928de|No selection event|No persisted owner selection/intention|
|v7:ac2e0b21-9bf7-5ec4-bdd7-9d4df779ceed|No selection event|No persisted owner selection/intention|

## Implemented atomic contract

Owner explicitly approved POST /api/v1/m2/assessments/{id}/qg-v7/confirmed-selection. Body: confirmation_id, expected_revision, expected_bcb_fingerprint, expected_pool_fingerprint, questions[{question_id,expected_option_codes}]. Existing entrepreneur authentication/RLS retained. One assessment-lock transaction validates every item, provenance, approval, compatibility, intended codes/cardinality/exclusivity and duplicates before appending any CONFIRM or DESELECT event. Stale context/pool is refused. Errors name every blocked item and leave previous events unchanged. Historical planning intentions are retained only when their immutable question digest matches; this confers no confirmation.

## Generation accounting

Observed ten-request campaign450e403a-7a7c-43d5-b3b4-28364e4ae607:10requested,7held,3dispatched,2persisted,1validation rejection QG_ABSTENTION_WITHOUT_MISSING_FACTS; all executable requests terminal. Correct completion100%, yield20%, shortfall8. The rejected request was not an HTTP provider execution failure. No evidence this campaign stopped prematurely.

Latest owner campaign94c200bd-80ec-4a4b-b108-062a39cb8baf:20requested,11executable,9held,8persisted,2validation rejected,1provider execution failed. Completion100%, yield40%, shortfall12. Outcome counts sum20. The service now emits per-slot exclusive accounting, records the initial campaign plan and worker start evidence for future executions, and counts question commits rather than provider drafts. Status matches artifacts against owner/assessment/confirmation/context authorization records and verifies committed question IDs. No historical artifacts rewritten.

Frontend rail uses frozen campaign quantities and identity, separate execution completion and yield, all outcome categories and shortfall. Newly starting dispatch ignores previous campaign reads. Existing bounded serialized refresh and assessment/epoch guards remain. Draft selections and intended-answer overrides are preserved across read-only refresh and refused confirmation. New questions are not automatically selected.

## Actual application acceptance

Signed-in Chrome loaded28 questions in two BCB pools. Existing14-checkbox draft and VI/SOC intentions were recorded before deployment reload and restored through normal UI afterward; no new owner choice was invented. Confirm14 returned HTTP409 V7_POOL_VALIDATION_FAILED for b528e4c7…,cc7c8927…,8a5cee72…. UI retained14 requested,11compatible,9confirmed within selection,3unresolved. Subsequent Refresh saved questions retained14. No SELECT/CONFIRM/DESELECT events were appended: DB before/after80runs,28questions,56pool events, same question-ID set. Current application status GET and all question/pool GETs returned200.

Jaspr release build passed; served JavaScript exactly matches SHA2564d21a07d8d1604e7d09226c846b287fd231ca686ad3c86a6a622e34503919498. Existing backend restarted on8090; PostgreSQL was not restarted.

## Regression results and limits

12frontend tests passed, including20draft/12previous-confirmations atomic refusal and refresh preservation, persisted-count parsing, existing intention and stale-card tests. Four backend regressions passed:20/12/8no-write validation, ten-slot reconciliation, mutually exclusive pending/running/duplicate/abstained/existing/persistence/provider outcomes and out-of-order completion, and no-commit/no-success. Dart analysis: no errors or warnings; eight informational brace-style findings. Python compilation passed.

No new cloud execution was used to demonstrate live in-flight arrivals. Successful atomic replacement writes were not exercised against owner data because no new pool confirmation was authorized for valid replacement; actual refusal/no-write path was verified through authenticated UI/API and DB. A process crash with no terminal evidence remains unresolved rather than being guessed as failed. No claim that the original eight were all incompatible, or that the current pool is fully confirmed.

## Modified source locations

- backend/src/sitewise/services/v7_question_selection.py: source intentions, pool fingerprint, atomic validator/writer.
- backend/src/sitewise/api/v1/qg_v7_generation.py: strict owner-bound whole-pool request and endpoint.
- backend/src/sitewise/services/legacy_qg_generation.py: initial plan/start evidence, commit-based output and exclusive accounting.
- backend/src/sitewise/services/qg_generation_status.py: authenticated campaign reconciliation.
- fyp_jaspr_web/lib/features/assessment/data/stage_four_five_api.dart: draft-selection projection and atomic confirmation client.
- fyp_jaspr_web/lib/features/assessment/data/qg_generation_api.dart: committed-count and campaign accounting parser.
- fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart: atomic confirmation, selection preservation and campaign isolation.
- fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart: separate selection/confirmation and execution/yield counters.
- backend/tests/test_s4_integrity.py; fyp_jaspr_web/test/stage_four_question_development_test.dart.

Evidence: READONLY_BEFORE.json, QUESTION_DECISION_TRACE.json, TEN_REQUEST_RECONCILIATION.json, STATUS_AFTER.json, DATABASE_AFTER.json, UI_BEFORE.png, UI_AFTER.png, UI_AFTER.json and server.out.log.
