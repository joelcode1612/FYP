# Stage 4 Generation / Retry / Remaining-Question Counting — Implementation Handoff

**Status:** implementation and technical verification complete. **Final functional acceptance is pending owner confirmation.** No commit or push was made.

## 1. What changed

### Frontend (`fyp_jaspr_web`)

- `lib/features/assessment/presentation/components/stage_four_question_development.dart`
  - No Resume Preparation / Drop Preparation controls remain.
  - Dashboard counts now prefer `generation_scope` from the backend: `original_requested`, `persisted_unique`, `outstanding`, and backend `percent`.
  - Retry button text uses the backend eligible-slot count: `Retry N eligible missing questions`.
  - Shortfall messages distinguish eligible, unknown, terminal and otherwise blocked slots when a backend scope is present.
  - Activity row for a manual retry uses the cumulative scope, so a retry campaign with zero remaining still does not falsely report the original request as complete.
  - The approved five-label status chip is unchanged visually; the precise execution state is exposed as `title`/`aria-label`.

- `lib/features/assessment/presentation/components/adaptive_preparation_panel_v2.dart`
  - Earlier in this workstream: V2 dropped/resume view state and controls were removed.

- `lib/features/assessment/data/qg_generation_api.dart`
  - Added typed `QgGenerationScope` and `QgGenerationSlot` models.
  - Added `QgGenerationScope.retryPlan`, which converts server eligible slots into exact `objective_ids`, `question_counts`, and `request_purposes`.
  - `generateV7`, `executionPreview` and `grantExecutionConsent` can now carry `recovery_of_campaign_id`, `question_counts` and `request_purposes`.

- `lib/features/assessment/application/stage4_development_notifier.dart`
  - Added `generationScope` and `executionStatus` to immutable state.
  - Added `Stage4ExecutionState` for not-started / preparing / awaiting consent / processing / validating / saving / completed / action required / failed / unavailable / unknown.
  - A failed status read now clears `generating` and `activeExecution`; it does **not** claim processing and does not dispatch a replacement request.
  - Retry now uses backend eligible measurement slots — `(objective, purpose, ordinal)` — not unique objective IDs.
  - The exact retry plan is carried unchanged through preview → consent → dispatch.
  - Silent actionable returns in `generate()` and `_generateCanonical()` were replaced with explicit messages.

### Backend (`backend`)

- `src/sitewise/services/qg_generation_scope.py` (new)
  - Derives one cumulative scope from server-written campaign artifacts and owner-bound authorization rows.
  - Outputs `original_requested`, `persisted_unique`, `outstanding`, `eligible`, `blocked`, `unknown`, `terminal`, `eligible_slots`, `outstanding_slots`, and `percent`.
  - Treats a consent refusal before dispatch as an authorization defect that can be corrected; it does not call an unspent slot an unknown paid outcome.
  - Rejects any retry plan that does not exactly match the server's eligible slots.

- `src/sitewise/services/qg_generation_status.py`
  - Attaches `generation_scope` to the status read.

- `src/sitewise/services/qg_v7_execution.py`
  - `prepare()` and `grant()` accept and validate a retry scope.
  - Preview/grant use the same model default through `default_qg_model()`.

- `src/sitewise/services/legacy_qg_generation.py`
  - `generate()` accepts `recovery_of_campaign_id` and validates the retry plan against backend scope.
  - `plan.json` and `summary.json` now carry `scope_id` and `recovery_of_campaign_id`.

- `src/sitewise/api/v1/qg_v7_generation.py`
  - Generate, preview and consent request models accept the retry-plan fields with `extra='forbid'` still enforced.

## 2. Technical verification performed

| Check | Result |
|---|---|
| Dart analyzer on the four edited Dart files | No errors. Remaining analyzer notices are pre-existing style infos. |
| `dart test test/stage4_generation_report_test.dart` | **20/20 passed** |
| Backend focused QG suite (`scope`, model alignment, recovery, budget reservations, status unknown) | **74/74 passed** |
| `py_compile` on all edited backend modules | Passed |
| `flutter build web --release -t lib/main.client.dart` | Passed; `build/web` produced |
| Backend health on `http://127.0.0.1:8090/health` | `200` |
| Live shared QG model default | `deepseek-v4.1-flash:free` |

New regression coverage includes:

- cumulative `10 → 5 saved / 5 remaining → 7 / 3 → 9 / 1 → 10 / 0`;
- ten missing measurements for one objective remain ten slots, not one objective;
- a superseded failure cannot authorize another dispatch;
- consent refused before dispatch yields 14 eligible slots plus 1 terminal held slot in a 15-request campaign;
- retry plan must exactly match backend eligible slots;
- scope counts replace per-campaign counts in the dashboard;
- a failed status read never claims processing.

## 3. Checkpoint status — technical evidence only, not final acceptance

- `RESUME_AND_DROP_CONTROLS_REMOVED` — technically verified. Component tests assert no Drop control and no deferral control.
- `GENERATION_RETRY_SCOPE_CORRECTED` — implemented and technically verified by scope/plan tests and transport tests. Owner functional confirmation pending.
- `CUMULATIVE_QUESTION_ACCOUNTING_VERIFIED` — technically verified with synthetic cumulative scenarios and component rendering tests. Owner live-sequence confirmation pending.
- `GENERATION_FAILURE_ROOT_CAUSE_IDENTIFIED` — confirmed: consent preview used `provider.MODEL` while dispatch used `settings.qg_model`, so the exact consent descriptor did not match and no provider call was made. Model-alignment regression test passes. Owner live re-dispatch confirmation pending.
- `EXECUTION_RECONCILIATION_PRESERVED` — technically verified. Campaign identity and poll-epoch guards remain; failed status read no longer implies processing.

