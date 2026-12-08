# Final FYP System Acceptance Report

Date: 6 December 2026 (MYT). Decision: **OPTION A APPROVED BY OWNER; ARCHITECTURE FROZEN**.

Overall status: **DEVELOPMENT DEMONSTRATION AVAILABLE; FINAL ACCEPTANCE INCOMPLETE**.
Owner acceptance: **PENDING REVIEW**. Production fielding and production security acceptance are outside this acceptance scope.

## Final implemented architecture

The existing Stage 2 confirmed Kota Damansara Business Context Brief, Stage 3 entrepreneur objective selection (O01–O06 plus approved additional objectives), Stage 4 versioned Question Generation and owner confirmation, Adaptive Routing Design, evidence catalogue adoption, EGD_CS_READY_SET/1 runtime, Stage 5 release/campaign publication, normal mobile Surveys participation, PostgreSQL response/event/receipt storage, EE-01 measurement, and existing Jaspr report remain the implementation.

One FastAPI server serves the compiled Jaspr frontend and API on port 8090. The local database is Final_Location_Analysis on port 5432. Existing authentication, consent, restricted principals, RLS and admission controls remain active. No new engine, subsystem, schema or questionnaire was introduced in this completion work.

### Preserved business and technical instruments

| Binding | Value |
|---|---|
| Business assessment | MD-01755 / marketplace 25f6e217-4b00-476c-85ef-69ac2eb5c523 |
| M2 assessment / revision | 5d961aa4-a1af-4425-b21e-7c7b7cbdf60a / 14 |
| Business release | 889cb1ae-4628-5365-b968-6db9aa35f96d |
| Business campaign | d7d74886-3e6d-4456-84f0-7f628a708ef2 |
| Business questionnaire quantity | 11 distinct questions; maximum 15 |
| Manifest SHA-256 | 13529c91a64fb63c18dc9fca90871017c87bb490af5bf20f8e6a8c26ffc0e85a |
| Policy SHA-256 | dfad05d159ceeb17961a4a5e5fa9b9b6f6fed7926f58feb751b88ef1fe33eb9c |
| Adopted execution policy | EGD_CS_READY_SET/1; adoption c14adcaa-f737-45ee-b05d-9e89a94183f2 |
| Completed human pretest | 36ad314b-aeab-4b3b-b7e7-ae4764da49dc |
| Technical run | 1eeaaac7-d572-5cf3-b7aa-09d527c2a22c |
| Separate technical release | 819f0c53-9c08-50c5-bc16-a0d1f1481d03; six questions |

The business publisher is jedthj-wm23@student.tarc.edu.my and the human development-pretest respondent is tabhello1612@gmail.com. Account identities, roles and passwords were not changed. Historical QG usage remains 43/45; zero additional cloud calls were made. The earlier successor and office-lunch proposals are superseded implementation plans and retained only as history/future work.

## Verified functionality and evidence

| Area | Status | Actual basis and limit |
|---|---|---|
| Release and question persistence | PASS_READ_ONLY | Fresh manifest/policy hashes validate; 11 released questions. No republish. |
| Cross-account normal Surveys participation | PASS_PRESERVED_EVIDENCE | Owner completed human pretest on device 22c9eedb using the normal Surveys pathway. Existing consent, answer/objective and device screenshots are preserved. This is bounded development participation, not ordinary customer recruitment. |
| Consent, answers, EGD-CS and submission | PASS_PRESERVED_AND_FRESH_READBACK | Original pretest readback has 11 presented/answered questions and resolved mandatory requirements. Fresh service read reports SUBMITTED / NORMAL_COMPLETE / COMPLETED with original receipt intact. |
| Receipt integrity | PASS_READ_ONLY | Exactly one owner receipt; payload hash validates and remains 05d8391e3a850be9c94c8e1c4d46d27321139f2e7e597f65b63896b2b13ecd79. |
| Pause/resume | PASS_PRESERVED_EVIDENCE | Prior separate lifecycle session records PAUSE and RESUME; not claimed to have been exercised in the owner's submitted attempt. |
| Five adaptive behaviors | PASS_PRESERVED_TECHNICAL_EXECUTION | Seven persisted six-question journeys demonstrate branching, skipping, early completion, normal completion, screen-out, nonresponse and revision. This does not prove those routes exist in revision 14. |
| EE-01 charts | PASS_OPERATOR_READBACK | 11 current rows; all option arrays and measurement objects match the previous report exactly. Human pretest remains excluded from customer/synthetic measurement provenance. |
| Entrepreneur expectations and comparisons | PASS_OPERATOR_READBACK_11_OF_11 | Each exact released version has a bound deterministic synthetic comparison, with ties and per-option denominators. |
| Context-aware interpretation | PASS_SOURCE_AND_OPERATOR_READBACK | All 11 panels available through existing question-chart assembly; objective, expectation, concept, implications and limitations are separate fields. Deterministic offline template, no new LLM narrative. |
| Historical explanations | PASS_COMPATIBILITY | All 11 historical explanation payloads unchanged; three are saved LLM technical outputs and eight are offline fixtures. |
| Stage progress | PASS_OPERATOR_READBACK | Correct canonical fyp.assessment timestamps plus current M2 evidence produce COMPLETE for all five stages, 100%. The earlier incomplete-input operator probe was replaced by this complete readback. |
| Browser publication status | OPEN_UI_VERIFICATION | Persisted release is valid; previous browser showed PREVIEW/Ready to publish. Updated Chrome display has not been verified. Do not republish to reconcile a label. |
| Concurrency/write barrier | FAIL_KNOWN_DEFECT | Live barrier still lacks gate_key acquisition. Prior 40P01 failures remain valid. Sequential success is not concurrent safety. |
| Post-deployment authenticated Chrome | BLOCKED_TOOL_RUNTIME | Browser Node runtime fails with “failed to write kernel assets: The system cannot find the path specified. (os error 3)”; reset/retry also fails. No new Chrome screenshot is claimed. |
| Final mobile display | NOT_RECHECKED_THIS_EXECUTION | Prior submitted/completed Surveys screenshots preserved; no reset, withdrawal or resubmission. |

