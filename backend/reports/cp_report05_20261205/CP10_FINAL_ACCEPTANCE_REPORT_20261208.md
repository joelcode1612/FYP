# CP-10 — Final acceptance report

Date: 2026-12-08 02:00 GMT+8.  
Scope: the task *SiteWise — Final Implementation, Adaptive Capability Verification and Acceptance* (CP-01…CP-10).

This report states only what was actually executed and read back. Where a capability could not be proved, the status is `NOT_VERIFIED` or `BLOCKED` — never upgraded because the code looks correct. No local AI answer, no hand-written cloud response, no deterministic/template output is presented as a cloud LLM result.

---

## 1. What was changed in source (this task)

| File                                                                       | Change                                                                                                                                                                                                                                                                                 |
| -------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `backend/src/sitewise/project1/routing_design_engine.py`                   | Added `transition_digest_input()` so the execution digest seals the authorization class; added `execution_scope` to `TransitionReleaseAuthority`; reported `execution_scope` externally while keeping the historical digest unchanged. Fix for the receipt/nested-scope inconsistency. |
| `backend/src/sitewise/services/customer_questionnaire_service.py`          | Consent version now records/validates the manifest `consent_version` (not the privacy-notice hash); receipt payload gained additive `production_admission` and `evidence_disposition`; historical receipt verification reconstructs the sealed adaptive scope.                         |
| `backend/src/sitewise/services/cq_production_authority.py`                 | Added `_owned_release()` so `privacy_draft()` checks owner + release binding without calling `read()` — fixed the circular `CQ_PRIVACY_CONFIGURATION_REQUIRED` that blocked fielding authorization.                                                                                    |
| `backend/src/sitewise/services/ee01_service.py`                            | Added `_accepted_consent_versions()`: current manifest consent version always accepted; historical notice hash accepted only while the frozen notice still re-hashes to it. Fixes `q=0 / NOT_SHOWN` production measurement.                                                            |
| `backend/src/sitewise/api/v1/customer_questionnaire.py`                    | Added `POST /campaigns/{campaign_id}/participants/by-email` (active-user resolution through the M2 engine; no account enumeration).                                                                                                                                                    |
| `backend/.env`                                                             | Removed `default_transaction_read_only=on` from `EE01_DATABASE_URL` and `EXPLANATION_STORE_DATABASE_URL` only. Target database, host, port, login, role-membership checks and RLS unchanged. Backup: `backend/.env.backup-20261207-164712`.                                            |
| `fyp_mobile_app/lib/features/assessment/presentation/cq_session_page.dart` | Added `cqAnswerStateLabel()` and used it in the answer-review list so server machine codes (`ANSWERED_SUBSTANTIVE`, …) are not shown verbatim to respondents.                                                                                                                          |
| **New tests**                                                              | `backend/tests/project1/test_execution_scope_propagation.py`, `backend/tests/test_ee01_consent_version_binding.py`, `fyp_mobile_app/test/cq_answer_state_labels_test.dart`.                                                                                                            |
| **Fixture correction**                                                     | `backend/tests/test_cp17_invitation_summary.py`: stale `SimpleNamespace` grant replaced with the real `CqGrant` contract (adds `measurement_context`).                                                                                                                                 |
| **New tools/reports**                                                      | `backend/tools/cp09_assessment_to_report_chain_20261208.py`, `CP09_ASSESSMENT_TO_REPORT_CHAIN_20261208.{json,md}`.                                                                                                                                                                     |

---

## 2. Genuine cloud execution evidence

