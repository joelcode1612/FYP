# Adaptive Design & EGD-CS — Functional Acceptance Report (B01–B27)

**Date:** 2026-12-09
**HEAD at report time:** `4b2d3c24` (branch `merge_jed_branch_2`)
**Baseline:** `72c7a6a0` — reconciled; HEAD advanced by two owner-side commits
(`d0daa928` Stage 4 preparation dashboard, `da607767` — which also captured the
functional fixes in this report) and one functional test commit (`4b2d3c24`).
**Database:** `Final_Location_Analysis` @ `localhost:5432` (port 5544 **not**
restored). **Backend:** existing instance on `:8090`, health `ok / database ok`.
**Device:** `22c9eedb` — `device`, `adb reverse tcp:8090 tcp:8090` verified.

---

## 0. Verdict

**Superseded by §16 (CP01–CP02). The owner has since confirmed 7 of the 8
approved questions, so the confirmed pool is no longer empty. The adaptive
design is still NOT generated, and the reason is now identified exactly:
the confirmed pool contains zero conditional follow-up measurements, so zero
derived applicability facts exist and the inherited adaptive AR refuses by
design.**

Historical statement (kept for traceability): the adaptive implementation is
functionally correct in code, and the current assessment was blocked because no
confirmed question selection existed. Genuine cloud QG has run (8 validated
questions persisted and owner-approved; a 9th slot for O03 failed on output-token
truncation). Genuine cloud AR has run historically (50 provider candidates, all
on the legacy design prompt `AR-LT-PROMPT-4-POOL-2`) but **has never run for the
current assessment**.

Nothing in this report is inferred from file presence. Every claim cites a
database row, a service readback, or a test result.

---

## 1. B00 — Baseline reconciliation

| Item | Result |
|---|---|
| Requested baseline | `72c7a6a0` |
| Local HEAD at start | `72c7a6a0` (identical — no drift) |
| Reference worktree | `FYP-adaptive-qg` @ `0baec68d` (branch `adaptive-aware-qg-prototype`) |
| Reference snapshot | `backend/reports/adaptive_backend_integration_20261208/reference_preservation/` |
| Integration commit | `171ff52a` (adaptive-aware QG + strict full-pool AR) |

---

## 2. B01 — Adaptive backend integration

Traced against the 20-component matrix in
`cp_report05_20261205/ADAPTIVE_E2E_ACCEPTANCE_READY_20261209.md`, re-verified in
source. Every component has a real caller, not just a file:

| Component | Source | Runtime caller | Status |
|---|---|---|---|
| Automated Measurement Planner | `automated_measurement_planner.build_automated_plan` | `adaptive_generation_context.inject_application_plan`; `adaptive_full_pool_ar.build_application_plan` | ACTIVE |
| Adaptive-aware QG | `legacy_qg_generation.generate` + prompt `…-AA-2` | `POST …/qg-v7/generate` | ACTIVE (executed — §3) |
| Strict full-pool AR | `adaptive_full_pool_ar.build_application_full_pool_prompt` | `routing_pool_integration.prepare/_execute` | ACTIVE (historical executions) |
| Derived applicability facts | `derived_applicability_facts` + engine | `derive_application_derived_facts`; compiler | ACTIVE |
| Relationship evaluation | `adaptive_relationship_evaluation.classify_adaptive_evaluation` | `evaluate_application_full_pool_ar` | ACTIVE |
| Targeted recovery | `targeted_adaptive_recovery.build_recovery_plan` | `evaluate_application_full_pool_ar` | BUILT + PERSISTED, not auto-consumed (§6) |
| EGD-CS engine | `routing_design_engine._execute_ready_set` | `execute_release_transitions`; CQ runtime | ACTIVE |
| Policy preparation | `confirmed_routing_policy.derive_default_execution_policy` / `prepare_execution_policy` | `/execution-policy/draft`, `/prepare` | ACTIVE |
| P01–P05 execution | `_execute_ready_set` (`:965`, `:971`, `:989`) | respondent runtime | ACTIVE (§4) |

**Deliberately absent, not missing:** AR emits no terminal policies (P01/P04 are
EGD-CS responsibilities); fixed-core objective mapping is `NOT_ESTABLISHED_R1` by
design. **Inactive for the current assessment:** everything downstream of the
confirmed pool (AR, adoption, policy) — because the pool is empty (§7).

---

## 3. B02 / B20 / B23 — Genuine cloud Question Generation

Assessment `da774d86-2e75-41a5-8ab2-39bb96a7cd12`, revision 14. Campaign runs
today 05:30, nine dispatches, provider `tokenharbor`, model requested = returned
= `deepseek-v4.1-flash-1017`, prompt
`QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2`
(sha256 `dafb391446a07dae…`), `execution_mode = LIVE`, `identity_verified = true`.

| Objective | HTTP | Finish reason | Tokens (prompt+completion) | Outcome |
|---|---|---|---|---|
| O01 ×2, O02 ×2, O04 ×2, O05, O06 | 200 | `stop` | e.g. O05: 8,348 + 1,752 = 10,100 | question persisted |
| **O03** | 200 | **`length`** | 8,567 + 4,000 = 12,567 | `PROVIDER_INCOMPLETE_RESPONSE`, `failure_detail: len=602 brace_balance=1 quotes_odd=True` |

Persisted, owner-approved questions (`m2_qg_v7_questions`, 8 rows, all
`APPROVED`, owner `f56fa3fa…`, decided 06:10–06:11 today):

