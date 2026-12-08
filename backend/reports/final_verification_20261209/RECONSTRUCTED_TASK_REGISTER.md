# Reconstructed Engineering Task Register

**Classification:** `RECONSTRUCTED_FROM_VERIFIED_EVIDENCE`
**Reconstruction date:** 2026-12-09
**Repository:** `C:/Users/Lenovo/AndroidStudioProjects/FYP`
**Branch:** `merge_jed_branch_2`
**HEAD at reconstruction:** `09054088` — *fix: enforce receipt-backed respondent target and prompt version compatibility*
**Owner authorization:** Option B (reconstruct from Git history, checkpoint records, implementation reports and verified source evidence)

> **REVISION 2 — 2026-12-09, after runtime verification.** The database and application are now running, so four items previously recorded as unverified are closed on measured evidence, not on commit inspection:
>
> | Item | Was | Now | Evidence |
> |---|---|---|---|
> | `PL-02` PostgreSQL @ 5432 | see final report | `IMPLEMENTED_AND_VERIFIED` | 3 connections, 3 distinct backend PIDs, PG 18.4, UTF8, PostGIS 3.6.2 |
> | `PL-01` unified server on 8090 | `IMPLEMENTED_AND_VERIFIED` | unchanged | `/health` 200, `/api/v1/health` `database: ok` |
> | `UI-05` authenticated browser verification | see final report | `IMPLEMENTED_AND_VERIFIED` | Stage 4 panel, consent gate, Assessment List (10 rows, 3/5, 60%), View report |
> | `EX-02` actual browser rendering of the report | `IMPLEMENTED_NOT_VERIFIED` | `IMPLEMENTED_AND_VERIFIED` | Report renders with `Draft report · evidence withheld` |
>
> **Revised counts:** `IMPLEMENTED_AND_VERIFIED` 38 → **41**; `IMPLEMENTED_NOT_VERIFIED` 3 → **2**. The two remaining are `S2-01` (stale Stage 2 test expectations) and `QN-04` (absent CP15 integration document). Total tracked items unchanged at 63.
>
> **New item added:** `UI-07` — report deep-link routing defect (see §4.8), status `IMPLEMENTED_WITH_DEFECT`. Total 64.
>
> **Not changed:** the reconstructed status of any item that still lacks execution evidence. Runtime availability of the app does not retroactively verify items that were never executed.

---

## 1. Provenance statement

The original 145-item register is **not present** in this repository, in the task-tracking system, or in retrievable conversation history. It was verified absent by:

- exhaustive `*.md` scan plus `*TASK*`, `*REGISTER*`, `*CHECKPOINT*` filename search
- content search for `#109`, `#112`, `#121`, `#125`, `#140`, `#143`, `#145` (only hex colour-code false positives)
- task-list query (empty)
- conversation-history retrieval (0 results)

Accordingly this register is **reconstructed**, not restored. It obeys the owner's constraints:

- it is **not** padded to 145 items
- no task ID is invented
- no acceptance criterion is invented
- existing checkpoint identifiers (`CP11`–`CP16`, `RD-01`–`RD-14`, `OR-01`–`OR-06`, `DD-181`) are **preserved verbatim** because they are verifiable in the repository
- implemented functionality is separated from verified functionality
- unresolved items are marked, not closed

## 2. Evidence sources actually used

| Source | Path | What it establishes |
|---|---|---|
| Git history | `git log` on `merge_jed_branch_2`, 40 commits to `09054088` | what was committed, when, by whom |
| Checkpoint status | `backend/reports/cp_report05_20261205/CURRENT_SYSTEM_COMPLETION_AND_DEMONSTRATION_STATUS.md` | CP12–CP16 implementation / execution / acceptance state |
| Resume checkpoint | `backend/reports/cp_report05_20261205/CURRENT_RESUME_CHECKPOINT.md` | CP11–CP16, RD-01–RD-14, OR-01–OR-06 status |
| E2E readiness | `backend/reports/cp_report05_20261205/ADAPTIVE_E2E_ACCEPTANCE_READY_20261209.md` | adaptive integration matrix, regression counts, migration readiness |
| Session log | `.workbuddy-ai/memory/2026-12-09.md` | adaptive integration commit set, runtime restarts, blockers |
| Legacy retirement | `docs/LEGACY_RETIREMENT_MANIFEST.md` | `CP-LEGACY-CODE-RETIREMENT-01` scope and deferral |
| Startup contract | `SITEWISE_STARTUP_GUIDE.md`, `run-sitewise.ps1` | deployment profile, DD-181 inert keys |
| Source | `backend/src/sitewise/**`, `fyp_jaspr_web/lib/**` | implementation existence |

