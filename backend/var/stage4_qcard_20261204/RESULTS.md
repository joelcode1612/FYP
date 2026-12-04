# CP-S4-QCARD — deployed question review cards

Latest local merge_jed_branch_2; existing frontend8090 and PostgreSQL5544. No question/review/selection/consent writes, paid calls, migration or publication.

## Implemented

Question card header displays readable question number, response format and persisted review status. Stem is prominent and unchanged. Compact metadata retains objective, Validation/Exploration, actual pool membership and concise origin. Long identities, BCB hashes, run/batch, detailed provenance, measurement rules and denominator codes are within More details. Existing _measurementDetails is nested there. Unreviewed response options expand by default. Intended-answer completion is explicit.

Existing recordIntention/_nextIntention are retained. Single-choice options expose radio semantics and circle indicators; multiple-choice exposes checkbox semantics and square indicators. Response codes/labels are unchanged; existing exclusive-option/cardinality behavior retained. Choice format aliases consistently use multiple-choice behavior.

Existing reviewV7Question handler now uses an injectable port implemented by the same StageFourFiveApi endpoint; no new review endpoint or service. It has assessment-binding and busy guards. Approve is primary and Reject outlined; successful authoritative candidate readback removes both and shows recorded status. No optimistic approval, automatic selection or question disappearance. Failed save retains prior status; successful save followed by failed readback keeps the prior status and card, reports stale readback, and disables unverifiable actions until refresh. The question panel previously hid cards whenever questionsError existed; corrected to keep saved cards visible.

BCB pools/collapse/objective grouping, original generated wording/options, one bottom-left Use question selector, right selection status, deferred advisories and atomic confirmation preserved. Main Stage4 connector issue is separate; this task does not falsely alter its completion.

## Modified files

- fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart — _questionCard, _executionLine, nested _measurementDetails, choices, footer and stale-card rendering.
- fyp_jaspr_web/web/sitewise_stage4_question_development.css — scoped qtop/qbody/qprov/qoptions/choices/choice/qfooter review styles.
- fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart — existing reviewV7Question port, binding guard and readback error cleanup.
- fyp_jaspr_web/lib/features/assessment/data/stage_four_five_api.dart — review interface over unchanged actual endpoint.
- fyp_jaspr_web/test/stage_four_question_development_test.dart — pending/approved/rejected/refused/readback-failed regression cases; existing selected/confirmed tests retained.

## Verification

21 targeted frontend tests passed. Verified pending options expanded, successful approve/reject statuses, buttons removed after authoritative readback, failed review/readback show no false success, cards retained, no automatic selection, existing selected/confirmed/intended-answer/consent/atomicity regressions. Analysis has no errors/warnings;22 informational style/override findings. Jaspr release build passed; deployed JS and CSS exactly match build/source bytes (DEPLOYMENT.json). Frontend-only update needs no backend restart.

DB unchanged:80runs,28questions,75selection events,150consents; exact question identities, immutable question hashes and review states unchanged. DATABASE_BEFORE.json and DATABASE_AFTER.json capture readback.

Screenshot limitation: local browser access is unavailable for this chat, confirmed at verification attempt. No actual after screenshot or authenticated browser acceptance is claimed. Do not substitute a mocked screenshot. Refresh the actual Stage4 page to load deployed cards. This remains the outstanding visual acceptance item.