| Objective | Question row | Version (sha256 prefix) |
|---|---|---|
| O01 | dd55dcc3 | b58bbe11805f |
| O01 | 45396734 | 647630860e06 |
| O02 | ff6cf053 | 9911073987ae |
| O02 | efdc3664 | 20b9e312ec35 |
| O04 | 10becdb2 | a4279484c0fb |
| O04 | 42ff5705 | 512176119ce6 |
| O05 | 7ad395db | 330f2c0c339a |
| O06 | 463ce9d2 | 4e1f23a162e3 |

**B20 verdict: PASS** for these eight questions — genuine provider responses,
assessment-bound, versioned, validated, persisted, owner-approved. No hardcoded
or synthetic substitute is involved. **O03: FAIL (provider truncation)** — see §7
for the legitimate remedy.

---

## 4. B02 / B21 — Genuine Adaptive Routing execution

| Fact | Evidence |
|---|---|
| Historical genuine AR candidates | 50 rows in `project1.routing_design_candidates`, all `source = CLOUD_PROVIDER`, all with `call_id`, prompt `AR-LT-PROMPT-4-POOL-2` |
| Composition | 18 `ABSTAIN_NEEDS_REVIEW`/CANDIDATE, 28 `ABSTAIN_NEEDS_REVIEW`/UNDER_REVIEW, 4 `PROPOSE`/CANDIDATE |
| Assessments | 5 (12-05 → 12-08): `be3c6847`, `b836f206`, `362eacd4`, `58c02b83`, `5d961aa4` |
| EGD policy ledger | 4× `EGD_EXECUTION_POLICY_PREPARED`, 4× `EVIDENCE_CATALOGUE_ADOPTED`, 4× `EGD_EXECUTION_POLICY_ADOPTED` |
| **Current assessment `da774d86`** | **0 candidates, 0 events — AR has never executed for it** |

**B21 verdict: BLOCKED.** The maintained application can and has executed
genuine AR; it has not for this assessment, and doing so requires one
owner-authorized paid dispatch (§9). No result may be hand-constructed.

---

## 5. B03 / B04 / B22 — Applicability, validators, five patterns

**Applicability machinery (verified in code + tests):**
- Conditions resolve to exact answer codes: `Q_<token>_C<i>` → `AnswerCondition(parent, CONTAINS, codes[i])` (`routing_design_engine.py:1239-1257`). Objectives enter via `related_objectives` and per-question `objective_ids`.
- Deterministic refusals present and tested: `AR_CIRCULAR_DEPENDENCY`, `AR_CONTRADICTORY_CONDITIONS`, `AR_POOL_DISPOSITIONS_INCOMPLETE`, `AR_QUESTION_DISPOSITION_CONFLICT`, `AR_CONDITION_NOT_COMPILABLE`, `AR_RELEASE_QUESTION_SET_MISMATCH`, plus `validate_terminal_policies` (SCREEN_OUT only over qualification-mapped questions).
- Validators were **not** weakened. Coverage-removal protection: `_validate_ready_set_policy` requires exactly one `NORMAL_COMPLETE` and rejects unreachable terminals.

**Pattern status (per `CP05_CP07_ADAPTIVE_CAPABILITY_ACCEPTANCE_MATRIX_20261208.md`, re-checked):**

| Pattern | Runtime | Current questionnaire | Adoption | Evidence |
|---|---|---|---|---|
| P01 Screen-out | RUNTIME_VERIFIED (fixture `6264d3e3…`, receipt `302e592d…`) | Not applicable / not adopted | none | controlled fixture |
| P02 Branching | RUNTIME_VERIFIED (fixture `BRANCH_FULL`) | Not applicable | none | controlled fixture |
| P03 Skip | RUNTIME_VERIFIED (`SKIP_FULL` `3f79f5aa…`, 4 presentations of 6) | Not applicable | none | controlled fixture |
| P04 Early completion | RUNTIME_VERIFIED (`EARLY` `bf0b9275…`, receipt `6beec36e…`) | Not applicable | none | controlled fixture |
| P05 Normal completion | RUNTIME_VERIFIED | **Verified in production** (EP-02341 session `28d168c1…`, `NORMAL_COMPLETE`, `EV_O02`+`EV_O04` resolved) | adopted (release `4bf40ae2…`) | production session |

**B22 verdict: BLOCKED** for the current questionnaire (no adopted design yet).
Runtime capability is PASS; cloud-generated branch/terminal for this
questionnaire is NOT VERIFIED — and must not be forced into existence.

---

## 6. B05 / B11 — Pattern status correctness (delivered)

**Defects confirmed at `72c7a6a0` in `_patternStatus()`:** applied-design count
included independent questions; P02 and P03 shared one count; prepared terminal
policies were labelled adopted; P05 conflated capability with completion
authority.

**Corrections (committed in `da607767`, test fix `4b2d3c24`):**

| File | Change |
|---|---|
| `backend/.../routing_design_context.py` | Single fact-token rule: `question_fact_token`, `parse_option_fact` (registry refactored to use them) |
| `backend/.../adaptive_design_cards.py` | Cards carry `provenance.routing_effects` + `conditions` resolved to exact codes (`ANSWER_OPTION` / `ANSWER_OPTION_UNRESOLVED` / `OTHER_FACT`) |
| `backend/.../project1_routing_design.py` | `/designs` supplies the confirmed-pool codebook to `compose` |
| `backend/.../confirmed_routing_policy.py` | Contract adds `adopted_terminal_policy_kinds`, `adopted_stopping_policy_id`, `adopted_manifest_sha256` from the **adoption ledger** |
| `fyp_jaspr_web/.../adaptive_pattern_status.dart` | Authoritative derivation: independent never conditional; P02 = branch points, P03 = exclusion gates, reported separately; prepared ≠ adopted; P05 from adopted stopping policy; `Contract not read` honesty |
| `fyp_jaspr_web/.../stage4_adaptive_routing_panel.dart` | `_patternStatus` renders the derivation; layout untouched |
| `backend/reports/stage4_adaptive_20261209/PATTERN_STATUS_DATA_CONTRACT.md` | B13 contract for Agent A |

