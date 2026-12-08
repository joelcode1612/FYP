# SiteWise Adaptive E2E Acceptance Readiness — 2026-12-09

## 1. Verdict

`READY_FOR_OWNER_AUTHORIZATION`

The adaptive backend integration is traceable through the mounted Stage 4 → Stage 5 path, and the current implementation has passed the focused backend and frontend regressions. The deployment is **not** yet ready to start a fresh owner E2E run without two explicit owner actions:

1. Apply `20261208_01_adaptive_prompt_version_length.sql` to `Final_Location_Analysis`.
2. Start the app and verify the served frontend on `127.0.0.1:8090`.

All data-safety boundaries were preserved. No migration was applied. No paid cloud call was made. No questionnaire was published.

## 2. Current code identity

- Branch: `merge_jed_branch_2`
- HEAD at report time: `09054088 fix: enforce receipt-backed respondent target and prompt version compatibility`
- Latest prior commits: `0d99b93b`, `f48034dc`, `f152c1e5`
- Effective `adaptive_qg_enabled`: `True`
- Active QG prompt:
  - key: `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2`
  - version: `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2`
  - sha256: `dafb391446a07dae2b993c466a9843bdca4218ccdd386be9c57008c016122978`
- Active AR prompt:
  - key: `ADAPTIVE_APPLICATION_POOL`
  - version: `AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-STRICTDEP-1`
  - sha256: `b26635bbecbb9d627822d86f369f7c0a8dc8b8676a7a0ec4ab414bd7a1e1f465`

## 3. Backend integration matrix