Evidence files in this directory:

- FINAL_DEPLOYMENT_AND_INTEGRITY_READBACK.json and FINAL_QUESTION_CHART_OPERATOR_READBACK.json — fresh restricted-service/operator readback, explicitly not Chrome authentication.
- FINAL_CHART_AND_HISTORY_COMPARISON.json — 11/11 unchanged options, measurements and explanation payloads.
- FINAL_LIFECYCLE_READBACK.json — submitted owner session is COMPLETED while production authority remains false.
- FINAL_PROGRESS_OPERATOR_READBACK.json — five stages COMPLETE / 100% using canonical assessment timestamps.
- REV14_HUMAN_PRETEST_POSTSUBMISSION_READBACK.json, REV14_HUMAN_PRETEST_COMPLETION_22C9.png and REV14_SURVEYS_AFTER_SUBMISSION_22C9.png — original owner attempt and device evidence.
- CHROME_ACTUAL_VERIFICATION_20261206.md, CHROME_EE01_VALUE_COMPARISON_20261206.json and CHROME_EE01_CHART_01_20261206.jpg through CHROME_EE01_CHART_11_20261206.jpg — preserved earlier actual Chrome verification, not new-panel screenshots.
- ../adaptive_technical_demo_20261206/v2/DEMONSTRATION_GUIDE.md, DATABASE_READBACK.json, PERSISTED_JOURNEY_RESULTS.json and journeys/ — exact technical questions, routes, events and receipts.

## Minimal corrections made

1. The report's expectation query was using the restricted EE-01 connection to read m2_qg_v7_pool_decisions. PostgreSQL correctly denied it and report assembly returned an empty inventory. The query now uses the existing M2 connection in a read-only transaction with project1.actor_id set to the owner. No privileges or policies changed. All 11 report rows now return.
2. Context validation rejected exact copied question labels/reference periods containing numerals. Only verbatim trusted instrument fragments are removed before checking narrative numerical claims. An added regression accepts exact reference-period wording and rejects reusing its number as an invented response count. EE-01 remains the numerical authority.
3. The respondent lifecycle display called a valid submitted development session UNRESOLVED because its production screen disposition was unresolved. The additive lifecycle projection now reports COMPLETED for a submitted NORMAL_COMPLETE or EARLY_COMPLETE result. This changes no stored routing, receipt, evidence sufficiency, production eligibility or admission.

## Actual test results

| Verification | Result |
|---|---|
| Backend explanation context, real service routing hook, EGD ready-set, transition execution and dynamic progress composition | **78 passed in 3.29s**, FINAL_TARGETED_TEST_RESULTS.log |
| Four Jaspr report suites: question-chart binding, explanation section, chart section, report composition | **55 passed** in this execution |
| Fresh report context availability | **11/11 PASS**, exact identity/provenance checks in verify_final_fyp_readonly.py |
| Saved chart/explanation compatibility | **11/11 PASS**; options, measurement and historical explanation objects unchanged |
| Existing compiled frontend vs served HTTP bundle | **PASS**, SHA-256 4bffa989ba3e57ea9b16ddabbf9271d926e10696e89db2fa4560d2cfe9ff32a7 |
| Backend health following final reload | **PASS**, /health status ok and QG duplicate/unknown-outcome guard loaded |