Agent A's in-flight partial fix (`"Not evaluated"` placeholders awaiting this
contract) was preserved in intent and replaced by the authoritative source.

---

## 7. B06 — Recovery

- **QG automatic recovery:** consumed. `legacy_qg_generation.generate` runs
  bounded rounds against pre-granted slots (`qg_recovery.next_round`); the UI
  popup (`stage_four_question_development.dart:207`) surfaces the outcome.
- **QG manual recovery:** consumed via the same popup + consent-coverage flag.
- **AR targeted recovery:** **produced and persisted, not auto-consumed.** The
  plan is embedded in the execution result (`adaptive_evaluation.recovery`,
  `routing_pool_integration.py:320-325`); no frontend or automatic dispatch
  reads it. Re-evaluation is an owner-initiated re-execution. This is the honest
  limitation; it also guarantees a failed AR never regenerates valid questions
  (`regenerate_entire_questionnaire: false`, `preserve_unaffected_approved_questions: true`).
- **Deterministic routing revalidation / EGD-CS preparation recovery:** no cloud
  calls. Compilation failures are `TransitionRefused`/`WorkflowHeld` before any
  dispatch — verified in `compile_confirmed_pool_design` and
  `prepare_execution_policy`.

---

## 8. B07 / B27 — Current assessment state (live DB)

| Reported blocker | Verified state |
|---|---|
| O03 has no eligible measurement coverage | **TRUE** — O03 dispatch truncated (`finish_reason: length`); 0 O03 questions persisted. The measurement intent exists; this is a provider truncation, not an eligibility defect. |
| Saved questions have no owner approval | **NO LONGER TRUE** — all 8 are `APPROVED` with owner `decided_by` at 06:10–06:11 today. Resolved since the earlier report. |
| Expected answers / confirmed selection incomplete | **TRUE** — `m2_qg_v7_pool_decisions` = 0 rows; `expected_option_codes` are carried only by those events. |

Authoritative contract readback (`execution_contract_readiness`, read-only):

```
future_compilation_mode: LEGACY_TRAVERSAL/1
ready_set_policy_adopted: False
adopted_terminal_policy_kinds: []
confirmed_question_count: 0
blockers: [RD_CONFIRMED_POOL_EMPTY,
           AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED,
           AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED]
```

Stage 4 completion rule (`assessment_progress.py:441-520`) requires a VALID
composition plus complete objective coverage; `completion_enforced = True`
(interim testing policy inactive). With an empty confirmed pool, Stage 4 is
correctly INCOMPLETE and Stage 5 correctly unreachable.

### Minimum legitimate actions to Stage 5 readiness

| # | Action | Who | Paid? | Effect |
|---|---|---|---|---|
| 1 | Retry **O03 only** (targeted QG dispatch) | owner | 1 dispatch (~12.5k tokens max; likely covered by an unused slot — the CP20 `ready_for_covered_dispatch` flag reports this before dispatch) | closes objective coverage |
| 2 | Record **expected answers + confirm selection** for the 8–9 approved questions | owner | no | writes `m2_qg_v7_pool_decisions`; confirmed pool becomes non-empty |
| 3 | Grant + execute **one AR full-pool dispatch** | owner | 1 dispatch (est. ≤12k tokens) | genuine adaptive design for this questionnaire |
| 4 | Review + adopt routing dispositions (one per question) | owner | no | `routing_design_rules` ACTIVE |
| 5 | Prepare + adopt EGD-CS policy (two explicit acts) | owner | no | `EGD_EXECUTION_POLICY_ADOPTED` |
| 6 | Stage 4 completes → Stage 5 preview → **Publish** (explicit) | owner | no | release + execution contract |
| 7 | Device acceptance on `22c9eedb` | owner | no | respondent evidence |

Steps 1–3 are the only paid operations. Nothing above was performed by this
verification.

---

## 9. B08 / B26 — Authorization and consent coverage

**Implementation (`qg_v7_execution.py`, commit `72c7a6a0`):** `prepare()` counts
slots covered by the **identical predicate** `issue()` resolves with
(`owner, assessment, confirmation, objective, input_sha256, prompt_sha256,
model, endpoint, quantity, context_packet_hash, consumed_at IS NULL,
revoked_at IS NULL, expires_at > now()`), exposing `covered_by_existing_consent`
and `ready_for_covered_dispatch` only when every planned call is covered.
`input_sha256 = digest({'call_descriptor': call})` includes `round`, `purpose`,
`ordinal`, revision and scope — so changed scope, changed revision and different
recovery rounds cannot reuse a slot.

**Live invariants (read-only SQL):**

| Check | Result |
|---|---|
| Slots with more than one authorization | **0** (one slot = one dispatch) |
| Consumed slots vs slots with an authorization | 266 = 266 |
| Expired-but-unused slots | 477 (expiry enforced, not counted as coverage) |
| Revoked slots | 16 |
| Slots for current assessment | 135 total, **126 unused** |

**B08 verdict: PASS at code + data level.** Automated edge-case tests
(concurrent retry, expired/consumed/revoked) are **BLOCKED** under B09's rule:
they require database isolation that is unavailable without restoring port 5544,
which is forbidden.

**B26 execution scope (for your authorization):**

