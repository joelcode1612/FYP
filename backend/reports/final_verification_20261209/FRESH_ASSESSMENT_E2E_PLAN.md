# Fresh-Assessment E2E Test Plan

**Owner reference:** `#140` (owner-referenced ID; no repository provenance)
**Date:** 2026-12-09
**Environment:** `EXISTING_APPLICATION_ENVIRONMENT_AUTHORIZED`
**Branch:** `merge_jed_branch_2` @ `09054088`
**App:** `http://127.0.0.1:8090` · **DB:** `Final_Location_Analysis` @ `localhost:5432` (PostgreSQL 18.4)

---

## 1. Objective

Prove that a **single fresh assessment** traverses the whole intended chain and that each hand-off is backed by persisted state, not UI state:

```
Stage 1 → Stage 2 → Stage 3 → Stage 4 adaptive preparation → Stage 5
        → Customer Questionnaire → Respondent Target → EE-01
        → Explanation Engine → Report eligibility → Assessment List
        → Assessment Report
```

## 2. Non-negotiable constraints

| Constraint | Consequence for this plan |
|---|---|
| No disposable database, no second cluster, no worktree | All verification runs against `Final_Location_Analysis`; destructive tests are **excluded**, not relocated |
| No dropping/truncating/resetting | Every SQL statement in this plan is `SELECT` |
| No unapproved migration | Adaptive QG/AR cloud dispatch is **out of scope** until `20261208_01` is applied |
| No paid cloud calls without explicit authorization | QG, AR, explanation generation steps are marked `AUTHORIZATION_REQUIRED` |
| No questionnaire publication without authorization | Publication step marked `AUTHORIZATION_REQUIRED` |
| Published questionnaire records must not be edited for testing | Fresh assessment only; the existing release `889cb1ae…` is read-only reference |
| Preserve P01/P04 successor policy boundary | No policy projection assertions; the boundary is asserted as **absent by design** |

## 3. Fixture strategy

Reuse what already exists. Nothing new is created.

| Fixture | Identifier | Reuse |
|---|---|---|
| Property | `MD-01755` (Kota Damansara) | reference case for comparison |
| Marketplace assessment | `25f6e217-4b00-476c-85ef-69ac2eb5c523` | reference |
| M2 assessment | `5d961aa4-a1af-4425-b21e-7c7b7cbdf60a` | reference |
| Confirmation | `233b6055-9713-4ba2-b39c-4103fe4a9776` | reference |
| Release | `889cb1ae-4628-5365-b968-6db9aa35f96d` | read-only comparison |
| Campaign | `d7d74886-3e6d-4456-84f0-7f628a708ef2` | read-only comparison |
| Synthetic run | `5e4fec68-fc53-5e66-8300-f36e5e12ceb9` | read-only comparison |

The **fresh** assessment must be a new row set created through the application, never by SQL insert.

## 4. Execution sequence

Each step records: action, expected persisted effect, verification query or API, evidence artefact.

### Phase A — Preconditions

| Step | Action | Pass condition |
|---|---|---|
| A1 | `GET /health` | `200`, process up |
| A2 | `GET /api/v1/health` | `status: ok` or `degraded` with named cause; `database=ok` required |
| A3 | Confirm HEAD `09054088` and branch `merge_jed_branch_2` | match |
| A4 | Confirm served bundle = build output | `index.html` checksum equal |
| A5 | Confirm `adaptive_qg_enabled = True` | generation status reports adaptive mode |
| A6 | Confirm migration **not** applied | three columns still `varchar(64)` |

### Phase B — Stage 1 to Stage 3 (no cloud cost)

| Step | Action | Expected persisted effect |
|---|---|---|
| B1 | Create a new property assessment in the workspace | new assessment + marketplace link rows |
| B2 | Stage 1: select research objectives | objective proposal / decision rows |
| B3 | Stage 2: complete M2 declaration groups; single hand-off to Stage 3 | confirmation snapshot + business context build |
| B4 | Stage 3: confirm objectives and evidence | confirmed objective set bound to the confirmation |

Verification: `SELECT` on `m2_confirmation_snapshots`, `m2_business_context_builds`, objective decision tables filtered by the new confirmation id.

### Phase C — Stage 4 adaptive preparation

| Step | Action | Gate |
|---|---|---|
| C1 | Open Stage 4; verify readiness payload | none |
| C2 | Verify the generated plan is present in the adaptive context | none |
| C3 | **Adaptive QG dispatch** | `AUTHORIZATION_REQUIRED` **and** `BLOCKED_BY_MIGRATION` |
| C4 | Question review, expected answers, confirmation | none (fixture-free only if C3 produced candidates) |
| C5 | Adaptive routing (AR) full-pool execution | `AUTHORIZATION_REQUIRED` **and** `BLOCKED_BY_MIGRATION` |
| C6 | EGD-CS policy draft → adopt | none (uses confirmed pool) |

