# CP06 — Stage 4 question cards

Implemented and deployed to the existing SiteWise server on port 8090, using project1_pg18_migrated_tests on PostgreSQL port 5544.

## Changes

- Moved the original Use question selector from qtop to qfooter; one selector per card, unchanged toggleQuestion handler and backend eligibility.
- Footer selection status responds to local notifier state and distinguishes it from the last persisted pool confirmation.
- Added research objective ID/name, Validation/Exploration purpose, authoritative confirmed-pool membership, generation batch when supplied (otherwise explicitly a generation run), and current applicability.
- Added More details for original/current revision and context fingerprints, applicability reason, question identity, run identity and backend blockers.
- Exposed the existing applicability verdict as read-only metadata on the confirmed-pool response; no eligibility or authorization rule changed.
- Retained grouping, response options, expected answers, approval/rejection, confirmation, objective selection, generation and status rail.

## Actual verification

- 10 targeted frontend tests passed, including card placement/count, historical applicability, metadata, immediate status changes and intended-answer confirmation recovery.
- Dart analysis: no issues. Production Jaspr build succeeded.
- 10 existing canonical coverage/backend tests passed. Four applicability cases additionally checked without writes.
- Served JavaScript and stylesheet both returned HTTP 200 and matched the newly built files exactly. Both health endpoints returned HTTP 200.
- Actual current revision-51 pool: seven confirmed questions; 18 applicability records. Before/after database reads show identical question selections, versions and intended responses. No owner decisions were written by this change.
- No cloud calls, migrations, publication or PostgreSQL restart.

## Verification limits

The browser controller ended Computer Use because it could not establish the current Windows browser URL with sufficient confidence. Genuine before/after application screenshots and authenticated browser refresh acceptance were not obtained. The native component checks are not represented as browser acceptance. Reload Stage 4 to load the deployed frontend; manual acceptance remains pending.

## Files

- fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart
- fyp_jaspr_web/web/sitewise_stage4_question_development.css
- fyp_jaspr_web/lib/features/assessment/data/stage_four_five_api.dart
- backend/src/sitewise/services/confirmed_question_pool.py
- fyp_jaspr_web/test/stage_four_question_development_test.dart

Deployment hashes and preserved database readbacks: this directory's DEPLOYMENT_VERIFICATION.json, BEFORE_POOL_READBACK.json and AFTER_POOL_READBACK.json. Original served JavaScript and stylesheet were retained here for rollback.