| Operation | Dispatches | Estimated tokens | Existing coverage |
|---|---|---|---|
| O03 targeted QG retry | 1 | ≤ 12,567 | likely covered by an unused exactly-bound slot — confirm via `ready_for_covered_dispatch` |
| AR full-pool design | 1 | ≤ ~12,000 | separate AR consent required |
| **Total new spend** | **≤ 2 dispatches** | **≤ ~25k tokens** | — |

The backend enforces dispatch counts and token ceilings, **not** a monetary
ceiling (`maximum_cost: null`, `cost_basis: NO_PRICE_TABLE_DEPLOYMENT`). No
claim of monetary enforcement is made.

---

## 10. B09 / B14 — Tests

| Suite | Result |
|---|---|
| `adaptive_pattern_status_test.dart` (new, 11 cases: independent-not-conditional, P02/P03 separation, prepared≠adopted, stale-not-current, honest-unread, effect↔status, P05 authority) | **11 passed** |
| `stage4_adaptive_routing_notifier_test.dart` + `adaptive_design_cards_test.dart` | **20 passed** |
| `test_routing_context_fact_tokens.py` (new drift guard, 7 cases) | **7 passed** |
| `test_adaptive_full_pool_ar.py`, `test_adaptive_prompt_registry.py`, `test_egd_ready_set.py`, `test_adaptive_customer_service_paths.py` | **39 passed** |
| `test_transition_execution.py` | passed |
| `test_provider_transport_recovery.py` | 6 failed — **pre-existing**: the module and its test are byte-identical to `72c7a6a0` (verified by diff); stub lacks `ledger.run_id` |
| DB-isolation-dependent tests | **BLOCKED** (port 5544 forbidden) |

---

## 11. B13 — UI data contract

Delivered: `backend/reports/stage4_adaptive_20261209/PATTERN_STATUS_DATA_CONTRACT.md`.
Functional track owns status correctness and the backend readback; Agent A owns
layout and styling. Shared-file rule: the panel's `_patternStatus` body belongs
to the functional track, everything else to the visual agent.

---

## 12. B15 / B16 — Stage 4/5 integration and publication readiness

| Check | Result |
|---|---|
| Stage 4 completion gates Stage 5 entry | PASS — `completion_enforced = True`; navigation deferral inactive |
| Stage 5 preview uses the confirmed pool | PASS — `compose_confirmed_dynamic(pool)` builds items only from `pool['questions']` |
| Adopted design in the execution contract | PASS — contract binds `context_digest`, `question_versions`, `routing_adoption_ids` |
| EGD policy bound to the questionnaire version | PASS — `_adopted_execution_policy` refuses on digest/revision/version mismatch (`AR_EGD_ADOPTED_POLICY_BINDING_INVALID`) |
| Ordering / expected options | PASS — options from the stored `question_json`; ordering from the compiled design |
| Publication readiness from backend validation | PASS — `publication_readiness.ready = false` until separate publication authority (`USE_CURRENT_PUBLICATION_AUTHORITY`) |
| Publish action creates release records | PASS in code (`cq_publication_service`); exercised historically (release `4bf40ae2…`) |
| Stage 5 issues QG/AR LLM calls | **None** — Stage 5 is read/compose/publish only |
| Current assessment Stage 5 | **BLOCKED** — Stage 4 incomplete (empty confirmed pool) |

---

## 13. B17 / B18 — Device

| Check | Result |
|---|---|
| `adb devices -l` | `22c9eedb device product:redwood_global model:22101320G` |
| `adb -s 22c9eedb get-state` | `device` |
| `adb reverse tcp:8090 tcp:8090` | configured; `reverse --list` shows `UsbFfs tcp:8090 tcp:8090` |
| Backend `:8090` | HTTP 200; `/api/v1/health` → `{"status":"ok","database":"ok"}` |
| Mobile build | **built successfully by owner** |
| App launch | `flutter run -d 22c9eedb --dart-define=API_HOST_MODE=adb-reverse` (or install the built APK; the app resolves `127.0.0.1:8090` through the reverse tunnel) |

**Device acceptance scenarios (B18), gated on publication:** the current
questionnaire has no adopted conditional design, so P01–P04 cannot legitimately
appear. Exercise P05 + independent questions + ordering + answer revision +
layout/overflow + loading/error + network interruption + duplicate submission +
submission persistence + completion status + respondent count + report
eligibility. Verify P01–P04 on the controlled fixture only, labelled as such.
Use an explicitly authorized test questionnaire; do not seed fabricated
respondents into customer data.

---

## 14. Acceptance matrix