These targeted checks are not whole-repository regression or concurrent database acceptance. The prior local-agent CP15/101-test evidence is reused, not rerun or newly claimed.

## Deployment verification

Before each controlled backend reload, a read-only pg_stat_activity check found no other active database transaction. Both cp12 operations remained COMPLETE. The existing server process was checked against its exact uvicorn command before stopping it. The existing repository launcher restarted the backend; no schema migration ran. Startup logs confirm database auto-create disabled and zero resumed explanation jobs. Existing USB forwarding was reinstated by the launcher. No APK rebuild was requested.

Startup command, run from the repository root:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\run-sitewise.ps1 -Port 8090
```

Current source is deployed through the existing launcher and the existing verified Jaspr build is served byte for byte. FINAL_BACKEND_RELOAD.log and FINAL_BACKEND_RELOAD_ERROR.log record the last reload. Browser authentication and visual verification of the changed panels remain outstanding because the Chrome tool runtime cannot initialize. Restarting the Codex application and reconnecting its Chrome extension to the signed-in SiteWise tab is the next tool-recovery action; no browser login or credential change is required by the backend deployment.

## Known defects and limitations

| Severity | Finding | Required disposition |
|---|---|---|
| High | Shared write-barrier lock ordering permits writer deadlocks | Concurrent acceptance is blocked. Existing DD-116 candidate expects 92 triggers/zero operations, while this database has 60 triggers/two completed operations. Rehearsal, preserving discard exclusion, rollback and target-specific acceptance are required before application. No migration or weakened barrier was deployed. |
| High research limitation | Selected-objective completeness is not independently guaranteed by the adopted catalogue | CP14 stays DEFERRED_BY_OWNER. Do not claim universal objective completeness or adopt a conditional successor. |
| Medium | Nested historical trace scope can read PRODUCTION under outer ISOLATED_TEST | Authoritative outer grant is isolated and production authority false. Existing hashed rows/receipts remain intact. Changing replay semantics could invalidate historical receipt equality; no silent rewrite or deferred scope-policy resumption occurred. |
| Medium | Dynamic screen_disposition remains UNRESOLVED for an isolated completed test | Lifecycle is now correctly COMPLETED; this field remains a separate production eligibility/receipt semantic limitation. |
| Medium | Stage 5 PREVIEW/publication and assessment status labels previously disagreed with persisted completion | Backend five-stage readback is now reconciled as 100%; browser label acceptance remains pending. |
| Verification blocker | Chrome runtime cannot initialize | Current report panels are source/component/operator-verified, not visually accepted in authenticated Chrome. |
| Acceptance limit | Production evidence/admission and real customer recruitment absent | Intentional scope boundary. Synthetic/human pretest cannot become customer findings or commercial recommendations. |

Concurrency remains a genuine critical acceptance blocker; this report does not mark baseline final acceptance complete. No new architecture proposal is initiated.

## Demonstration instructions

1. Keep the backend running at http://localhost:8090. In Chrome sign in as the student publisher. Open Assessments, locate MD-01755 and use **View report**. Direct report route: http://localhost:8090/entrepreneur/assessment-report?assessment=25f6e217-4b00-476c-85ef-69ac2eb5c523. The older assessments?stage=assessment_report URL was observed to show Stage 5 instead.
2. Explain the confirmed Kota Damansara BCB and eight selected objectives, the 11 confirmed questions, actual QG/AR adoption and the preserved published release. Show the original tabhello pretest submission/completion evidence. Do not answer, reset or resubmit the completed session.
3. Refresh the report after deployment. For each question show entrepreneur expected option, EE-01 chart, deterministic comparison, interpretation and limitations. O01 expected NOT_AT_ALL_INTERESTED has count 2/V9 and is tied for highest frequency; O03 MANDATORY_CHARGES has count 1/V9, tied; AO03 PARKING has count 1/V9 and is not highest. These are synthetic test distributions. They do not establish customer demand.
4. Identify the richer panel as a deterministic offline template, and the three preserved technical LLM outputs as historical LLM results. Do not call the new deterministic panel an AI-generated narrative. No new model call was authorized.
5. On the owner account with developer-preview authority, open Surveys → Developer-only synthetic inspection → technical run 1eeaaac7-d572-5cf3-b7aa-09d527c2a22c. Use the preserved completed cases/traces for the five behaviors. The six-question instrument is separate from revision 14.
6. Explain the existing paths: YES→APP→EASY→FULL→WAIT (branch/normal); YES→OTHER→FULL→WAIT (skip both ease items); YES→APP→EASY→SHORT (early completion); NO (qualification screen-out); COUNTER→DIFFICULT→FULL→WAIT after qualification YES (normal). Refused mandatory evidence prevents sufficient completion. The saved REVISION case changes APP to COUNTER, invalidating app follow-up applicability while preserving history.
7. Compare early path 4 questions with its applicable full path 5: one optional item omitted, 20% fewer presentations. Do not compare against six as if every item were applicable; do not claim randomized efficiency or objective-completeness proof.
8. Use a fresh already authorized reserved case only if its current state permits it. A terminal session supports one completed attempt; preserve all prior cases. No new sessions or authorities were created here. Device 22c9eedb remains the latest owner-used device; the older technical guide's device assignment must not be treated as a current connection check.

## Deferred future improvements

AO01 successor, expanded applicability/OR predicates, whole-questionnaire coordinated planning, coordinated multi-candidate QG, independent objective-to-required-evidence validation, reviewed AND/OR obligations, supplementary planning, enhanced refusal/alternative-evidence/partial-submission policies, expanded eligibility/termination and scope/receipt redesign remain future work. CP14 is DEFERRED_BY_OWNER — CONDITIONAL_FUTURE_EXECUTION and inactive. Comprehensive RLS/security work remains DEFERRED_BY_OWNER, not PASS. No new customer questions, business profile changes or provider calls are part of this decision.

## Source-code submission readiness

Status: **CONDITIONAL — WORKING TREE PRESERVED, CLEAN SUBMISSION SNAPSHOT NOT YET ACCEPTED**. The repository contains unrelated modified files plus untracked evidence and implementation files, including explanation_context.py and its context tests. No broad reset, deletion, commit, staging or external publication was performed. A final source archive/commit must include the adapter, API integration, lifecycle correction, regression test, Jaspr model/view/tests, verified build instructions and this evidence directory. Review the existing git diff and exclude local environment secrets, credentials, database backups and authentication artifacts from the submission archive. Existing .gitignore must be respected. The current build serves successfully; this is not a claim that a fresh clone passes whole-package analysis or that all unrelated changes have been reviewed.

## Owner acceptance checklist

- [ ] Review the preserved revision-14 release and submitted human-pretest evidence.
- [ ] Confirm the updated report renders all 11 charts and new panels in authenticated Chrome.
- [ ] Confirm expected-answer labels and numerical comparisons match the report evidence.
- [ ] Confirm offline/synthetic and historical LLM labels are understood.
- [ ] Review completion display and Stage 5/list publication status on actual devices/browser.
- [ ] Demonstrate the five adaptive behaviors using the separate persisted technical instrument.
- [ ] Review the concurrent-writer defect and decide its acceptability for a sequential FYP presentation; concurrent safety remains unaccepted.
- [ ] Review documented objective-completeness and historical trace-scope limitations.
- [ ] Review the final source-code submission snapshot.
- [ ] Give explicit final owner acceptance after reviewing these results.

Owner acceptance is not marked complete by deployment, test success, report preparation or the earlier Option A approval.
Final demonstration continuation: authenticated Chrome extension verification now confirms all 11 expectation and context interpretation panels. Distinct marketplace and M2 assessment IDs are correctly bound and regression-tested. Report disclosure consolidated, repeated chart chips removed under that disclosure, internal chart metadata/full source limits moved into technical details. Latest four Jaspr suites: 56 PASS. All new interpretations remain deterministic offline output; three historical technical LLM results are preserved. New genuine cloud narrative execution remains unperformed. Final goal and owner acceptance are not complete.

## Final demonstration completion audit — incomplete

Actual SiteWise report is available through authenticated Chrome at http://localhost:8090/entrepreneur/assessment-report?assessment=25f6e217-4b00-476c-85ef-69ac2eb5c523. Browser verification shows all11 expectation/comparison panels, all11 deterministic offline interpretation labels and retained historical LLM results; actual screenshots were returned in conversation. Latest presentation build and56 scoped report tests passed. Revision14, respondent evidence, measurement values and admission restrictions were preserved.

The original goal explicitly requires genuine new context-aware Explanation LLM execution and displayed generated narratives. Those requirements are NOT_ACHIEVED; no new paid calls were issued. Offline templates and historical technical outputs do not satisfy that requirement. TokenHarbor execution cannot be performed in this chat because the service is age-restricted. No alternate account, API route or provider substitution is used to bypass this restriction. Goal status BLOCKED, not COMPLETE; owner acceptance remains PENDING. Existing repeated safety/availability explanations do not count as additional execution progress.
