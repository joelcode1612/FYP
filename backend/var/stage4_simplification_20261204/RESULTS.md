# Stage 4 targeted simplification — deployed 4 December 2026

Branch merge_jed_branch_2; dirty local changes preserved. Existing application8090 and PostgreSQL5544/project1_pg18_migrated_tests. No cloud call, consent grant, approval, confirmation, migration or publication performed by this change.

## Completed

- Existing manifest-bound consent pathway retained (execution-preview → execution-consent → generate). Proposal-bound legacy consent was not substituted.
- Generate questions opens one consent dialog. The approved handler verifies a granted receipt with the exact manifest hash then automatically dispatches once. Cancel and refused consent dispatch nothing. Original objectives, quantity, assessment and confirmation are captured; controls cannot change the open request. Backend manifest hashing still binds BCB, provider, limits and per-objective authorization. Single-use consent and existing unresolved-execution recovery remain enforced; no automatic paid resend.
- Consent primary content is concise: external AI processing, objectives, quantity, provider, purpose, acknowledgement. Required data/plan/limits/authority details remain expandable. Cancel left; Approve & Generate right. No Generate again or second dispatch action.
- Right rail now contains seven state-derived checklist items. During execution it shows execution progress, completed executable requests and new committed questions. After execution it shows generated/selected/confirmed counts. Technical counts, shortfall/yield and identifiers are in More details. One existing Continue control and server navigation checks retained.
- Research restrictions enumerated in DEFERRED_RULE_REGISTER.md are advisory for development only. Ownership, objective authorization, approval, provenance, schema, digest, intentions, duplicate and stale-context/pool safeguards remain hard requirements. Original BCB pools and nested objectives remain unchanged; no automatic selection or movement of advisory cards.
- Existing atomic whole-pool confirmation retained. confirmed_question_pool exposes deferred metadata; affected development-only pools are refused by publication with CQ_DEFERRED_RESEARCH_REVIEW_REQUIRED. This does not modify historical releases.
- Scoped CSS adds checklist indicators and responsive consent dialog; no global stylesheet or workspace navigation changes.

## Verification

15 frontend tests passed, including approve/cancel/failure consent paths, exact frozen quantity/objectives, prevention of repeat dispatch, refresh/intention preservation and atomic refusal. Six backend tests passed, including advisory-vs-hard integrity separation, development publication refusal and existing atomic/accounting regressions. Dart analysis has no errors or warnings;12 informational brace-style findings. Jaspr release build passed; served JS and scoped CSS match source/build bytes exactly. Existing backend restarted; PostgreSQL not restarted.

DB unchanged before/after:80runs,28questions,56selection events,150consents. Read-only owner-bound selection service returns policy S4-DEFERRED-RESEARCH-REVIEW/1,7advisory questions and6hard-blocked records. Hard-blocked records still require legitimate review/authorization/integrity resolution.

Before screenshot and exact14-checkbox draft/intention inventory captured in UI_BEFORE.png/UI_BEFORE.json. Browser access became unavailable for this chat before post-deployment verification. Therefore no after screenshot or authenticated visual acceptance is claimed. No page reload or owner draft changes were performed after control became unavailable. Actual Approve & Generate was tested with offline ports only, because no paid execution is authorized.

## Modified files

- backend/src/sitewise/services/v7_question_selection.py — retained full rule engine; hard/advisory projection and development policy metadata.
- backend/src/sitewise/services/confirmed_question_pool.py — authoritative development-only metadata.
- backend/src/sitewise/services/dynamic_cq_publication.py — preserve production boundary for deferred pools.
- backend/src/sitewise/project1/qg_v7_input.py — document preserved factual generation readiness versus deferred selection applicability.
- fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart — frozen consent request, automatic one-time dispatch, cancellation and selection preservation.
- fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart — settings, existing consent form, checklist rail and advisory card text.
- fyp_jaspr_web/web/sitewise_stage4_question_development.css — scoped checklist/dialog styling.
- fyp_jaspr_web/test/stage_four_question_development_test.dart and backend/tests/test_s4_integrity.py — targeted regressions.
- deliverables/STAGE34_STAGE5_INTEGRATION_RECOVERY/14_OWNER_DECISION_REGISTER.md — owner deferral checkpoint entry.

Evidence: DB_BEFORE.json, READBACK_AFTER.json, SELECTION_AFTER.json, UI_BEFORE.png, UI_BEFORE.json, DEFERRED_RULE_REGISTER.md, server.out.log/server.err.log. Remaining: actual browser visual acceptance and post-deployment screenshot once controller access is restored; no cloud execution needed for that check.