| # | Component | Source | Caller / route | Feature flag | Persistence boundary | Evidence |
|---|---|---|---|---|---|---|
| 1 | Confirmed Business Context Builder | `backend/src/sitewise/project1/qg_v7_input.py` (`build_input`, `load_confirmed_context`) | QG `/api/v1/m2/assessments/{id}/qg-v7/generate`; AR `routing_pool_integration.prepare` | none | `m2_business_context_builds`, `m2_business_contexts`, `m2_confirmation_snapshots` | `test_bcb_qg_consumption.py` |
| 2 | Confirmed research objectives | `qg_v7_input.py`; `/api/v1/m2/confirmations/{id}/research-objectives` | Stage 3 writes; QG consumes `objective_ids` | none | objective proposal / decision / admission rows | `test_qj_qg_service.py` |
| 3 | Automated Measurement Planner | `backend/src/sitewise/project1/automated_measurement_planner.py::build_automated_plan` | `adaptive_generation_context.inject_application_plan`; `adaptive_full_pool_ar.build_application_plan` | `adaptive_qg_enabled` | plan is derived and carried in provider artifact / provenance | `test_adaptive_generation_context.py` |
| 4 | Questionnaire measurement plan | same planner projection, exposed as `payload['questionnaire_measurement_plan']` | `legacy_qg_generation.generate` when adaptive mode is on | `adaptive_qg_enabled` | same provider artifact | `test_adaptive_generation_context.py` |
| 5 | Adaptive Generation Context | `backend/src/sitewise/services/adaptive_generation_context.py::inject_application_plan` | `legacy_qg_generation.generate` | `adaptive_qg_enabled` | provider request artifact | `test_adaptive_generation_context.py` |
| 6 | Adaptive-aware QG | `legacy_qg_generation.py::generate`; prompt key `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2` | `/api/v1/m2/assessments/{id}/qg-v7/generate` | `adaptive_qg_enabled` | `m2_qg_candidates`, `m2_qg_authorizations`, `m2_qg_consent_grants`; artifacts | `test_adaptive_prompt_registry.py`, `test_adaptive_prompt_version_compatibility.py` |
| 7 | Adaptive Relationship Evaluation | `backend/src/sitewise/project1/adaptive_relationship_evaluation.py::classify_adaptive_evaluation` | `adaptive_full_pool_ar.evaluate_application_full_pool_ar` inside `routing_pool_integration._execute` | `adaptive_qg_enabled` | execution result JSON and routing candidate rows | `test_adaptive_full_pool_ar.py` |
| 8 | Derived applicability facts | `backend/src/sitewise/project1/derived_applicability_facts.py` | `adaptive_full_pool_ar.derive_application_derived_facts`; `routing_design_engine`; CQ respondent path | `adaptive_qg_enabled` | governed within routing design; runtime state only for respondent execution | `test_governed_derived_facts_compiler.py`, `test_adaptive_customer_service_paths.py` |
| 9 | Strict full-pool adaptive routing | `backend/src/sitewise/services/adaptive_full_pool_ar.py::build_application_full_pool_prompt`; `routing_pool_integration.py::prepare/_execute` | `/api/v1/routing-design/assessments/{id}/confirmed-pool-input`; `/confirmed-pool-execution/{authorization_id}` | `adaptive_qg_enabled` | routing design store and execution result JSON | `test_adaptive_full_pool_ar.py` |
| 10 | Targeted adaptive recovery | `backend/src/sitewise/project1/targeted_adaptive_recovery.py::build_recovery_plan` | `evaluate_application_full_pool_ar` | `adaptive_qg_enabled` | recovery plan carried in execution result | `test_adaptive_full_pool_ar.py` |
| 11 | Question and relationship validation | `routing_design_contract.validate_design_candidate`; `routing_design_engine.compile_confirmed_pool_design` | AR dispatch and Stage 4 review | none | validated candidates only become routing rows after review/adoption | `test_adaptive_full_pool_ar.py` |
| 12 | Owner question review | `backend/src/sitewise/api/v1/qg_v7_generation.py::decide`, `v7_question_selection.record` | Stage 4 UI | none | QG review and selection rows | frontend focused tests |
| 13 | Expected-answer configuration | `backend/src/sitewise/api/v1/qg_candidate_read.py::set_expected_answer` | Stage 4 UI | none | QG candidate expected answer | frontend focused tests |
| 14 | Confirmed question pool | `backend/src/sitewise/services/confirmed_question_pool.py` | `routing_pool_integration.prepare`; Stage 5 composed route | none | current confirmed selection rows | `test_cp15_questionnaire_quantity.py` |
| 15 | Adaptive routing adoption | `backend/src/sitewise/api/v1/project1_routing_design.py` | `/api/v1/routing-design/assessments/{id}/candidates/{id}/adopt`; `/confirm-independent` | none | routing design store rows | frontend Stage 4 tests |
| 16 | EGD-CS execution policy preparation | `backend/src/sitewise/services/confirmed_routing_policy.py::derive_default_execution_policy`, `prepare_execution_policy` | `/api/v1/routing-design/assessments/{id}/execution-policy/draft`; `/prepare` | none | policy draft / event detail | `test_confirmed_routing_policy_draft.py` |
| 17 | EGD-CS adoption | `confirmed_routing_policy.adopt_execution_policy` | `/api/v1/routing-design/assessments/{id}/execution-policy/adopt` | none | adopted ready-set policy | `test_egd_ready_set.py` |
| 18 | Final questionnaire composition | `backend/src/sitewise/services/questionnaire_composition.py` | `/api/v1/project1-workflow/assessments/{id}/stage5/composed-questionnaire` | none | read-only composition from confirmed pool | `test_publication_preview_explains_exclusions.py` |
| 19 | Stage 4 readiness | `backend/src/sitewise/services/assessment_workflow_readiness.py` | `/api/v1/assessments/{id}/workflow-readiness` | none | read-only readiness payload | workflow readiness tests |
| 20 | Stage 5 publication preparation | `backend/src/sitewise/services/cq_publication_service.py`; `backend/src/sitewise/api/v1/project1_stage5_composed.py` | `/api/v1/cq/publication/{id}` GET / POST | none | `cq_manifest_releases`, campaigns and publication metadata | publication preview tests |

## 4. Respondent Target and report access

The Respondent Target count now derives progress from:

- `SUBMITTED` session
- `ELIGIBLE` session control
- distinct respondent
- valid receipt integrity

The authoritative progress field is `valid_eligible_submitted_respondents`. The old pre-receipt count remains available as a diagnostic field `eligible_submitted_respondents_before_receipt_check`, and `remaining` is still computed by the backend.