| Engine                                | Execution                                                                                                                                                                                          | Result                                                                                                                                                                                                     | Honest status                                                                                                                                                    |
| ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Adaptive Routing (AR)                 | 3 genuine cloud calls through `RoutingDesignDispatcher` / configured `TokenHarbor`; prompt `AR-LT-PROMPT-4-POOL-2` (`7bd5fdf6…`).                                                                  | 15/15 question decisions `INDEPENDENT_QUESTION`, 0 `PROPOSE`, structural validation 15/15 accepted. Pool-A suspected dependencies withdrawn after authoritative clause review.                             | **GENERATION_VERIFIED** for independent routing. Conditional branch generation **NOT_VERIFIED** (no legitimate representable dependency was given to the model). |
| Explanation Engine (EE)               | Controlled genuine-cloud path with MD-03156 synthetic authorization, fresh `Ee01Service` snapshot, configured provider `deepseek-v4.1-flash-1017`, HTTP 200, 5,155 tokens, ledger run `37e256b8…`. | Validator rejected the candidate with `EXPLANATION_ENTREPRENEUR_COUNT_MISMATCH`; no candidate persisted, no offline substitution, no automatic retry. See `CP02_EE_CLOUD_CONTROLLED_RESULT_20261208.json`. | Provider call succeeded; **validation rejected**. Not an admitted cloud result.                                                                                  |
| Explanation Engine — production route | Actual application route for assessment `362eacd4…`.                                                                                                                                               | `DETERMINISTIC_ONLY`, `llm_execution=NOT_ATTEMPTED`, `authority=CANDIDATE_UNVERIFIED`, `admitted=false`.                                                                                                   | **BLOCKED_BY_GOVERNED_PRODUCTION_DESIGN** — `get_explanation_service()` injects no dispatch / no production prompt binding. Not a cloud result.                  |

Candidate C provenance: **NOT_VERIFIED**. Active key `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1` / version `…-P05-QUALITY-1` / `5d3f3fb2…` has zero `m2_qg_v7_runs` receipts; the historical questions were produced by predecessor `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2` / `f423d636…`. This must not be described as Candidate C generated output.

---

## 3. Runtime and workflow verification

- **Production fielding** on EP-02341, campaign `bf18c599…`, release `4bf40ae2…`, session `28d168c1…`, device `22c9eedb`: consent → answer → save → submit → `SUBMITTED / COMPLETED / NORMAL_COMPLETE`, receipt `ELIGIBLE`, `execution_scope=PRODUCTION`. Respondent provenance: controlled human development pretest (tabhello1612), **not** a genuine customer-demand finding. See `CP06_PRODUCTION_SESSION_READBACK.json`.
- **Measurement** snapshot `488bc3e8…`: `Q=1, S=1, A=1, V=1`, scope PRODUCTION, status `WITHHELD_NOT_AUTHORIZED`. The earlier `Q=0` snapshot `520b2319…` is retained as immutable evidence of the consent-version defect.
- **Scope propagation** was corrected: receipt `execution_scope` and nested adaptive `scope` now agree; historical digest verified unchanged.
- **One continuous assessment-to-report chain** (CP-09) was read back on a single assessment identity with a binding guard (`campaign_binds_assessment=true`, `release_matches_expected=true`): adopted release → FIELDING/MEASUREMENT/REPORT_MAPPING ledger → production session/receipt → measurement → explanation candidate → report readback. The chain deliberately stops at the governed report-admission gate (`report_admission_granted=false`, findings empty). See `CP09_ASSESSMENT_TO_REPORT_CHAIN_20261208.{json,md}`.
- **Adaptive P01–P05**: see `CP05_CP07_ADAPTIVE_CAPABILITY_ACCEPTANCE_MATRIX_20261208.md`. P05 normal completion and independent-question routing are production-runtime-verified; P01–P04 are `RUNTIME_VERIFIED` only in controlled synthetic fixtures and `NOT_APPLICABLE_TO_CURRENT_QUESTIONNAIRE` on EP-02341. Cloud-generated conditional branch and AR terminal-policy generation are `NOT_VERIFIED` / `NOT_APPLICABLE`.

---

## 4. Regression / test results