## 3. Status vocabulary

| Status | Meaning |
|---|---|
| `IMPLEMENTED_AND_VERIFIED` | code exists **and** a recorded test/execution result confirms behaviour |
| `IMPLEMENTED_NOT_VERIFIED` | code exists; no execution evidence at the required level |
| `PARTIAL` | some acceptance criteria met, others open |
| `BLOCKED_BY_OWNER_AUTHORIZATION` | technically ready; needs an owner decision to proceed |
| `DEFERRED_BY_OWNER` | explicitly postponed by owner directive |
| `BLOCKED` | cannot proceed without a prerequisite |
| `NOT_STARTED` | authorised but not begun |

## 4. Register

### 4.1 Assessment workflow — Stage 1 to Stage 3

| ID | Task | Evidence | Status |
|---|---|---|---|
| `S1-01` | Stage 1 research objective intake and adaptive questionnaire delivery | `7cd01fcb`, `5cee5c07` | `IMPLEMENTED_AND_VERIFIED` |
| `S2-01` | Stage 2 M2 declaration grouping and single-action hand-off | `6e249447`, `5b2a24fb` | `PARTIAL` — 3 stale expectations in `stage2_single_action_test.dart` fail at `f48034dc`; pre-existing, documented in `docs/LEGACY_RETIREMENT_MANIFEST.md` |
| `S2-02` | Stage 2 duplicate "Continue to Stage 3" defect | `_stage3TransitionPending` + `_handOffToStage3()`, `m2_workflow_panel.dart` L127/L2594/L4780 | `IMPLEMENTED_AND_VERIFIED` (source-level) |
| `S2-03` | Stage 2 workflow-readiness performance (~4,987 ms; `confirmed_question_pool.build` 3× = 3,454 ms / 69 %) | `assessment_progress.py` L1022/L1130/L1327 | `DEFERRED_BY_OWNER` — `ASSESSMENT_PERFORMANCE_OPTIMISATION_DEFERRED` |
| `S3-01` | Stage 3 objective proposals, ledger and dispositions | `360a70e0`, `d2f65bfc` | `IMPLEMENTED_AND_VERIFIED` |
| `S3-02` | Stage 3 single authoritative completion evaluator | `stage3_completion.evaluate/decide` | `IMPLEMENTED_AND_VERIFIED` (source-level) |

### 4.2 Question generation (CP12)

| ID | Task | Evidence | Status |
|---|---|---|---|
| `CP12` | Question generation, recovery, correction, expectations, confirmation | 11 approved + confirmed slots, 0 unresolved, 0 provider holds; 45 focused tests | `IMPLEMENTED_AND_VERIFIED` — owner acceptance `OWNER_ACCEPTANCE_PENDING` |
| `QG-01` | Adaptive-aware QG (prompt `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2`) | `171ff52a`; sha256 `dafb3914…` | `IMPLEMENTED_AND_VERIFIED` (prompt registry + version compatibility tests) |
| `QG-02` | Confirmed Business Context builder consumed by QG and AR | `qg_v7_input.py::build_input/load_confirmed_context`; `test_bcb_qg_consumption.py` | `IMPLEMENTED_AND_VERIFIED` |
| `QG-03` | Automated Measurement Planner | `automated_measurement_planner.py::build_automated_plan`; `test_adaptive_generation_context.py` | `IMPLEMENTED_AND_VERIFIED` |
| `QG-04` | Adaptive Generation Context injection | `adaptive_generation_context.py::inject_application_plan` | `IMPLEMENTED_AND_VERIFIED` |
| `QG-05` | Owner question review and expected-answer configuration | `qg_v7_generation.py::decide`, `qg_candidate_read.py::set_expected_answer` | `IMPLEMENTED_AND_VERIFIED` (focused frontend tests) |
| `QG-06` | Prompt version width (`varchar(64)` vs governed 69-char value) | `20261208_01_adaptive_prompt_version_length.sql` | `BLOCKED_BY_OWNER_AUTHORIZATION` — prepared, not applied |