The Assessment List uses the context-sensitive report action state machine. It derives its facts from `GET /api/v1/cq/assessments/{id}/collection/report-eligibility`, and it does not invent `Prepare Report` / `Retry Report` when no legitimate owner-accessible preparation endpoint exists.

## 5. Regression evidence

- Backend focused adaptive / prompt / pool / policy / collection tests: **83 passed**
- Current-scope frontend focused tests: **75 passed, 2 skipped**
- Full frontend suite: **745 passed, 2 skipped, 15 failed**
- Dart analyze: completed after removing two unused imports; no errors reported
- Production build: `jaspr build` was rerun through `dart run jaspr build` after the import cleanup

The 15 full-suite failures were inspected. They are **not** current-scope regressions from the adaptive backend, Stage 4 / Stage 5 publication, or Assessment List report action work. They map to pre-existing/out-of-scope areas:

- `m2_grouped_declaration_test.dart` — M2 declaration grouping UI
- `questionnaire_preview_unavailable_test.dart` — questionnaire preview unavailable UI
- `question_charts_register_test.dart` — report register/chart rendering
- `question_chart_explanation_binding_test.dart` — report explanation binding
- `restored_v3_submit_test.dart` and `stage2_single_action_test.dart` — current Stage 2/M2 hand-off changes not part of adaptive scope
- `rt_e2e_report_binding_test.dart` — report document jump chips
- `stage4_confirmation_intention_test.dart` — missing local backend fixture file

These should be tracked separately and are not blockers to the owner's adaptive E2E authorization decision.

## 6. Migration readiness

`backend/migrations/sql/20261208_01_adaptive_prompt_version_length.sql` is prepared but **not applied**.

Read-only check against `Final_Location_Analysis` on `localhost:5432` confirms:

| table | current type | rows | values > 64 chars |
|---|---|---:|---:|
| `m2_qg_authorizations.prompt_version` | varchar(64) | 371 | 0 |
| `m2_qg_candidates.prompt_version` | varchar(64) | 19 | 0 |
| `m2_qg_consent_grants.prompt_version` | varchar(64) | 47 | 0 |

The migration is a pure type widening from `varchar(64)` to `text`. It adds no table, removes no row, and does not rewrite questionnaire content, respondent sessions or snapshots. The rollback refuses to truncate stored values longer than 64 characters.

Temporary-database verification previously succeeded for:

- inserting a 69-character prompt version before migration (correctly refused)
- applying the migration
- confirming all three columns became text
- inserting and reading back the governed 69-character version
- confirming indexes remained valid
- confirming rollback guard presence

### Owner migration procedure

Before applying:

1. Take a verified backup of `Final_Location_Analysis`.
2. Stop writes from the app or accept a short maintenance window.
3. Run the migration inside one transaction.
4. Re-run the column read-only check and confirm all three columns are `text`.
5. Insert-and-rollback a 69-character prompt version only in a disposable transaction if a smoke check is desired.

Rollback limitation: the rollback script refuses truncation. If a long prompt version already exists, do **not** use the rollback script; restore from the verified backup instead.

## 7. Application runtime check

The health probe on `127.0.0.1:8090` was not reachable at the time of this final check. The backend and frontend code are committed, but the live served application must be restarted/started before owner E2E testing.

## 8. What the owner must authorize

1. Apply `20261208_01_adaptive_prompt_version_length.sql` to `Final_Location_Analysis` after a verified backup.
2. Start/restart the application on `127.0.0.1:8090`.
3. Provide explicit authorization for any paid QG / AR / report / explanation cloud call.
4. Perform questionnaire publication and authenticated Stage 4 / Stage 5 UI evidence capture personally.

## 9. Final status

`READY_FOR_OWNER_AUTHORIZATION`

Once the owner authorizes the migration and the app is running, the next state should become `READY_FOR_OWNER_E2E_TEST`. There is no `BLOCKED — TECHNICAL_IMPLEMENTATION_INCOMPLETE` condition in the authorized implementation scope.