| # | Feature | Source | Caller | Validator | Expected | Actual | Evidence | Verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | Adaptive QG (cloud) | `legacy_qg_generation.generate` | `/qg-v7/generate` | `validate_fixed_candidate` | 10 questions | 8 persisted, 1 truncated | `m2_qg_v7_runs` ×9 | **PASS (8) / FAIL (O03)** |
| 2 | Question approval | `qg_v7_generation.decide` | Stage 4 UI | state machine | owner approval | 8 `APPROVED` | `m2_qg_v7_questions` | PASS |
| 3 | Confirmed selection | `v7_question_selection.record` | Stage 4 UI | quantity guard | 1 event/question | **0 events** | `m2_qg_v7_pool_decisions` | **FAIL (not done)** |
| 4 | Genuine AR (current) | `adaptive_full_pool_ar` | `routing_pool_integration._execute` | `validate_design_candidate` | ≥1 candidate | 0 | `project1.routing_design_candidates` | **BLOCKED** |
| 5 | Genuine AR (historical) | same | same | same | executed | 50 candidates | same | PASS |
| 6 | Applicability codes | `compile_confirmed_pool_design` | `assemble()` | `validate_transition_design` | codes gate questions | code-verified + tests | engine `:1239-1257` | PASS |
| 7 | P01–P04 runtime | `_execute_ready_set` | CQ runtime | terminal validators | pattern terminal | fixture-verified | capability matrix | PASS (fixture) |
| 8 | P05 runtime | same | CQ runtime | same | `NORMAL_COMPLETE` | production session | `28d168c1…` | PASS |
| 9 | Pattern status accuracy | `adaptive_pattern_status.dart` | panel | derivation tests | honest statuses | 11/11 tests | `adaptive_pattern_status_test.dart` | PASS |
| 10 | AR recovery plan | `targeted_adaptive_recovery` | `evaluate_application_full_pool_ar` | plan policy | no mass regeneration | persisted, not auto-consumed | execution result JSON | PASS w/ limitation |
| 11 | Consent coverage | `qg_v7_execution.prepare` | `/qg-v7/prepare` | slot predicate | exact single-use | 0 slots >1 auth | live SQL | PASS |
| 12 | EGD preparation/adoption | `confirmed_routing_policy` | `/execution-policy/*` | binding checks | 2 separate acts | 4 historical adoptions | `routing_design_events` | PASS (historical) |
| 13 | Stage 5 readiness | `execution_contract_readiness` | `/execution-contract` | binding | authoritative | `RD_CONFIRMED_POOL_EMPTY` | live readback | **BLOCKED** |
| 14 | Publication | `cq_publication_service` | `/cq/publication` | separate authority | explicit release | historical release | `cq_manifest_releases` | PASS (historical) |
| 15 | Device prep | — | adb/flutter | — | reachable backend | reverse + 200 | adb output | PASS |
| 16 | Device acceptance | — | mobile app | EGD-CS runtime | P05 etc. | not started | — | **BLOCKED** |
| 17 | Persistence/readback | DB | services | read-only SQL | durable | verified per row | §8 | PASS (executed ops) |

---

## 15. B19 — Handover

**HEAD:** `4b2d3c24`. Working tree clean.
**Device:** `22c9eedb` online; reverse tunnel live; app built by owner.
**Backend:** `:8090` healthy against `Final_Location_Analysis@5432`.

### Your exact acceptance sequence

1. **O03 retry** — Stage 4, generate for O03 only. Before confirming, read the
   prepare response's `ready_for_covered_dispatch`; if `true`, no new consent is
   needed (existing slot covers it). Expect `finish_reason: stop` this time; the
   previous failure was the 4,000-token output ceiling.
2. **Confirm selection with expected answers** for the 8–9 questions. This is
   the single step that unblocks everything; `RD_CONFIRMED_POOL_EMPTY` must
   disappear from `/execution-contract`.
3. **Authorize + execute one AR dispatch** (review the exact disclosure first;
   consent and execution are two separate controls by design).
4. **Review → adopt** each routing disposition; then **prepare → adopt** the
   EGD-CS policy (four separate owner acts).
5. **Stage 4 completes**; open Stage 5, review the composed questionnaire, then
   **Publish** explicitly.
6. On the device: run the app, complete the questionnaire, verify
   `NORMAL_COMPLETE`, answer persistence and respondent count.

### Known limitations (stated, not hidden)

- AR targeted recovery is persisted but not auto-dispatched; re-evaluation is
  manual by design.
- AR emits no terminal policies; P01/P04 exist only through EGD-CS adoption.
- Six pre-existing provider-transport test failures (stub/interface mismatch,
  unchanged since baseline).
- DB-isolation-dependent tests remain blocked; port 5544 not restored.
- The 2 remaining analyzer `info` notices in the panel belong to the visual
  agent's section-navigation code.

---

## 16. CP01–CP02 — Current state and why the adaptive design is not generated

Verified live at 2026-12-09 07:57 (+08:00), HEAD `4b2d3c24`, backend `:8090`
health `ok / database ok`, device `22c9eedb` attached.

### 16.1 CP01 — the confirmed pool now exists

| Fact | Value | Source |
|---|---|---|
| Assessment | `da774d86-2e75-41a5-8ab2-39bb96a7cd12` | `public.m2_assessments` |
| Revision / confirmed revision | `14` / `14` | same row |
| Approved questions | **8** (owner APPROVED 06:10–06:11) | `public.m2_qg_v7_questions` |
| Owner pool decisions | **7 CONFIRM** (event_no 86–92, revision 14, 07:29–07:41) | `public.m2_qg_v7_pool_decisions` |
| Confirmed pool size | **7** | `execution_contract_readiness(...)` |
| `RD_CONFIRMED_POOL_EMPTY` | **cleared** | same readback |
| Remaining contract blockers | `AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED`, `AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED` | same readback |
| Confirmation id | `587afcf9-3703-430f-a88b-c62c32058719` | `load_confirmed_context(...)` |

Confirmed questions and objective mapping:

| Objective | Questions | Confirmed |
|---|---|---|
| O01 | 2 (`45396734`, `dd55dcc3`) | **1** — `45396734` not confirmed |
| O02 | 2 (`ff6cf053`, `efdc3664`) | 2 |
| O03 | **0** | 0 |
| O04 | 2 (`10becdb2`, `42ff5705`) | 2 |
| O05 | 1 (`7ad395db`) | 1 |
| O06 | 1 (`463ce9d2`) | 1 |

So the pool is 7 questions over 5 of 6 objectives. **O03 has no question at all.**

### 16.2 Why O03 is missing — output-token truncation, not scope

All 9 QG slots were dispatched genuinely on 2026-12-09 05:30:

| Slot | Objective | Purpose | `finish_reason` | completion tokens | `max_tokens` | Result |
|---|---|---|---|---|---|---|
| 1 | O01 | VALIDATION | `stop` | — | 4000 | VALID |
| 2 | O01 | EXPLORATION | `stop` | — | 4000 | VALID |
| 3 | O02 | VALIDATION | `stop` | — | 4000 | VALID |
| 4 | O02 | EXPLORATION | `stop` | — | 4000 | VALID |
| 5 | **O03** | EXPLORATION | **`length`** | **4000** | 4000 | **EXECUTION_FAILED / `PROVIDER_INCOMPLETE_RESPONSE`** |
| 6 | O04 | VALIDATION | `stop` | — | 4000 | VALID |
| 7 | O04 | EXPLORATION | `stop` | — | 4000 | VALID |
| 8 | O05 | VALIDATION | `stop` | — | 4000 | VALID |
| 9 | O06 | VALIDATION | `stop` | — | 4000 | VALID |

O03 is **in scope** (it was planned and dispatched) and its response was cut off
at exactly the 4,000-token completion cap (`http_status 200`,
`identity_verified true`, 12,567 total tokens, 27.7 s). O03 is therefore an
**unresolved measurement gap**, not a `NOT APPLICABLE` objective. Stage 4
coverage cannot complete while it is missing.

### 16.3 CP02 — the adaptive design is NOT generated, and why

`prepare()` raises `AR_APPLICATION_PLAN_GOVERNING_EVIDENCE_MISSING` on the first
call; resolving the field names exposes the real refusal
`AR_APPLICATION_DERIVED_FACTS_MISSING`.

The server's own measurement planner, run read-only over the current pool,
returns:

```
planned_measurements: 7   primary: 0   independent: 7   conditional_follow_up: 0
derived_fact_blueprints: 0   held_measurements: 0
```

`adaptive_full_pool_ar.build_application_full_pool_prompt` requires
`context.derived_facts` to be non-empty and raises
`AR_APPLICATION_DERIVED_FACTS_MISSING` when it is empty. Derived facts exist only
for `CONDITIONAL_FOLLOW_UP` measurements. There are none, so the strict adaptive
application AR **cannot produce a packet for this pool** — by design, not by bug.

Root cause chain, each step verified:

1. All 9 QG requests carried purpose `VALIDATION` or `EXPLORATION`; **none**
   carried `CONDITIONAL_FOLLOW_UP` (`m2_qg_v7_runs.receipt_json.request`).
2. Therefore the measurement planner classified all 7 intents `INDEPENDENT`
   with `applicability = ALL_ELIGIBLE_RESPONDENTS`.
3. Therefore zero derived Boolean applicability facts exist.
4. Therefore the adaptive AR refuses before any provider request is built.
5. Independently, the active QG prompt
   `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2`
   instructs the model to "return the same CompactFixedOptionCandidate schema"
   and **not** to emit role, applicability or derived-fact fields. So even a
   planned role could not be persisted into `measurement_rules`, and the
   canonical v7 `MeasurementRules` model
   (`construct, population, reference_period, denominator_codes,
   non_substantive_codes, interpretation`) has no field for it.

**What "inheriting the adaptive branch" did and did not bring.** The AR side was
inherited completely: `adaptive_full_pool_ar.py`, the registered prompt
`ADAPTIVE_APPLICATION_POOL` (`AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-STRICTDEP-1`),
the `adaptive_qg_enabled = True` switch, and the adaptive-aware QG amendment
`...-AA-2`. What was **not** inherited is a pool that carries adaptive structure.
The 8 questions in this assessment were restored from **legacy** candidates
(`TMP_LEGACY_*` temp keys, `legacy_candidate` present, `measurement_role` null,
`applicability` `[]`, `measurement_intent_id` null), so there is nothing for the
adaptive engine to bind.

Across the whole database only **9 of 120** questions carry a `measurement_role`
— all of them on an older assessment (`5d961aa4`, AO01/AO03). The adaptive
application AR has **never** produced a persisted candidate anywhere.

### 16.4 Consequence for the endpoints

With `adaptive_qg_enabled = True` (the default), `GET /confirmed-pool-input`,
`GET /confirmed-pool-execution` and `POST /confirmed-pool-execution/{id}` all
fail at `prepare()` for this pool. They fail with a structured `WorkflowHeld`
reason code rather than a silent success, which is the correct behaviour, but it
means **the adaptive path is currently unreachable for any pool without a
declared conditional follow-up**. With the switch off, the same pool prepares
cleanly against the registered legacy prompt `AR-LT-PROMPT-4-POOL-2`
(blockers reduce to `RD_FRESH_EXECUTION_CONSENT_REQUIRED`).

### 16.5 CP02 verdict

**BLOCKED — no adaptive structure in the confirmed pool.** No provider request
was built, no consent slot was created, no dispatch was made. Zero paid
operations were performed in CP01/CP02.

Consent position for this assessment: 135 slots, 9 consumed, 126 expired-unused,
**0 currently available** — any further dispatch needs a fresh owner grant.

Two independent prerequisites must be satisfied before an adaptive design can
exist, and neither is a code change alone:

1. **O03 must be re-generated** with a completion budget above 4,000 tokens
   (1 paid dispatch) so objective coverage completes.
2. **At least one measurement must be planned as `CONDITIONAL_FOLLOW_UP`** so
   the adaptive AR has an applicability relationship to design. That requires
   the QG request set to declare a dependent intent, and it requires the role to
   survive into the pool — which the current `CompactFixedOptionCandidate`
   contract does not permit.

---

## 17. Publication refusal investigation — `CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED`