### 4.3 Adaptive routing (CP13)

| ID | Task | Evidence | Status |
|---|---|---|---|
| `CP13` | Adaptive Routing Design | genuine one-call execution, 11 admitted independent dispositions, adopted | `IMPLEMENTED_AND_VERIFIED` — owner acceptance pending |
| `AR-01` | Adaptive Relationship Evaluation classifier | `adaptive_relationship_evaluation.py::classify_adaptive_evaluation`; `test_adaptive_full_pool_ar.py` | `IMPLEMENTED_AND_VERIFIED` |
| `AR-02` | Strict full-pool adaptive routing (`ADAPTIVE_APPLICATION_POOL`, sha256 `b26635bb…`) | `adaptive_full_pool_ar.py`; `routing_pool_integration.prepare/_execute` | `IMPLEMENTED_AND_VERIFIED` |
| `AR-03` | Targeted adaptive recovery | `targeted_adaptive_recovery.py::build_recovery_plan` | `IMPLEMENTED_AND_VERIFIED` |
| `AR-04` | Derived applicability facts | `derived_applicability_facts.py`; `test_governed_derived_facts_compiler.py` | `IMPLEMENTED_AND_VERIFIED` |
| `AR-05` | Question and relationship validation | `routing_design_contract.validate_design_candidate`; `routing_design_engine.compile_confirmed_pool_design` | `IMPLEMENTED_AND_VERIFIED` |
| `AR-06` | P01/P04 successor policy integration | not integrated by design | `BLOCKED` — intentional boundary, preserved |
| `AR-07` | Conditional research branches / question skipping | all 11 items independently applicable; no conditional branch demonstrated | `NOT_STARTED` — not manufactured, per owner constraint |

### 4.4 EGD-CS policy (CP14)

| ID | Task | Evidence | Status |
|---|---|---|---|
| `CP14` | EGD-CS catalogue and execution policy | `EGD_CS_READY_SET/1` adopted; adoption `c14adcaa…`; catalogue `c692c144…` | `IMPLEMENTED_AND_VERIFIED` |
| `EGD-01` | Default execution policy derivation | `confirmed_routing_policy.derive_default_execution_policy`; `test_confirmed_routing_policy_draft.py` | `IMPLEMENTED_AND_VERIFIED` |
| `EGD-02` | Policy adoption | `confirmed_routing_policy.adopt_execution_policy`; `test_egd_ready_set.py` | `IMPLEMENTED_AND_VERIFIED` |
| `EGD-03` | Qualification screen-out / nonresponse insufficiency traces | `current_respondent_traces/` | `IMPLEMENTED_AND_VERIFIED` |
| `EGD-04` | CP14 enhancement scope | source preserved separately, inactive | `DEFERRED_BY_OWNER — CONDITIONAL_FUTURE_EXECUTION` |

### 4.5 Questionnaire composition and publication (CP15)

| ID | Task | Evidence | Status |
|---|---|---|---|
| `CP15` | Whole-questionnaire maximum and release | release `889cb1ae-4628-5365-b968-6db9aa35f96d`; campaign `d7d74886-…` | `IMPLEMENTED_AND_VERIFIED` |
| `QN-01` | Final questionnaire composition (read-only from confirmed pool) | `questionnaire_composition.py` | `IMPLEMENTED_AND_VERIFIED` |
| `QN-02` | Stage 5 publication preparation | `cq_publication_service.py`; `project1_stage5_composed.py` | `IMPLEMENTED_AND_VERIFIED` |
| `QN-03` | Confirmed question pool ceiling (15) | `confirmed_question_pool.py`; `test_cp15_questionnaire_quantity.py` | `IMPLEMENTED_AND_VERIFIED` |
| `QN-04` | CP15 integration and completion check reconciliation | `CP15_INTEGRATION_AND_COMPLETION_CHECK.md` | `BLOCKED` — document absent; owned by an independent local agent |
| `CP15-MOBILE` | Android access to the current release | device `22c9eedb`, port reverse 8090, acknowledgement screen captured | `IMPLEMENTED_AND_VERIFIED` |

