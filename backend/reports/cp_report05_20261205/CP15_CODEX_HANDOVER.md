> LATEST AUTHORITATIVE UPDATE: see CURRENT_SYSTEM_COMPLETION_AND_DEMONSTRATION_STATUS.md. CP12 confirmed11/11, QG43/45, holds0; CP13 executed/reviewed; CP14 EGD_CS_READY_SET/1 adopted; CP15 published release889cb1ae-4628-5365-b968-6db9aa35f96d and Android current-run screen verified; CP16 persisted10 automated submissions,11 EE01 snapshots/charts and3 validated genuine technical AI explanations. Actual web report rendering and manual owner acceptance remain pending. Original manual session WITHDRAWN; preserve it. Security acceptance DEFERRED_BY_OWNER. Older snapshots below are historical, not current blockers.

> CURRENT AUTHORITATIVE STATUS: see CURRENT_SYSTEM_COMPLETION_AND_DEMONSTRATION_STATUS.md. All11 slots are approved AND confirmed with persisted owner expectations; unresolved slots0; QG43/45; holds0. CP13 actual call and11 reviewed independent dispositions persisted. CP14 catalogue and EGD_CS_READY_SET/1 policy adopted. Current release blocked by CQ_PUBLICATION_TARGET_UNVERIFIED: publisher DSN absent and existing publisher role NOLOGIN. Earlier missing-slot/expectation snapshots below are retained historical evidence, not current blockers. CP15/16 live customer/report demonstration and owner acceptance remain pending.

# CP15 — Codex handover

Date: 2026-12-05. This handover records the minimum authoritative quantity-control implementation, the corrections to earlier audit findings, and the remaining CP12–CP14 dependencies owned by Codex.

## 1. What was changed

| File | Change |
| --- | --- |
| `backend/src/sitewise/services/confirmed_question_pool.py` | Added `MAX_CONFIRMED_QUESTIONS = 15`, quantity summary helpers, refusal code `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED`, enforcement in `build()`, and `quantity_control` output |
| `backend/src/sitewise/services/v7_question_selection.py` | Added transactional current-pool read and projected-count enforcement in `record()` and `confirm_pool()` |
| `backend/src/sitewise/project1/routing_design_context.py` | Refuses an oversized pool before Adaptive Routing context/prompt construction |
| `backend/src/sitewise/services/dynamic_cq_release.py` | Enforces the same maximum in `build()` and `verify()`, mapped to `CqRefused` |
| `backend/src/sitewise/services/routing_pool_integration.py` | Reports the maximum, marks 10/15/20 as selection targets, and includes the maximum in the execution manifest |
| `backend/src/sitewise/services/confirmed_routing_policy.py` | Reports `maximum_confirmed_questions` and `quantity_policy` in readiness output |
| `backend/tests/project1/test_cp15_questionnaire_quantity.py` | New hermetic CP15 acceptance tests (9) |
| Audit/checkpoint reports | Corrected the withdrawn respondent-time guard recommendation and registered CP15 status |

`git diff --stat` at handover: 6 backend source files changed. The new test file is under `backend/tests/project1/`, which is ignored by the repository `.gitignore` but present on disk.

## 2. What was deliberately not changed

- No Question Generation, correction or recovery module owned by Codex.
- No `CustomerQuestionnaireService` respondent-time counter.
- No `ReadySetPolicy` budget field or runtime presentation guard.
- No new routing engine, EGD-CS generator, catalogue table, schema, consent mechanism or Stage 5 preparation UI.
- No Stage 4 UI redesign.
- No database row, cloud request, policy adoption, service restart or frontend rebuild.

All pre-existing uncommitted/untracked files were preserved.

## 3. Corrected audit position

The earlier recommendation in `MINIMAL_REQUIRED_FIXES.md` to add a runtime presentation guard is withdrawn. The owner maximum is a **confirmed-pool** maximum. Fixed and generated questions share it; respondent journeys remain adaptive and may be shorter.

