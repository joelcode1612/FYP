# CP-S4-SCOPE — Research scope and mandatory-input display

Implementation baseline: latest dirty merge_jed_branch_2 local working tree. No branch switch, paid cloud call, migration, approval, confirmation or publication.

## Changes

Permanent objectives retained. Approved additional objectives shown only above zero. Eligible in this batch and Held objectives removed. Selected for generation is selected / total available objective records in both scope and objective header. Missing mandatory inputs are presented independently of generation or objective holds, with canonical field identity, human-readable registered question label, Stage2 and action guidance. Empty successful result displays green “All required inputs completed”, never a zero-valued missing row. One Complete missing inputs callback uses the existing _openStageWhenEnterable(record,'business_requirements') navigation. Existing stage-entry checks retained.

Read-only GET /api/v1/m2/assessments/{id}/required-inputs uses existing entrepreneur authentication and M2Service/SqlModelM2Repository. It reuses the registered Stage2 required-declaration validator and Restored V3 applicability projection; inactive adaptive items are not reactivated by generic requiredness. Canonical item_key deduplicates fields regardless of objective association. Optional supporting context and accepted undecided declarations are not invented mandatory fields. Measurement-specific exact-offer prerequisites remain separate in objective details and original generation readiness. Confirmed-context currency is returned explicitly; unavailable reads never display all-complete.

State load fetches required declarations alongside candidate reads and guards assessment binding. Missing-input guidance can also be retrieved when an incomplete declaration invalidates the normal Stage4 confirmed-context binding; generation remains blocked. Seven-step checklist, manifest consent/auto-dispatch, BCB pools, bottom-left selectors and atomic confirmation remain intact. Completed checklist ticks retain scoped blue styling; pending items are not falsely completed. Required-input success indicator is green. Main Stage4 circle remains backend-owned.

## Source files

- backend/src/sitewise/services/stage4_required_inputs.py — pure required-field projection and existing service read adapter.
- backend/src/sitewise/api/v1/m2.py — owner-authenticated read-only required-input endpoint.
- fyp_jaspr_web/lib/features/assessment/data/stage_four_five_api.dart — required-input read port.
- fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart — state/load and unconfirmed-context guidance.
- fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart — scope, objective header and missing-input display.
- fyp_jaspr_web/lib/features/assessment/presentation/pages/assessment_workspace_page.dart — existing Stage2 navigation callback only for this change; unrelated pre-existing local changes preserved.
- fyp_jaspr_web/web/sitewise_stage4_question_development.css — scoped green completion and missing-field accents; blue checklist retained.
- backend/tests/test_stage4_required_inputs.py and fyp_jaspr_web/test/stage_four_question_development_test.dart — targeted regressions.

## Verification

17frontend tests passed;13backend tests passed. Cases include all-complete, one missing, multiple fields, canonical shared-field deduplication, optional field, explicit undecided, inactive conditional, zero additional and positive additional counts, and existing consent/selection/atomicity regressions. Dart analysis has no errors/warnings,18 informational brace-style findings. Python compilation passed.

Actual assessment15ad0136-6b51-4ce7-aeb8-762f7db41119 revision51: all required inputs completed; current confirmed context valid. QG run/question/selection/consent counts before/after unchanged at80/28/61/150. These reflect current owner records; this task appended no selection event. The deployed endpoint rejects unauthenticated HTTP access with401. Owner-scoped service read uses actual existing DB. Browser controller unavailable for this chat, so authenticated browser visual acceptance and screenshot are not claimed. No token extraction or authentication bypass used.

Evidence: STAGE2_SOURCE.json, REQUIRED_INPUTS_BEFORE.json, REQUIRED_INPUTS_AFTER.json, COUNTS_BEFORE.json, DATABASE_API_READBACK.json, DEPLOYMENT.json, server.out.log/server.err.log.

Deployment verified: release build passed; served JS/CSS match the final build, health200. Blue completed-checklist CSS and green mandatory-input-completion CSS are present in the deployed stylesheet. Browser visual acceptance remains unavailable.