Because C3 and C5 cannot run before the migration, **Phase C is verified structurally**: readiness, plan presence, policy draft derivation, and the refusal behaviour of the dispatch path (a 69-character version must be rejected by the column, not silently truncated). That refusal is itself a pass condition for the pre-migration state.

### Phase D — Stage 5 and publication

| Step | Action | Gate |
|---|---|---|
| D1 | Composed questionnaire readback | none |
| D2 | Respondent target count | none |
| D3 | Publication preparation (GET) | none |
| D4 | Publication (POST) | `AUTHORIZATION_REQUIRED` |

### Phase E — Respondent execution

| Step | Action | Expected |
|---|---|---|
| E1 | Open the customer questionnaire for the release | questionnaire renders |
| E2 | Qualification answer (screen-out path) | session `ELIGIBLE` control changes; screen-out persisted |
| E3 | Normal completion path | `SUBMITTED` session |
| E4 | Receipt integrity | valid receipt row |
| E5 | Respondent target progress | `valid_eligible_submitted_respondents` increments by exactly 1 |

E2 and E3 require two distinct respondents; both may be synthetic development accounts. No real customer contact.

### Phase F — EE-01, explanation, report

| Step | Action | Expected |
|---|---|---|
| F1 | EE-01 snapshot build | snapshot row with release + questionnaire version bound |
| F2 | Measurement denominators | `S`/`A`/`V` counts reconcile to eligible responses |
| F3 | Explanation snapshot binding | explanation row bound to snapshot, not to a mutable question |
| F4 | Report preparation | report document assembled |
| F5 | Report eligibility | `report-eligibility` returns eligible + authorized |
| F6 | Assessment List report action | state machine shows the legitimate action only |
| F7 | Report render in browser | 11 charts + bound explanations visible |

F3 requires `AUTHORIZATION_REQUIRED` if a new explanation is generated. If the existing three bound explanations are reused, F3 is verification-only.

### Phase G — Regression guards

| Step | Action | Pass condition |
|---|---|---|
| G1 | Existing release still intact | release `889cb1ae…` row count and checksum unchanged |
| G2 | Historical sessions untouched | no `UPDATE`/`DELETE` outside the new assessment |
| G3 | P01/P04 boundary | no policy projection rows created |

## 5. Evidence capture standard

For each step, capture exactly one of:

- **API**: request method + path + HTTP status + a redacted JSON body excerpt
- **DB**: the `SELECT` text + result rows
- **UI**: full-page screenshot + the URL including `?stage=` + the visible stage title

A screenshot without the URL is not evidence of *which* stage rendered. An API response without a status code is not evidence of authorisation.

## 6. Pass / fail criteria

**PASS** requires all of:

1. A1–A6 pass.
2. B1–B4 produce the expected rows for the **new** assessment id.
3. C1, C2, C4, C6 pass; C3 and C5 are recorded as `BLOCKED_BY_MIGRATION` with the exact refusal message (this is an expected, correct outcome before the migration).
4. D1–D3 pass; D4 recorded as authorised or skipped.
5. E1–E5 pass with an increment of exactly 1.
6. F1, F2, F4, F5, F6 pass; F3 and F7 pass if an authorised explanation exists and the browser is available.
7. G1–G3 pass.

**Any of the following is a FAIL**, not a deferral:

- a UI state that shows progress the database does not contain
- a respondent target count that moves without a matching receipt row
- a report that renders charts not present in the saved snapshot
- an authorisation check that returns `200` to an unauthenticated caller
- a 69-character prompt version silently truncated to 64 characters

## 7. What this plan deliberately does not do

1. **No destructive verification.** Rollback, truncation, crash-recovery and failure-injection scenarios are `DEFERRED` — they cannot be performed safely against the only authorised database.
2. **No new isolated environment.** Where a test would need one, it is marked `DEFERRED`, not relocated.
3. **No paid dispatch** without a per-call owner authorisation receipt.
4. **No publication** without explicit authorisation.
5. **No manufactured conditional branches.** The current instrument has all 11 items independently applicable; conditional skipping is not demonstrable on it and must not be faked.

## 8. Deferred items carried forward

| Item | Reason |
|---|---|
| Adaptive QG live dispatch (C3) | migration unapplied |
| Adaptive routing live execution (C5) | migration unapplied |
| Refusal-path completeness (CP16-A2) | implementation incomplete, not a test-environment issue |
| Report browser rendering (F7) | requires authenticated session |
| Concurrency / lock-ordering verification | destructive; `DEFERRED_BY_OWNER` |
| RLS isolation acceptance | `DEFERRED_BY_OWNER` |