## 4. Owner functional verification instructions

### 4.1 Automated checks (repeatable)

```bash
cd fyp_jaspr_web
dart analyze lib/features/assessment/data/qg_generation_api.dart \
            lib/features/assessment/application/stage4_development_notifier.dart \
            lib/features/assessment/presentation/components/stage_four_question_development.dart \
            test/stage4_generation_report_test.dart
dart test test/stage4_generation_report_test.dart
flutter build web --release -t lib/main.client.dart
```

```bash
cd <repo-root>
PYTHONPATH=backend/src python -m pytest \
  backend/tests/test_qg_generation_scope.py \
  backend/tests/test_qg_model_default_alignment.py \
  backend/tests/test_qg_recovery.py \
  backend/tests/test_qg_budget_reservations.py \
  backend/tests/test_qg_generation_status_unknown.py \
  --noconftest -q
```

Expected: no analyzer errors; 20 Flutter component tests pass; 74 focused backend tests pass; release build succeeds.

### 4.2 Live UI sequence

Use a real owner session and an assessment with confirmed Stage 2 context and at least one Stage 3 objective. Do not use this sequence to approve questions unless that is the owner's intent.

1. Open Stage 4 and wait for the status read to finish.
2. Inspect `GET /api/v1/m2/assessments/{m2_id}/qg-v7/generation-status?confirmation_id=...&context_id=...`.
   - Expected: a `generation_scope` object exists after a campaign has run.
   - Expected fields: `original_requested`, `persisted_unique`, `outstanding`, `eligible`, `blocked`, `unknown`, `terminal`, `eligible_slots`.
3. Start a fresh generation for 10 questions.
   - Expected dashboard: `Requested = 10`, `Saved = actual persisted count`, `Unresolved = 10 - saved`.
   - Expected button: `Retry N eligible missing questions`, where `N = generation_scope.eligible`, not the number of unique objective IDs.
4. Perform manual retries until the original 10 are satisfied.
   - Expected cumulative progression: `10 / 5 saved / 5 remaining` → `10 / 7 / 3` → `10 / 9 / 1` → `10 / 10 / 0`.
   - `Requested` must remain 10 throughout. It must not reset to 5, 3 or 1.
   - Already persisted questions must not be retried.
5. Choose a scope containing a terminal hold such as `MISSING_EXACT_OFFER_TERMS` and an unknown provider outcome.
   - Expected: terminal and unknown slots are excluded from `eligible`.
   - Expected message names how many need reconciliation, how many are terminal, and how many are otherwise blocked.
6. Watch a generation while temporarily losing the status endpoint.
   - Expected: the page says the status could not be read, does not show Processing, does not dispatch another request, and preserves the last campaign report.
7. Confirm no Resume Preparation or Drop Preparation control is present anywhere in Stage 4.

### 4.3 Consent model check for the original 15/0/15 failure

Before spending provider budget, inspect the execution-preview response.

- Expected: the `model` on every planned call is the configured QG model (`deepseek-v4.1-flash:free` in this deployment), the same value returned by `qg_v7_execution.default_qg_model()`.
- Expected: no `QG_V7_EXECUTION_CONSENT_REQUIRED` before dispatch solely because preview and generate disagreed on the model.
- If the owner chooses to dispatch, a successful campaign should persist questions; a refusal should now name its actual current cause rather than the old descriptor mismatch.

## 5. Known limitations

1. The backend does not currently emit separate `validating` and `saving` phases. Those states exist in the frontend model, but the deployed status read only distinguishes unresolved processing from terminal states; the page does not invent a phase it cannot prove.
2. Cumulative scope is derived from server-written campaign artifacts and owner-bound authorization rows. A historical campaign whose summary and plan artifacts are both missing cannot be reconstructed; the page falls back to the campaign report and says so through its wording.
3. Older clients that do not send `recovery_of_campaign_id`, `question_counts` and `request_purposes` fall back to campaign-verdict eligibility. They cannot claim backend slot authority.
4. `backend/tests/test_qg_generation_scope.py` and `backend/tests/test_qg_model_default_alignment.py` live under a gitignored test directory. If they must be versioned, use `git add -f`; no staging was done here.
5. No provider spend was initiated by this implementation work, and no final live functional acceptance was performed by the implementer.

## 6. Files changed in this workstream

- `backend/src/sitewise/api/v1/qg_v7_generation.py`
- `backend/src/sitewise/services/qg_generation_scope.py` (new)
- `backend/src/sitewise/services/qg_generation_status.py`
- `backend/src/sitewise/services/qg_v7_execution.py`
- `backend/src/sitewise/services/legacy_qg_generation.py`
- `backend/tests/test_qg_generation_scope.py` (new, gitignored)
- `backend/tests/test_qg_model_default_alignment.py` (existing, gitignored)
- `fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart`
- `fyp_jaspr_web/lib/features/assessment/data/qg_generation_api.dart`
- `fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart`
- `fyp_jaspr_web/lib/features/assessment/presentation/components/adaptive_preparation_panel_v2.dart`
- `fyp_jaspr_web/test/stage4_generation_report_test.dart`

Other modified files in `git status` belong to parallel workstreams and were not touched here.
