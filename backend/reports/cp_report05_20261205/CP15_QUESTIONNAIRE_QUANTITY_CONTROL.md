# CP15 — Questionnaire quantity control

Date: 2026-12-05. Scope: authoritative confirmed questionnaire pool maximum. Branch working tree preserved; no provider call, database write, policy adoption, service restart or frontend rebuild was made.

## 1. Corrected owner requirement

The earlier audit recommendation for a 15-question respondent-time presentation guard was based on a misreading. It is withdrawn. The confirmed requirement is:

- maximum **15 questions in the authoritative confirmed questionnaire pool**;
- count eligible fixed/catalogue and AI-generated questions together;
- allow fewer than 15 when applicable measurement requirements are satisfied;
- do not force exactly 15 questions;
- preserve the 13 fixed question definitions as catalogue entries, without automatically including all of them;
- do not silently truncate or remove required measurements;
- let existing adaptive routing produce shorter and different respondent journeys.

No additional research, benchmarking or optimization was performed to change the quantity. Fifteen is an owner decision.

## 2. Existing configuration examined

| Location | Observation | Classification |
| --- | --- | --- |
| `services/routing_pool_integration.py::prepare` | `configuration_targets` exposed 10/15/20 with `ready = len(questions) >= n`, plus `ENTIRE_POOL_NO_SILENT_TRUNCATION` | Selection targets, **not** maximums; 20 could previously be reported as ready |
| `stage_four_question_development.dart` preset list `[5, 10, 15, 20]` | Generation request preset | Not a confirmed-pool maximum; unchanged |
| `stage4_development_notifier.dart::confirmSelected` | Sends selected question IDs to the atomic confirmation endpoint; server result is authoritative | Existing confirmation mechanism reused; no UI redesign |
| `services/confirmed_question_pool.py::build` | Derived the accepted pool from current, eligible, confirmed fixed/generated questions | Correct authoritative choke point, but previously had no maximum |
| `services/v7_question_selection.py::{record,confirm_pool}` | Append selection and atomic confirmation events | Correct write choke points, but previously had no maximum |
| `project1/routing_design_context.py::build_confirmed_pool_context` | Built the Adaptive Routing packet from the entire confirmed pool | Now guarded before any model input is prepared |
| `services/dynamic_cq_release.py::{build,verify}` | Built and verified exact manifest/policy bindings | Now guarded at release boundary |

Therefore the existing 15 configuration did **not** satisfy the owner requirement by itself.

## 3. Implementation changes

### 3.1 Authoritative quantity contract

`backend/src/sitewise/services/confirmed_question_pool.py`

- Added `MAX_CONFIRMED_QUESTIONS = 15`, `CONFIRMED_POOL_QUANTITY_POLICY = 'confirmed-pool-maximum/15'` and `POOL_QUANTITY_REFUSAL = 'CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED'`.
- Added `quantity_summary`, `enforce_maximum` and `enforce_maximum_count`.
- `build()` now enforces the maximum after all accepted fixed/generated questions are assembled and returns `quantity_control`.
- Refusal detail includes exact count, maximum, fixed/generated split, every question ID, blocked downstream stages, and explicit flags `pool_truncated=False` and `required_measurements_dropped=False`.

### 3.2 Confirmation write guard

`backend/src/sitewise/services/v7_question_selection.py`

- Added `_confirmed_pool_ids`, which reads the authoritative pool inside the same database transaction that will append a selection event.
- `record()` rechecks the projected pool before a single `CONFIRM`; re-confirming an already presented question does not increase the count.
- `confirm_pool()` rechecks the projected replacement pool before any append.
- The existing expected revision, confirmation, context and question-version checks are unchanged.

### 3.3 Adaptive processing guard

- `project1/routing_design_context.py::build_confirmed_pool_context` refuses an oversized pool before building `DesignContext`, facts or prompt input.
- `services/routing_pool_integration.py::prepare` now reports `quantity_control` and marks 10/15/20 as `SELECTION_TARGET_NOT_A_MAXIMUM`; the 20 target can never be ready under the owner maximum.
- `execution_preview` includes `confirmed_pool_maximum` in the bounded consent manifest.
- `confirmed_routing_policy.py::execution_contract_readiness` reports `maximum_confirmed_questions` and `quantity_policy`.

### 3.4 Release guard

`backend/src/sitewise/services/dynamic_cq_release.py`

- `build()` and `verify()` call the same CP15 maximum check and map a refusal to `CqRefused('CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED', 409)`.
- Existing manifest, design, version and adoption binding checks remain intact.

### 3.5 Deliberately not changed