Reported symptom: publication refused with `CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED`;
seven confirmed questions each report
`RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED` with `available: 0`.

### 17.1 The exact refusal path

`dynamic_cq_publication._source()` (line 42-45) opens a routing session and calls
`confirmed_routing_policy.assemble(...)`. If `assemble()` returns `ready: False`,
`_source` raises `CqRefused('CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED', 409,
blockers=routing['blockers'])`. Both `preview()` and `publish()` call `_source()`,
so the same refusal guards both.

Inside `assemble()` (lines 54-83), for each confirmed question it builds an
`eligible` list from exactly two branches:

- **(A) adopted rule** — a candidate with `decision='PROPOSE'`, `status='ADOPTED'`,
  matching `question_id` + `question_version` + current `context_digest`, carrying
  exactly one `ACTIVE`, non-test-only rule whose `binding_fingerprint` re-verifies
  and whose `assessment_revision` equals the expected revision.
- **(B) confirmed independence** — a candidate with
  `decision='ABSTAIN_NEEDS_REVIEW'`, `status='UNDER_REVIEW'`,
  `abstention_code='INDEPENDENT_QUESTION'`, plus an owner
  `independent_question_confirmed=true` event matching the same `context_digest`
  and `question_version`.

If `len(eligible) != 1` the question gets
`RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED` with `available=len(eligible)`.

### 17.2 Per-question evidence (live, 2026-12-09 08:15)

Assessment `da774d86-2e75-41a5-8ab2-39bb96a7cd12`, revision **14**,
confirmation `587afcf9-3703-430f-a88b-c62c32058719`,
current context digest `9e5a3f60097cc035abbebd5f57a16c7b198810956fc46c8fd4319b9fb943616e`.

| Question | Version (sha256[:12]) | Objective | In pool | Candidates at digest | Adopted rule | Independence event | Available |
|---|---|---|---|---|---|---|---|
| `v7:7ad395db-bfe6-5a78-8099-c1b4c60cf8e3` | `330f2c0c339a` | O05 | yes | 0 | none | none | **0** |
| `v7:463ce9d2-5e31-55c6-be53-a99e2f4ac810` | `4e1f23a162e3` | O06 | yes | 0 | none | none | **0** |
| `v7:42ff5705-392f-5038-8cb0-7bf189750d17` | `512176119ce6` | O04 | yes | 0 | none | none | **0** |
| `v7:ff6cf053-593b-52db-b2a8-2466ef0d0a9c` | `9911073987ae` | O02 | yes | 0 | none | none | **0** |
| `v7:efdc3664-3d57-5ff7-8ba3-cbad197b7777` | `20b9e312ec35` | O02 | yes | 0 | none | none | **0** |
| `v7:10becdb2-bbee-5035-a1f8-113da5499dcd` | `a4279484c0fb` | O04 | yes | 0 | none | none | **0** |
| `v7:dd55dcc3-7517-5959-8c53-a7c21f8cff54` | `b58bbe11805f` | O01 | yes | 0 | none | none | **0** |

Common to all seven: `routing_design_candidates` for this assessment = **0 rows at
any digest**, `routing_design_events` = **0 rows**, adoption actor = none,
binding fingerprint = none, test-only status = not applicable (no rule exists),
active routing rules = none, genuine AR execution receipt = **none**.

### 17.3 Why each question has zero eligible dispositions

There is no routing candidate of any kind for this assessment. Branch (A) needs an
adopted rule; branch (B) needs an AR abstention the owner then confirms. Both are
derived from AR output, and AR has never run for this confirmed pool. So `available: 0`
is not a per-question defect — it is the single, shared cause: **no AR execution
has occurred for the current confirmed pool.**

Verified independently: the 50 genuine candidates in this database all belong to
five *earlier* assessments and all used the legacy design prompt
`AR-LT-PROMPT-4-POOL-2`. None belongs to `da774d86`.

### 17.4 Why the UI allowed the attempt, and the defects corrected

- `CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED` had **no entry in `REFUSAL_MESSAGES`**,
  so the owner saw a bare machine code with the generic fallback sentence. Added
  an actionable message naming the routing decision as the cause.
- The Dart publication model had **no constant** for the code, so
  `isPublicationBlocked` returned false and the caption fell through to the
  generic "resolve the questionnaire requirements" text, which points at the
  document rather than at Stage 4. Added
  `Stage5PublicationCodes.wholePoolRoutingRequired`, included it in
  `isPublicationBlocked`, and gave it a caption that names Stage 4, the review,
  adoption and independence actions, and the retry.
- The seven per-question blockers **are** carried in the 409 body
  (`detail.blockers`), but both client transports (`auth_stub.dart`,
  `auth_bundle.js`) return only `{ok, status, code, message}` on failure, so the
  structured list never reaches the screen. The authoritative `confirmed-pool-policy`
  endpoint already returns `ready: false` plus the same seven blockers, so the
  Stage 5 screen should read that endpoint rather than depend on the error body.
  This is recorded as the remaining UI integration item.

The three frontend actions were verified to call the correct APIs:
Open for review → `POST /candidates/{id}/review`; Adopt routing rule →
`POST /candidates/{id}/adopt` (`test_only: false`); Confirm independent question →
`POST /candidates/{id}/confirm-independent` (`test_only: false`).

### 17.5 Conclusion

Genuine Adaptive Routing has **not** executed for the current confirmed pool.
Publication is therefore correctly refused, and the refusal is not caused by a
missing candidate review, adoption or independence confirmation — those actions
have nothing to act on yet. No validator was bypassed, no adoption record was
fabricated, and no question was deleted or regenerated.

---

