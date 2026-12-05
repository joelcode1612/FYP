# Stage 4 workflow reassignment / Stage 5 redesign — registered milestone

Status: **PENDING_PREREQUISITES**. Registered 5 December 2026. No full reassignment or redesign has begun. This is the implementation contract for the supplied specification, not a proposal to replace it.

Reference branch merge_jed_branch_2; reference commit c71e53c9c4a3. Inspection confirms the working branch and full HEAD c71e53c9c4a37de1a00a645b8b97a14eaca6a3a3; newer dirty functional work must be retained. Do not reset to the architectural baseline.

## Activation gates

| Prerequisite | Current acceptance |
| --- | --- |
| Routing persistence / restricted runtime | SQL and runtime-access proposals unapplied; scoped source wiring implemented with 100 targeted source tests passing, not deployed acceptance |
| CP-QG-13B consent-v2 compatibility | Source/proposal prepared and tested; database still v1-only, migration held |
| Legitimate confirmed pool from authorized genuine cloud | No generated or confirmed questions; no paid execution authorized |
| Adaptive Design Selection | No current candidate/pool/adoption |
| EGD-CS catalogue and adopted policy | No question-bound catalogue or adoption |
| Baseline integrated adaptive execution | Technical tests exist; actual release/session acceptance pending |
| EE-01 and question-level Explanation LLM | No current released measurement/explanation evidence; integration not accepted |

Keep this milestone pending until all gates have verified evidence. When they pass, implement the supplied workflow in this repository without requesting approval again for ordinary safe code changes; migrations/grants/paid execution/adoption/synthetic persistence/fielding/admission still require their own approvals. A browser refresh, status read or stage transition must never grant those authorities.

## Renumbered checkpoints

The supplied CP-01–CP-14 (previously referred to as RD-01–RD-14) are tracked exclusively as RD-01–RD-14 here, distinct from core CP11–CP16.

| New checkpoint | Supplied section | Required implementation |
| --- | --- | --- |
| RD-01 | CP-01 | Stage 4 becomes Question Development & Preparation: genuine authorized QG/recovery; review; explicit pool confirmation; routing consent/generation/validation; independent decisions; routing adoption; evidence/EGD policy decisions; deterministic composition/validation/readiness; one Continue to Stage 5. Never route an unconfirmed/outdated pool. |
| RD-02 | CP-02 | Modify existing Stage 4 components/notifier/data/navigation. Move existing interactive routing/policy controls from Stage 5 without duplication; expose requested/persisted/shortfall/review/pool/routing/evidence/final-validation states and one state-appropriate primary action. |
| RD-03 | CP-03 | Server-derived operation status/reason/current activity/intervention/next action; consistent supplied status vocabulary; blue indeterminate progress unless measurable; no timer percentages; authoritative status restoration; scoped retries; preserve valid outputs and prevent refresh redispatch. |
| RD-04 | CP-04 | Consolidate backend preparation readiness and enforce normal Stage 5 entry, including direct navigation. PR-01 current context; PR-02 verified objectives; PR-03 persisted confirmed pool; PR-04 applicable routing; PR-05 applicable evidence/policy decisions; PR-06 valid final composition; PR-07 no mutation-capable outstanding execution; PR-08 revision/questionnaire identity. Keep publication infrastructure separate; invalidate only affected bindings; no unnecessary new schema. |
| RD-05 | CP-05 | Reconcile dynamic/legacy composition predicates. Permanent objectives are not fixed questions. No automatic insertion of historical Q01–Q13 into dynamic releases. Preserve questions/order/version/measurement/provenance; expose composition mode; reviewed and published identity must match. Preserve historical catalogues/releases. |
| RD-06 | CP-06 | Stage 5 becomes Review & Publish Questionnaire: retrieve finalized questions, respondent preview, requirements and publication only. No QG, recovery, routing LLM, adoption or new evidence preparation. Explain stale prerequisites and link upstream. Post-collection Explanation LLM stays downstream. |
| RD-07 | CP-07 | Modify existing CustomerQuestionnaireStep5 directly. One continuous page, no obsolete tabs; server counts, finalized ordered cards/options/objective metadata, optional order-preserving filter/read-only flow, preview and publication sidebar/button. Dynamic mode has one Customer Questionnaire list and no empty legacy sections. |
| RD-08 | CP-08 | One authoritative actionable publication-readiness panel, real verified counts, reasons/responsible stage/corrective action; distinguish unavailable from zero. Read-only Refresh/Check Status; technical codes/details collapsed. |
| RD-09 | CP-09 | Publication checking/ready/action-required/unavailable/outdated/publishing/published/unknown states. CQ_PUBLICATION_TARGET_UNVERIFIED is infrastructure, not missing questions. Preserve 503/authorization; reconcile unknown outcomes before retry; prevent duplicate publication. |
| RD-10 | CP-10 | Distinguish linear reading from validated adaptive simulation; reuse backend routing/EGD semantics, no frontend replacement algorithm. No real session/answers/counts/LLM/fielding. Label linear honestly if simulation unavailable. |
| RD-11 | CP-11 | Move target/lifecycle controls to post-publication Manage Collection using existing APIs; numeric validated input plus optional 50/100/200/500 choices, persisted/unsaved/saving/failure states; no slider or fake campaign. Preserve privacy, duration, retention, closure and separate fielding/consent. |
| RD-12 | CP-12 | Consolidate existing SiteWise CSS/theme, blue actions/white cards/focus/spacing/type; responsive two-column desktop, stacked narrow layout; no new framework/styles competing with theme; no raw technical metadata in main UI. This does not alter the approved report design. |
| RD-13 | CP-13 | Repeat all supplied 28 acceptance checks for workflow, UI, publication/collection and research integration. **Owner override:** genuine authorized cloud execution is required for live QG/AR/Explanation LLM evidence; mocked/simulated outputs cannot satisfy live acceptance. No new isolated database/application environment. Hermetic unit checks may exercise mechanics but are labelled as such. |
| RD-14 | CP-14 | Deliver exact file/class/method changes, before/after workflow diagrams and UI screenshots, compatible API changes, moved/removed controls, automated/browser results, per-RD PASS/FAIL/BLOCKED/NOT_APPLICABLE, defects/limits. Implement verified safe changes after gates, not recommendations alone; never fabricate passing evidence. |