- No `CustomerQuestionnaireService.present()` counter.
- No `ReadySetPolicy` respondent budget.
- No new routing engine, EGD-CS catalogue generator, table, schema, consent mechanism or Stage 5 preparation control.
- No question generation, correction or recovery module owned by Codex.
- No Stage 4 UI change.

## 4. Acceptance verification matrix

Legend: **HERMETIC** = new isolated test; **EXISTING_HERMETIC** = existing isolated suite; **SOURCE** = source-level verification; **LIVE** = actual database/publication evidence.

| Test | Verification | Evidence | Result / classification |
| --- | --- | --- | --- |
| CP15-T01 | Fewer than 15 permitted | `test_cp15_t01_valid_questionnaire_with_fewer_than_15_is_permitted` | PASS / HERMETIC |
| CP15-T02 | Exactly 15 permitted | `test_cp15_t02_valid_questionnaire_with_exactly_15_is_permitted` | PASS / HERMETIC |
| CP15-T03 | 16 refused before adaptive processing | `test_cp15_t03_16_questions_are_refused_before_adaptive_context_build` | PASS / HERMETIC |
| CP15-T04 | Fixed and generated share one maximum | `test_cp15_t04_fixed_and_generated_questions_share_one_maximum` | PASS / HERMETIC |
| CP15-T05 | Refresh/re-selection cannot bypass | `test_cp15_t05_refreshed_selection_is_rechecked_not_exempted` | PASS / HERMETIC |
| CP15-T06 | Adaptive Routing input contains at most 15 | `test_cp15_t03...` plus `test_cp15_t06_adaptive_routing_input_builds_at_the_maximum` | PASS / HERMETIC + SOURCE |
| CP15-T07 | EGD-CS binds same confirmed versions | `test_cp15_t07_t08_context_versions_are_the_binding_source`; `confirmed_routing_policy._adopted_execution_policy` version binding; existing `test_egd_ready_set.py` | PASS / HERMETIC + SOURCE; LIVE BLOCKED_BY_CP12_CP14 |
| CP15-T08 | Adopted routing policy preserves set | `confirmed_routing_policy.assemble` derives versions from the same context; existing transition tests | PASS / SOURCE + EXISTING_HERMETIC; LIVE BLOCKED_BY_CP12_CP14 |
| CP15-T09 | Released questionnaire contains at most 15 | `test_cp15_t09_release_build_refuses_an_oversized_pool_without_truncation`; `dynamic_cq_release::{build,verify}` | PASS / HERMETIC; LIVE BLOCKED_BY_CP12_CP14 |
| CP15-T10 | Different respondent journeys can differ in length | Existing `test_adaptive_customer_service_paths.py` and `test_egd_ready_set.py` | PASS / EXISTING_HERMETIC; LIVE BLOCKED_BY_CP12_CP14 |
| CP15-T11 | Required measurements not silently removed | `test_cp15_t11_conflict_report_preserves_every_requested_question` | PASS / HERMETIC |
| CP15-T12 | Five adaptive behaviours remain operational | Existing `test_egd_ready_set.py`, `test_adaptive_customer_service_paths.py`, `test_transition_execution.py` | PASS / EXISTING_HERMETIC; LIVE BLOCKED_BY_CP12_CP14 |

Command executed:

```bash
SITEWISE_TEST_ISOLATION=off backend/.venv/Scripts/python.exe -m pytest -q \
  backend/tests/project1/test_cp15_questionnaire_quantity.py \
  backend/tests/project1/test_egd_ready_set.py \
  backend/tests/project1/test_adaptive_customer_service_paths.py \
  backend/tests/test_adaptive_journey_plan.py \
  backend/tests/project1/test_ic01_pool_subset.py \
  backend/tests/project1/test_transition_execution.py
```

Result: **101 passed** (9 new CP15 + 92 prior adaptive tests). The isolation guard was acknowledged for this run because the local `DATABASE_URL` points at a non-authoritative database; these tests are hermetic and issued no database writes. No actual database execution, provider call or manual application test was performed.

## 5. Status

| Item | Classification |
| --- | --- |
| Confirmed-pool maximum implementation | IMPLEMENTED_AND_VERIFIED (hermetic) |
| Confirmation write guard | IMPLEMENTED_AND_VERIFIED (source + hermetic pure logic) |
| Adaptive Routing input guard | IMPLEMENTED_AND_VERIFIED (hermetic) |
| EGD-CS/policy/release compatibility | IMPLEMENTED_PENDING_LIVE_EXECUTION |
| Actual current questionnaire assembly | BLOCKED_BY_CP12_CP14 |
| Owner acceptance | OWNER_ACCEPTANCE_PENDING |

The entire CP15 checkpoint is **not** complete until an actual current questionnaire is assembled and verified.