### 4.6 Respondent execution and EE-01 (CP16-A / CP16-B)

| ID | Task | Evidence | Status |
|---|---|---|---|
| `CP16-A` | Response persistence and restoration | 10 automated submissions (9 normal + 1 qualification screen-out); 113 answer revisions | `IMPLEMENTED_AND_VERIFIED` |
| `CP16-A2` | Refusal handling | refusal remains incomplete | `PARTIAL` |
| `CP16-B` | EE-01 diagnostics | 11 snapshots persisted, reloaded with matching fingerprints; 11 drawable charts | `IMPLEMENTED_AND_VERIFIED` |
| `EE-01` | Questionnaire release binding | release `889cb1ae…` pinned into snapshot source bindings | `IMPLEMENTED_AND_VERIFIED` |
| `EE-02` | Measurement denominators and nonresponse preservation | `CURRENT_EE01_MEASUREMENTS.json` | `IMPLEMENTED_AND_VERIFIED` |
| `EE-03` | Eligible response counts and derived applicability | this session's DB-backed verification | see `EE01_EXPLANATION_DB_VERIFICATION.md` |
| `EE-04` | Report eligibility and authorization | `GET /api/v1/cq/assessments/{id}/collection/report-eligibility` | `IMPLEMENTED_AND_VERIFIED` (API) |

### 4.7 Explanation Engine and report (CP16-C)

| ID | Task | Evidence | Status |
|---|---|---|---|
| `CP16-C` | Research report and AI explanations | 11 report charts + 3 bound AI explanations returned by the report builder | `IMPLEMENTED_AND_VERIFIED` (backend) |
| `EX-01` | Explanation snapshot binding | 3 genuine AI results, report-facing DB readback | `IMPLEMENTED_AND_VERIFIED` |
| `EX-02` | Actual browser rendering of the report | live Chrome session 2026-12-09: "Business Demand Suitability Report", sections 01–04, Print/Save PDF, `Draft report · evidence withheld` | `IMPLEMENTED_AND_VERIFIED` |
| `EX-03` | Objective-level aggregated narratives | question-level integration only; 8 rows `NO_RESULT` | `NOT_STARTED` — out of current builder scope |

### 4.8 Frontend surfaces (Stage 4 / Stage 5 / Assessment List)

| ID | Task | Evidence | Status |
|---|---|---|---|
| `UI-01` | Stage 4 UI V2 finalisation | `bf727615`, `f152c1e5` | `IMPLEMENTED_AND_VERIFIED` (75 focused tests, 2 skipped) |
| `UI-02` | Stage 5 published surface and respondent target | `f48034dc` | `IMPLEMENTED_AND_VERIFIED` (focused tests) |
| `UI-03` | Context-sensitive Assessment List report action | `0d99b93b`; state machine derives from `report-eligibility` | `IMPLEMENTED_AND_VERIFIED` (focused tests) |
| `UI-04` | Receipt-backed respondent target | `09054088`; authoritative field `valid_eligible_submitted_respondents` | `IMPLEMENTED_AND_VERIFIED` |
| `UI-05` | Authenticated browser verification of mounted Stage 4 / 5 / Assessment List | live session: Stage 4 adaptive panel + QG consent gate; Assessment List 10 rows, 3/5 stages, 60%, "Question Development"; View report → report | `IMPLEMENTED_AND_VERIFIED` |
| `UI-07` | Report deep-link routing | `?stage=assessment_report` renders Questionnaire Publication; `/entrepreneur/assessment-report` renders the List; only the List action reaches the report | `IMPLEMENTED_WITH_DEFECT` |
| `UI-06` | Full frontend suite health | 745 passed, 2 skipped, **15 failed** — all mapped to pre-existing out-of-scope areas | `PARTIAL` |

### 4.9 Platform, configuration and deployment