## 18. Mandatory adaptive contract — status (commit `2e92089c`)

Verified 2026-12-09 08:55 (+08:00), branch `merge_jed_branch_2`.

### 18.1 Regression position (proven, not asserted)

| Run | Result |
|---|---|
| With these changes | 54 failed, **1077 passed**, 2 skipped |
| Same command with these files stashed | 54 failed, **1059 passed**, 2 skipped |

The 54 failures are identical with and without the change set, so none is
introduced here. They are the pre-existing provider-stub defect
(`'Ledger' object has no attribute 'run_id'`) plus live-DB `ContextRefused:
ACCESS_DENIED` in disclosure tests. The change set adds **18 passing tests**.

### 18.2 CP01 — measurement planning contract: **BLOCKED**

Current state: 6 permanent objectives are in scope, 5 are covered by 7 confirmed
questions, **O03 is uncovered**. The planner reports
`primary: 0, independent: 7, conditional_follow_up: 0`, so there is **no
prerequisite, no follow-up and no adaptive group** today.

The confirmed research context **can** support the required minimum structure.
Authoritative facts (`restored_v3_inputs.details`):

- `services`: **Takeaway, Dine-in**
- `features`: **Quick collection, Workspace / Wi-Fi, Comfortable seating**
- `products`: Other beverages, Coffee and tea, Bread and pastries, Cakes and desserts
- `occasion`: Social visit · `exact`: **false** (so O03 exact-offer is out of
  scope; the missing O03 item is its *exploration* intent, which is authorized)

Proposed declaration for owner approval — one group, one prerequisite, two
follow-ups, two distinct answer-dependent paths, all grounded in confirmed facts:

| Element | Measurement | Role | Trigger |
|---|---|---|---|
| Prerequisite | existing O04 `v7:10becdb2-bbee-5035-a1f8-113da5499dcd` (service format, family social visit) | `PRIMARY` | always asked |
| Path 1 | **new** O05: importance of *comfortable seating* for a dine-in social visit | `CONDITIONAL_FOLLOW_UP` | `DINE_IN` |
| Path 2 | **new** O05: importance of *quick collection* for a takeaway visit | `CONDITIONAL_FOLLOW_UP` | `TAKEAWAY` |
| Withheld | both follow-ups | — | `EQUAL_PREFERENCE`, `NEITHER`, `CANNOT_JUDGE`, `PREFER_NOT_TO_ANSWER` |

This yields P02 (one parent's options gate two different targets), P03 (the
non-selected follow-up is skipped) and P05 (normal completion), with the
independent questions still asked of everyone. It adds no objective and changes
no permanent objective definition.

### 18.3 CP02 — QG prompt and execution contract: **PARTIAL**

PASS (implemented and tested): the measurement role, construct, target
population and applicability prerequisites survive
planner → QG request → provider response → validation → persistence → confirmed
pool → AR context. The QG response schema is unchanged
(`CompactFixedOptionCandidate`); the model is never asked to invent server-owned
metadata. A conditional follow-up that declares no prerequisite is refused
(`QG_CONDITIONAL_FOLLOW_UP_PREREQUISITE_REQUIRED`).

BLOCKED: O03 recovery and the two follow-up dispatches need authorization.
`execution_limits` accepts only 4000 or 8000 output tokens; O03 stopped at
exactly 4000 with `finish_reason=length`, so 8000 is the supported remedy. This
is not a guarantee — a second truncation must be reported, not looped.

### 18.4 CP03 — AR prompt and execution contract: **PASS for the independent case**

The adaptive application AR no longer refuses a pool because its derived fact
set is empty. Verified live on the real pool:

```
adaptive_application: True
prompt_registration: {key: ADAPTIVE_APPLICATION_POOL_INDEPENDENT,
  version: AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-STRICTDEP-INDEPENDENT-1,
  registered: True}
derived_fact_count: 0
preview blockers: []   ready_for_consent: True
maximum_output_tokens: 10000   request_bytes: 31310
```

Adaptive mode stays enabled. No validator was weakened: with no executable
condition the proposal budget is capped at **0**, so a proposal is impossible by
construction, and the classifier's existing `LEGITIMATELY_INDEPENDENT` outcome
becomes reachable. Conditional proposals still require a governed derived fact.

### 18.5 CP04–CP08

| Requirement | Verdict | Reason |
|---|---|---|
| CP04 adaptive acceptance structure | **BLOCKED** | needs the CP01 group generated (paid QG) |
| CP05 exactly one disposition per question | **FAIL (current state)** | 0 candidates exist; AR has not run |
| CP05 zero invalid refs / cycles / contradictions | **NOT APPLICABLE yet** | no design exists to validate |
| CP06 genuine cloud verification | **BLOCKED** | authorization required |
| CP07 P01–P05 execution evidence | **BLOCKED** | no adopted policy, no AR |
| CP08 publication + DB + device | **BLOCKED** | upstream stages incomplete |

### 18.6 Required dispatch scope (authorization needed)

| Operation | Calls | Max output | Notes |
|---|---|---|---|
| O03 exploration re-generation | 1 | 8,000 | replaces the truncated slot 5 only |
| Follow-up A (dine-in seating importance) | 1 | 8,000 | new conditional measurement |
| Follow-up B (takeaway quick-collection importance) | 1 | 8,000 | new conditional measurement |
| Adaptive AR on the resulting pool | 1 | 10,000 | derives 2 facts, 2 paths |
| **Total** | **4** | — | budget 39 remaining; consent slots available: **0** |

Model `deepseek-v4.1-flash-1017`, provider tokenharbor, no automatic retries.
No other question is regenerated; the 7 valid confirmed questions are reused.
