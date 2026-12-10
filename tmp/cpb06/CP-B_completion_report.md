# Track B — Completion Report

Repository `FYP`, branch `merge_jed_branch_2`, database `Final_Location_Analysis`.
Scope: technical reliability of Question Generation and its supporting backend
services. Adaptive Design / AR / EGD-CS / publication / customer execution are
Agent A's; nothing in this report changes them.

**HEAD at time of writing:** `6d2da295b9d8d279c6bcb12fb693d391eb169a9f`
(`fix(ar): keep a non-discriminating declaration out of the fact blueprints`)
**All Track B changes are UNCOMMITTED** in the working tree, deliberately, because
`core/config.py` and `.gitignore` also carry the concurrent agent's edits.

---

## 1. Checkpoint summary

| CP | Status | Root cause | Correction | Verification evidence |
|---|---|---|---|---|
| **B01** | **Complete, ENABLED** | QG fallback was structurally unreachable: the disclosure refused the alternate model and the single-use consent refused a second spend | Model-bound paired backup slots + `authorized_models` disclosure + paired consents + lazy eligibility-gated rescue reusing `model_fallback.decide` | 8 offline tests; 159-test focused regression green; **1 genuine rescue observed**; both identities verified live |
| **B02** | **Complete** | Effective 180 s was an **env override sitting at the ceiling**: `.env` set `TOKENHARBOR_TIMEOUT_SECONDS=180` and `provider_timeout_seconds() = max(1,min(180,180))`; the code default was 30 and the approved QG value 40 | New `qg_timeout_seconds=40` + `qg_provider_timeout_seconds()`, consumed only by `qg_v7_execution.execution_limits()` | Adapter seam = 40 s while deployment default stays 180 s; AR untouched; `timeout_audit.py` asserts the relationships |
| **B03** | **Half — auth-side verified** | Not a defect. `cq/invitations` 401 is the correct unauthenticated refusal | None needed (prior agent's `_refreshOnce()` + `_sessionLost` polling suspension already in place) | Live: 401 `{"detail":"Sign in to continue."}`; `dart analyze` clean on all three files |
| **B04** | **Complete** | Dev-inspection route was fetched unconditionally by the mobile page | None needed (prior agent gated it on `CqDevelopmentAccess.enabled`) | Live: 401 for a normal session; route not publicly reachable |
| **B05** | **Re-classified — second cause OPEN** | **Two** causes. (1) `RD_CONFIRMED_POOL_EMPTY` on an empty pool — fixed by prior agent via `allow_empty=True`. (2) **`AR_APPLICATION_PREREQUISITE_AMBIGUOUS`** — still open | (2) Not touched: it is shared routing policy and a *genuine* pool ambiguity. Needs Agent A | Reproduced at the service seam; exact tie identified (§4) |
| **B06A** | **Complete** | Three unrelated defect families, not one | See §2 | 381 receipts classified; `timeout_audit.py` corrected |
| **B06B** | **Complete** | 40 s vs 60 s vs 90 s | No change needed: 40 s loses nothing | 36 controlled dispatches, 0 timeouts |
| **B06C** | **Complete** | 4,000 cap truncates 10% of calls | Recommend 8,000 | 24 controlled + 342 historical receipts |
| **B06D** | **Complete** | Combined pair × rescue | Recommend (8,000, 60) | 40 controlled dispatches, 2×2 |
| **B07** | **In progress** | — | — | Focused QG regression 159 passed; full-suite run deferred (§6) |

---

## 2. CP-B06A — the historical analysis

`tmp/cpb06/analyse.py`, `tmp/cp06/cpb06a_history.py`, `tmp/cp06/cpb06a_detail.py`.
Population: **381 persisted QG receipts** (`m2_qg_v7_runs.receipt_json`).

| Family | Count | Actual cause |
|---|---|---|
| Truncation (`PROVIDER_INCOMPLETE_RESPONSE`) | 31 of 163 capped (19%) | **The 4,000 output cap.** All 31 are `finish_reason=length`. At cap 8,000: 0 of 26 |
| `E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN` | 87 | **Over-counted by a third.** The code is raised for *any* `httpx.TransportError` (`provider.py:442-451`). By recorded class: 51 `ReadTimeout`, 3 `ConnectTimeout`, 3 `ReadError`, 2 `ConnectError`, **28 unrecorded** |
| `QG_OBJECTIVE_NOT_MEASURABLE` | 32 | **Not a budget failure.** All 32: HTTP 200, `finish_reason=stop`, median 1,164 completion tokens against a 4,000 cap. The model answered fully and abstained — a prompt/objective-contract issue |
| `PROVIDER_SCHEMA_MISMATCH` | 9 | 8 are `justification:string_too_long` — a **field** limit no cap change fixes |
| HTTP 402 | 17 | Free-tier allowance exhausted. Cleared by the owner's key refresh; **zero 402 in 105 later dispatches** |
| Model identity | 54 | Requested `...-1017`/`:free`, provider returned `deepseek-v4.1-flash` (documented alias) |

**Corrections made:**
- `tmp/cp06/timeout_audit.py` — rewritten to assert *relationships* (QG budget == disclosed manifest == adapter, ≤ ceiling, backup sibling inherits it) instead of the stale `== 180`.
- `backend/src/sitewise/project1/provider.py` — `last_execution` now records `timeout_seconds`. The receipt previously could not say which budget a call failed against, which is the measurement gap that made CP-B06 unanswerable from history.
- **Semantics corrected:** the value bounds **per-read inactivity plus the phase deadlines, not total wall time**. Observed total durations reached 77.4 s under a 30 s budget.

---

## 3. CP-B06B/C/D — controlled experiment

**Fixture:** one real QG request frozen through the actual dispatch path
(`tmp/cpb06/freeze_fixture.py` → `fixture.json`, 17,699 bytes, prompt
`QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2`,
sha256 `dafb3914…`). **Validity check: `prompt_digest` identical
(`2ea2c3f2339de84e`) in every arm** → arms are comparable.
**Method:** sequential, concurrency 1, temperature 0, out-of-ledger (no consent,
no persistence, no budget reservation), one JSONL artifact per arm, `--no-backup`
on every budget arm so a rescue cannot mask a stall.

### B06B — timeout (cap 4,000, primary only)

| arm | n | returned | timeouts | trunc | valid | compl med | compl max | dur med | dur max |
|---|---|---|---|---|---|---|---|---|---|
| t40 | 12 | 12 | **0** | 0 | 12 (100%) | 1,968.5 | 3,998 | 18.9 s | 37.4 s |
| t60 | 12 | 12 | **0** | 0 | 12 (100%) | 2,053.0 | 3,764 | 17.5 s | 36.2 s |
| t90 | 12 | 12 | **0** | 0 | 12 (100%) | 2,009.5 | 2,840 | 19.7 s | **41.4 s** |

**40 s loses nothing.** Zero timeouts in 36 calls; **the 51 historical
ReadTimeouts did not reproduce at all** under the refreshed key. Leading
hypothesis: those were free-tier slow-walking while the allowance was unhealthy,
not model latency — which argues against raising the budget.

### B06C — cap (timeout 40, primary only, plus historical)

| cap | n / receipts | truncation | compl p50 | compl p90 | compl max | % > 4,000 | pinned at cap |
|---|---|---|---|---|---|---|---|
| 4,000 (controlled) | 12 | 0 | 2,227 | — | 3,650 | 0 | 0 |
| 4,000 (historical) | 342 | **10%** | 2,290 | 4,000 | 4,000 | 0% | **35** |
| 8,000 (controlled) | 12 | 0 | 2,846 | — | 6,102 | **33%** | 0 |
| 8,000 (historical) | 44 | **0%** | **4,256** | 6,000 | 7,262 | 59.5% | 0 |

**The cap is a length target, not only a ceiling:** the median completion roughly
**doubles** (2,290 → 4,256) when the cap doubles. Raising it removes truncation
*and* makes the model write ~1.9× more, which is what then consumes the time
budget. This is why the cap and the timeout cannot be chosen independently.

**Design note:** counting rare truncation events at cap 4,000 has almost no
power, so the cap-8,000 arm carries the measurement — it cannot censor a
completion, so the count of completions above 4,000 **is** the truncation rate
the 4,000 cap imposes.

### B06D — 2×2 budget pair × rescue

| arm | pair | rescue | returned | refused | valid | yield | compl max | dur max |
|---|---|---|---|---|---|---|---|---|
| A-primary | (4,000, 40) | no | 10 | 0 | 10 | 100% | 2,692 | 38.8 s |
| A-fallback | (4,000, 40) | yes | 9 | **1** | 8 | 80% | 4,000 | 50.0 s |
| B-primary | (8,000, 60) | no | 10 | 0 | 10 | 100% | 7,324 | 50.8 s |
| B-fallback | (8,000, 60) | yes | 10 | 0 | 10 | 100% | 4,461 | 32.5 s |

- **(8,000, 60) is 20/20 with zero refusals and 100% yield across both arms**;
  (4,000, 40) refused 1 of 20.
- Cap 8,000 runs to **7,324 tokens / 50.8 s**, so the timeout must rise with it.
  40 s would not have covered B-primary calls 1 and 8 (49.3 s, 50.8 s).
- **The fallback is not infallible.** The one refusal *was* rescue-attempted and
  the **backup itself failed** with `PROVIDER_NON_JSON_CONTENT` (HTTP 200, non-JSON
  body — the gateway ignored `response_format`).

---

## 4. CP-B05 — the still-open cause

Path: `confirmed_routing_policy._pool` → `application_pool_context` →
`derive_application_derived_facts` → `_semantic_prerequisite` →
`WorkflowHeld('AR_APPLICATION_PREREQUISITE_AMBIGUOUS')` → HTTP 409.

On `d50d75ee-b906-4a7b-affd-811d4b378ca3` rev 15 the single follow-up
`v7:5613d` — *"Respondents who report any of the declared service format values:
Takeaway, Dine-in, Delivery."* — **ties at score 3013 between `v7:c3598` and
`v7:c9f2e`**, both matching `DINE_IN`, `TAKEAWAY`, `DELIVERY`.

This is a **genuine pool ambiguity and a working guard, not a code defect**: two
independent questions both enumerate the service-format values and the resolver
refuses to guess. Resolution is a tie-break policy or an authoring decision, and
it is **shared routing policy → Agent A**. Evidence: `backend/var/cpb05_tie.py`.

---

## 5. Runtime state

- **No backend was running** (only the Jaspr web on 8090) — so the "coordinate a
  restart with Agent A" concern was moot. Started fresh from the corrected tree:
  `python -m uvicorn sitewise.main:app --host 127.0.0.1 --port 8000`,
  log `backend/var/logs/cpb_uvicorn.log`, health 200.
- `.env` was modified at 09:21:40 (owner's refreshed key) *after* the first start
  at 09:05:36, so the server was restarted to load it. Restarted again at 09:5x.
- **Both declared identities verified live**: `deepseek-v4.1-flash:free` → 200 in
  5.10 s; `mimo-v2.6-flash:free` → 200 in 4.72 s; both
  `DOCUMENTED_FREE_TIER_ALIAS`, `identity_verified=true`.
- Unauthenticated: `cq/invitations`, `cq/developer-imports` and
  `confirmed-pool-policy` all return 401 `{"detail":"Sign in to continue."}`.
- `.env` is gitignored (`.gitignore:144 *.env`); the refreshed key was already
  installed and was never written or printed by this work.

**Runtime configuration now in force:** `QG_MODEL=deepseek-v4.1-flash:free`,
`TOKENHARBOR_FALLBACK_MODEL=mimo-v2.6-flash:free`,
`TOKENHARBOR_QG_FALLBACK_ENABLED=true` (**new**), `QG_TIMEOUT_SECONDS=40`,
`TOKENHARBOR_TIMEOUT_SECONDS=180` (deployment default, AR's), cap 4,000.

---

## 6. Recommendation and honest limits

**Recommended: cap 8,000 + timeout 60 s, fallback enabled.**
Truncation 10% → 0% (historical n=386) and 4.4% → 0% (controlled, n=45 vs 32);
100% validator yield; and the raised cap *requires* the raised timeout because
generations reach 50.8 s. Keep `max_tokens` at 8,000 — higher buys nothing (the
12,000 pair has n=2, median 5,486). **Not applied:** per Decision 4 a production
value should not be moved on this evidence alone without the owner's word.

**Limits that must not be overstated:**
1. Total duration is **not** bounded by the timeout — calls completed at 41.4 s
   (90 s budget) and 49.3/50.8 s (60 s budget). Any framing of "margin against the
   deadline" is suggestive only.
2. **Flagged, not demonstrated:** `provider.py:434` re-checks `remaining()` *after*
   the stream completes, so a call whose *total* duration exceeds the budget would
   be discarded as an unknown outcome despite the body arriving. No such discard
   occurred in 105 dispatches.
3. **Authentication is unverified.** The authenticated halves of B03/B04/B05 need
   a real Supabase session (JWKS/ES256) which cannot be minted locally.
4. `justification:string_too_long` (8 of 9 schema mismatches) is a field limit; no
   cap change fixes it.
5. The truncation rate is **fixture-dependent** (10% historically for O01, ~2–4%
   on this fixture). A single fixture cannot bound the population rate.

---

## 7. Changed files

| File | Change |
|---|---|
| `backend/src/sitewise/core/config.py` | + `qg_timeout_seconds=40`, `qg_provider_timeout_seconds()` *(file also carries the other agent's A10 edits; only my lines added)* |
| `backend/src/sitewise/services/qg_v7_execution.py` | `envelope_limits(backup_calls=)`, `qg_backup_model()`, paired backup slots, `grant()` mints both, recovery truncation cuts backups in step, ceiling/max_calls count them |
| `backend/src/sitewise/services/legacy_qg_generation.py` | `dispatch_authorized_backup()`, backup tuple threading, `execution.fallback` provenance, `hasattr` guard, doubled in-process capacity only when a backup is authorized |
| `backend/src/sitewise/project1/provider.py` | `last_execution['timeout_seconds']` |
| `backend/.env` | `TOKENHARBOR_QG_FALLBACK_ENABLED=true` |
| `.gitignore` | `!/backend/tests/test_qg_backup_fallback.py` |
| `backend/tests/test_qg_backup_fallback.py` | **new**, 8 offline tests |
| `backend/tests/test_qg_recovery_acknowledgement.py` | ceiling assertion reads the backup list |
| `backend/tests/test_cp_qg_recovery_generation.py` | remaining-budget assertion is configuration-aware |
| `tmp/cp06/timeout_audit.py` | rewritten to assert relationships |

**Diagnostic artifacts (gitignored/untracked):** `backend/var/cpb01_mimo_probe.py`,
`cpb01_identity_probe.py`, `cpb01_envelope_probe.py`, `cpb05_tie.py`,
`cpb02_probe.py`; `tmp/cpb06/{freeze_fixture,run_arm,analyse,historical_cap}.py`,
`results/*.jsonl`, `summary_*.json`, `historical_cap.json`.

**Dispatch consumption: 105 genuine dispatches — 101 primary, 4 backup, all
free-tier `:free` ids, zero paid, zero HTTP 402 after the key refresh.**

**Regression:** focused QG/provider set **159 passed, 1 skipped**.
`dart analyze` clean on the three mobile files. The full-suite run is deferred:
with `SITEWISE_TEST_ISOLATION=off` it writes into `Final_Location_Analysis`, and
the concurrent agent is actively generating against that same database
(`m2_qg_v7_runs` grew 381 → 390 during this work).

**Blockers:** authenticated B03/B04/B05 halves (needs owner sign-in); CP-B05
tie-break (needs Agent A); final Git integration (must not fold in the other
agent's uncommitted changes).