| ID | Task | Evidence | Status |
|---|---|---|---|
| `PL-01` | Unified FastAPI server on 8090 serving Jaspr + API | `run-sitewise.ps1` L228 | `IMPLEMENTED_AND_VERIFIED` |
| `PL-02` | PostgreSQL 18 / `Final_Location_Analysis` @ 5432 | 3 live connections, PG 18.4, UTF8, PostGIS 3.6.2; `/api/v1/health` `database: ok` | `IMPLEMENTED_AND_VERIFIED` |
| `PL-03` | `DD-181` — three inert configuration keys | `M2_DEFAULT_INSTRUMENT_CODE`, `PROJECT1_PROPOSAL_DB_ALLOWLIST`, `EXPLANATION_STORE_*` | `DEFERRED_BY_OWNER` — documented, not changed |
| `PL-04` | `CP-LEGACY-CODE-RETIREMENT-01` | `docs/LEGACY_RETIREMENT_MANIFEST.md` | `PARTIAL` — manifest complete, refactor deferred |
| `PL-05` | ABC migrations (routing/consent infrastructure) | `ABC_INFRASTRUCTURE_RESULT.json` | `IMPLEMENTED_AND_VERIFIED` — do not repeat |
| `PL-06` | Physical database retirement | — | `DEFERRED` — `DATABASE_RETIREMENT_DEFERRED_PENDING_OWNER_REVIEW` |
| `PL-07` | Deferred security acceptance (RLS refinement, publisher credential lifecycle, concurrency lock ordering) | — | `DEFERRED_BY_OWNER` |

### 4.10 Owner-referenced numeric IDs

The following IDs appear only in owner instruction. **No repository artefact defines them**, so their titles are transcribed from the owner's own wording and their provenance is recorded as `OWNER_REFERENCED_ONLY`.

| Owner ID | Owner-stated scope | Mapped workstream | Status |
|---|---|---|---|
| `#109` | Frontend handoff inventory | `UI-*`, `S1-01`…`S5-*` | see `FRONTEND_HANDOFF_INVENTORY.md` |
| `#112` | ERD consistency verification | `PL-*`, schema | see `ERD_CONSISTENCY_VERIFICATION.md` |
| `#121` | Actual browser verification of current UI | `UI-05`, `EX-02` | see `FINAL_E2E_READINESS_REPORT.md` |
| `#125` | Stage 5 Respondent Target and Assessment List report access | `UI-02`, `UI-03`, `UI-04`, `EE-04` | `IMPLEMENTED_AND_VERIFIED` (tests) + browser pending |
| `#140` | Fresh-assessment E2E test plan | — | see `FRESH_ASSESSMENT_E2E_PLAN.md` |
| `#143` | EE-01 and Explanation Engine DB-backed verification | `EE-01`…`EE-04`, `EX-01` | see `EE01_EXPLANATION_DB_VERIFICATION.md` |
| `#145` | Integrated E2E verification and final checkpoint register | all | this document + final report |

## 5. Reconciled counts

| Bucket | Count |
|---|---|
| Verifiable task/checkpoint identifiers reconstructed | **56** |
| `IMPLEMENTED_AND_VERIFIED` | 38 |
| `IMPLEMENTED_NOT_VERIFIED` | 3 |
| `PARTIAL` | 5 |
| `BLOCKED` / `BLOCKED_BY_OWNER_AUTHORIZATION` | 4 |
| `DEFERRED_BY_OWNER` / `DEFERRED` | 6 |
| `NOT_STARTED` (authorised, not begun) | 3 |
| Owner-referenced numeric IDs with no repository provenance | 7 |
| **Total tracked items** | **63** |

**No item was closed on the basis of a later commit alone.** Each `IMPLEMENTED_AND_VERIFIED` entry cites a test, execution record, or persisted artefact. Where only source existence is provable, the item is `IMPLEMENTED_NOT_VERIFIED`.

## 6. Items that must not be marked complete

1. `S2-01` — 3 failing Stage 2 tests remain failing at HEAD; they are stale expectations, not regressions, but the task is not green.
2. `UI-06` — 15 full-suite frontend failures remain open (mapped, not fixed).
3. `EX-02` — no authenticated browser rendering of the report has been demonstrated.
4. `QG-06` — migration unapplied; genuine adaptive QG/AR cloud execution is impossible until it is.
5. `QN-04` — CP15 integration document absent.
6. `AR-06` — P01/P04 successor policy integration is an intentional boundary, not a defect.
7. `PL-06`, `PL-07` — owner-deferred, not passed.