All RD checkpoints are presently BLOCKED_BY_PREREQUISITES, not PASS or cancelled.

## Registered file scope and dependency inspection

All eight supplied frontend Dart files exist: stage_four_question_development.dart, adaptive_design_cards.dart, adaptive_routing_card.dart; stage4_development_notifier.dart; stage4_question_development.dart and routing_design_api.dart; assessment_workspace_page.dart; customer_questionnaire_step5.dart, under fyp_jaspr_web/lib/features/assessment/ and their supplied subdirectories.

Current CustomerQuestionnaireStep5 still mounts _designSection(), _executionPolicyReview(), AdaptiveDesignCards and AdaptiveRoutingCard, alongside publication/collection state. Those are the future move boundaries; they are not duplicated into Stage 4 now. Existing routing APIs are stage-neutral and the new routing-specific persistence dependency must remain reusable from Stage 4. Publication composition carries the authenticated actor explicitly and reads routing through the same restricted persistence path, supporting future preparation/review separation without a second architecture.

Backend scope remains the supplied readiness/progress/completion/pool/routing/composition/publication APIs and services. Verify latest names/dependencies before activation. CSS scope remains sitewise_cq_step5.css, sitewise_stage5_publication.css, sitewise_stage4_question_development.css and existing index/theme assets. Keep the supplied method checklist for CustomerQuestionnaireStep5 and recheck current names before editing.

## Standing constraints

Approved questionnaire-based seven-section report, R01–R12 controls, historical versions, synthetic provenance, owner access and RLS remain intact. Mobile questionnaire/routing and Stage 5 responsive acceptance remain in scope; only mobile report-layout acceptance is excluded. No stage reassignment, report refinement, migration, grant, paid call, automatic review/selection/consent/adoption, publication or fielding is authorized by registration.

Next action: finish core CP11–CP16 approval/execution prerequisites. Update this register and the owner checklist only when evidence changes a gate, then execute RD-01–RD-14 as the already requested implementation milestone.