Updated documents:

- `EGD_CS_IMPLEMENTATION_COMPLETENESS.md`
- `MINIMAL_REQUIRED_FIXES.md`
- `REMAINING_EXECUTION_DEPENDENCIES.md`
- `ADAPTIVE_DESIGN_AND_ROUTING_INVENTORY.md`
- `CORE_FEATURE_CHECKPOINT_REGISTER.md`
- `CURRENT_RESUME_CHECKPOINT.md`
- `CP11_CP16_OWNER_CHECKLIST.md`

## 4. Verification evidence

```bash
SITEWISE_TEST_ISOLATION=off backend/.venv/Scripts/python.exe -m pytest -q \
  backend/tests/project1/test_cp15_questionnaire_quantity.py \
  backend/tests/project1/test_egd_ready_set.py \
  backend/tests/project1/test_adaptive_customer_service_paths.py \
  backend/tests/test_adaptive_journey_plan.py \
  backend/tests/project1/test_ic01_pool_subset.py \
  backend/tests/project1/test_transition_execution.py
```

Result: **101 passed**. Python `py_compile` passed for all modified backend modules. The test isolation guard was explicitly acknowledged because the local `DATABASE_URL` targets a non-authoritative database; the executed tests are hermetic and performed no database writes.

## 5. Deployment requirements

- Backend Python modules changed: Codex must restart the uvicorn process when convenient. Do **not** restart concurrently with Codex's own work.
- Frontend: no rebuild required. No Dart file was changed.
- Schema: no migration required.
- Configuration: no environment or secret change required.
- No cloud spend and no provider dispatch were used.

## 6. Codex remaining execution chain

1. Resolve the five missing valid measurement slots through the owner-approved correction/reconciliation path. Do not reinterpret failed receipts or spend two remaining calls as if they could fill five slots.
2. Complete Question Generation correction/recovery and confirm the current pool through the existing Stage 4 path.
3. Verify `confirmed_question_pool.build` now returns a `quantity_control` summary with `count <= 15`.
4. Execute Adaptive Design Selection through the existing bounded routing campaign.
5. Review and adopt routing candidates.
6. Supply and adopt a scientifically reviewed EGD-CS catalogue/execution policy with exact question versions.
7. Publish a synthetic development release and authorize the five persistent cases.
8. Run `backend/tools/adaptive_integrated_journeys.py` and capture actual evidence.
9. Only then claim CP13–CP16 integrated acceptance.

## 7. Owner testing and device verification

Current owner testing is **not available** because the confirmed pool is empty. The owner offered a device ID and debugging approval; it has not been requested or used in this CP15 work. When Codex has a complete pool and a running release, provide the app URL and coordinate a device-verified pass of:

- 15-question selection succeeds;
- 16-question selection is refused with `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED`;
- refresh/re-selection still refuses;
- publication contains no more than 15 distinct questions;
- respondent journeys still vary through the existing adaptive rules.

## 8. CP15.3 device access check

Owner supplied device `22c9****` for debugging. The app `com.example.fyp` launched on the device. After enabling `adb reverse tcp:8090 tcp:8090`, the existing signed-in session opened **Questionnaire invitations** (`Surveys` / `/entrepreneur/customer-assessments`) and showed the respondent-safe “not available right now” state. No release/campaign/invitation exists for the target owner/assessment, so CP15.3 remains blocked at the current-release dependency. Evidence: `CP15_DEVICE_ACCESS_VERIFICATION.md` and screenshots under `backend/var/cp15_device_access/`.

## 9. Status at handover

| Item | Classification |
| --- | --- |
| CP15 quantity mechanism | IMPLEMENTED_AND_VERIFIED |
| Earlier runtime-guard recommendation | WITHDRAWN |
| Current live questionnaire | BLOCKED_BY_CP12_CP14 |
| Owner acceptance | OWNER_ACCEPTANCE_PENDING |
| Overall CP15 checkpoint | BLOCKED_BY_CP12_CP14 |