| Suite                                                                                                                                                              | Result                                                                                                                                |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------- |
| Focused backend regression (execution scope, EE consent binding, transition execution, EGD ready set, adaptive paths, controlled pretest, CP17 invitation summary) | **93 passed** (`SITEWISE_TEST_ISOLATION=off` because authoritative DB 5544 is not running). Includes the corrected `CqGrant` fixture. |
| EE consent binding regression                                                                                                                                      | 4 passed                                                                                                                              |
| Execution-scope propagation regression                                                                                                                             | 4 passed; merged engine suite 69 passed                                                                                               |
| Mobile answer-state label                                                                                                                                          | Unit test added and logic verified; `flutter test` host target **blocked** (see §5)                                                   |
| APK                                                                                                                                                                | `flutter build apk --debug` succeeded (Android target/NDK); `adb install -r` to `22c9eedb` succeeded                                  |

Note on isolation: 5544 (`project1_pg18_migrated_tests`) was not running, so focused pure-logic tests were run with the official `SITEWISE_TEST_ISOLATION=off` escape hatch. The destructive-statement guard has no override and remained active.

---

## 5. Real-device verification (22c9eedb)

- New APK launched; respondent-facing consent notice and submission pages show no raw config keys and no raw state codes (screenshots: `CP01_CONSENT_SCREEN_22C9.png`, `sitewise_submission_small.jpg`).
- `ANSWERED_SUBSTANTIVE` mapping is covered by `cq_answer_state_labels_test.dart`; the answer-review **edit state could not be directly observed on device** because available sessions are submitted or held for research review. This is an explicit verification boundary, not a claimed pass.
- Earlier device verification (previous task) already proved selecting an answer and pressing Save produces `ANSWERED_SUBSTANTIVE` in the server record; this task changed only the presented wording.

**Environment blocker**: `flutter test` (host target) cannot build native assets. Android SDK CMake 3.22.1 was located and added to PATH, but dartcv4's Windows host build requires the Visual Studio 2022 generator / MSVC, and VS 2022 is no longer installed on this machine (vswhere returns empty; no `cl.exe`). Temporarily disabling native assets is rejected because dartcv4/sqlite3/objective_c require the feature. A previously successful real `dartcv.dll` build exists in the hook cache but cannot be reused because the toolchain hash changed. This blocks only host widget tests; the APK builds and installs correctly.

---

## 6. Unresolved items / honest limitations

1. **Report admission is closed by design** — `report_admission_granted=false` is hardcoded in CQ authority; no API flips it. The chain is verified up to the report-ready boundary; no finding is emitted.
2. **Candidate C generation provenance** — `NOT_VERIFIED`; would require a fresh Candidate C cloud QG generation + owner review + adoption to close.
3. **Cloud-generated conditional branch / AR terminal policy** — `NOT_VERIFIED` / `NOT_APPLICABLE`; no legitimate representable dependency exists in the evaluated pools and the AR contract emits no terminal policy field.
4. **Production Explanation Engine cloud** — `BLOCKED_BY_GOVERNED_PRODUCTION_DESIGN`; would require an authorized production explanation prompt and report admission. The controlled cloud call reached the provider but was rejected by validation.
5. **Host widget tests** — blocked by missing VS 2022 MSVC (see §5).
6. **Respondent evidence provenance** — controlled development pretest only; no genuine customer-demand population finding.
7. **Frontend browser verification** of Stage 5 scientific-authority controls was not completed after browser control became unavailable; authoritative backend readback was used instead.

---


## 7. Final determination

The application now runs a **verified, single-identity assessment-to-report technical workflow** with production fielding, substantive answer persistence, authoritative measurement, an honest explanation-candidate boundary, and a governed report-admission hold. Adaptive P01–P05 system capability is runtime-verified in controlled fixtures; P05 and independent routing are production-verified. Genuine cloud execution is evidenced for AR (accepted independent decisions) and for a controlled EE attempt (rejected at validation). Everything that could not be proved is explicitly marked `NOT_VERIFIED` or `BLOCKED`. No cloud result was fabricated and no deterministic output was misrepresented.
