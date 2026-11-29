# 13 — Code Review Standard and Operating Process

- **Date:** 2026-11-29
- **Branch / HEAD:** `merge_main_jed` @ `27475a22`
- **Author role:** Code Review Expert (read-only inspection; no source, prompt, contract or data was modified)
- **Companion document:** `docs/12_ARCHITECTURE_REVIEW_AND_STANDARDS.md` (2026-11-09, `a9f4ad8`) — the normative rule set
- **Delivered by this document:** `scripts/review-gate.ps1` (the gate, §7) and `scripts/review-baseline.json` (the ratchet baseline, §8). Neither is wired into a hook yet.
- **Scope:** `backend/` (391 `.py` under `src`), `shared_logic/` (129 `.dart`), `fyp_jaspr_web/` (209 `.dart`), `fyp_mobile_app/` (331 `.dart`), 269 test modules

---

## 0. Relationship to document 12 — read this first

Document 12 already defines **four architecture rules**, a normative layer-import table (§7.1), backend and Dart standards (§7.2, §7.3), a contract-change protocol (§7.4), and three review checklists (§8.1–§8.3).

**Document 13 does not restate any of that.** It defines the *mechanism* that makes document 12 execute:

| | Document 12 | Document 13 |
|---|---|---|
| Answers | *What is correct?* | *How is correctness proven, and what blocks a merge?* |
| Contents | Rules, layer table, checklists | Gate, severity, evidence, waiver, record, tiers |
| Failure mode it prevents | Unclear standards | Standards nobody runs |

If the two ever conflict, **document 12 wins on what the rule is**; document 13 wins on whether the rule was actually checked.

---

## 1. Verdict

The project does not have a *standards* problem. It has an **enforcement** problem, and the measurement is unambiguous.

At `27475a22`, the repository's only automated architectural enforcement is `backend/tests/test_architecture.py` (16 guards). Executed on 2026-11-29:

```
14 passed, 2 failed
```

The two failures are not cosmetic:

| Guard | Result | What it means |
|---|---|---|
| `test_route_modules_do_not_gain_new_data_access` | **FAIL** | 12 route modules gained direct data access after the baseline was frozen. The test exists specifically to forbid this. |
| `test_identity_email_collision_fails_closed_without_rekey` | **FAIL** | The fail-closed identity guard is no longer exercised (see §6.2 — the test is stale, not the guard). |

And the guard cannot even start under the checked-in configuration:

```
$ python -m pytest tests/test_architecture.py
! _pytest.outcomes.Exit: TEST ISOLATION REFUSED: 'Final_Location_Analysis' ...
no tests ran
```

`backend/.env` sets `DATABASE_URL=postgresql+psycopg2://postgres:***@localhost:5432/Final_Location_Analysis`.
`backend/tests/conftest.py:196` rejects that target and calls `pytest.exit(..., returncode=97)` before collection — including for the pure-AST tests that open no database at all.

**Therefore:** three independent conditions must all hold for a rule to bite, and today **all three fail**:

1. A gate exists that encodes the rule. → partially (only 4 of ~30 rules are encoded)
2. Something runs the gate without a human remembering. → **no** (no CI, no hook)
3. The gate is green when the tree is healthy, so red means something. → **no** (it is red now, and has been)

Adding more rules before fixing these three would produce more unenforced rules. Sections 4–9 define the minimum mechanism that makes the existing rules enforceable. Section 10 defines how the deep workflow audit (attached specification) runs inside that mechanism.

---

## 2. Measured state of every review mechanism

| Mechanism | Exists | Runs automatically | Currently green | Evidence |
|---|---|---|---|---|
| Rules 1–4 + normative standards | Yes | n/a | n/a | `docs/12_…md` §2–§7 |
| Review checklists (author / reviewer / contract) | Yes | **No** — manual, no trigger | Unknown | `docs/12_…md` §8.1–§8.3 |
| Architectural guard tests | Yes (16) | **No** | **No — 2 fail** | `backend/tests/test_architecture.py` |
| Layer-import ratchet (`LEGACY_ROUTER_DATA_ACCESS`) | Yes | No | **No — 19 actual vs 7 allowed** | `test_architecture.py:326-340` |
| `ruff` (declared in `pyproject.toml` dev deps) | Declared | No | **Not installed** | `backend/.venv/Scripts/` has `pytest.exe`, no `ruff.exe` |
| Dart static analysis | Yes, both apps | No | Unknown | `analysis_options.yaml` = `package:lints/recommended.yaml` only |
| Transport-ban lint for Dart UI | **No** | No | n/a | `package:lints/recommended.yaml` cannot express it |
| `docs/12` enforcement commands | Yes, **stale** | No | **False clean** | §8.2/§8.4 grep `lib/pages`, `lib/components` — both gone (D7) |
| `scripts/review-gate.ps1` | **Yes, added by this document** | No (needs a hook) | L0 green / L1 red | see §7 |
| Pre-commit hook | **No** | — | — | no `.pre-commit-config.yaml` |
| CI | **No** | — | — | no `.github/` directory at all |
| PR / review template | **No** | — | — | no `.github/pull_request_template.md` |
| Defect register | Yes, **three competing** | No | n/a | see D6 |
| Contract golden fixtures | Partial | No | Unknown | referenced by `docs/12` §7.4, not gate-enforced |

**Reading of the table:** the project has invested in *specification* and almost nothing in *execution*. That asymmetry is the root cause of "code quality is uneven" — uneven quality is what you get when rules are known but never checked.

---

## 3. Eight defects in the review mechanism itself

Each defect is a defect *in the process*, not in the product. Product defects found during this inspection are in §10.4.

### D1 — No gate: nothing runs without a human

**Severity:** P1 · **Status:** CONFIRMED
**Evidence:** `ls -a` at repo root returns no `.github/`, no `.pre-commit-config.yaml`, no `.gitlab-ci.yml`; `ls .github/workflows` → "no such directory".
**Impact:** `docs/12` §8.4 literally proposes "CI enforcement (recommended, cheap to add)" and supplies the `grep` commands — but there is no CI to put them in. The recommendation has been unactioned since 2026-11-09. Every rule therefore depends on reviewer diligence, and the current tree (159 modified + 57 untracked paths) shows diligence is not a control.

### D2 — The one gate that exists is red, and nobody noticed

**Severity:** P1 · **Status:** CONFIRMED
**Evidence:** `pytest tests/test_architecture.py` → `2 failed, 14 passed`.
`_router_violations()` returns 19 modules; `LEGACY_ROUTER_DATA_ACCESS` allows 7. The 12 modules not in the baseline:

```
agent_only_flow.py                 project1_stage4_preview.py
ai_execution_status_live.py        project1_stage5_composed.py
assessments.py                     project1_workflow.py
capture_360.py                     public_panorama_publication.py
customer_questionnaire.py          qg_candidate_live.py
project1_objective_proposals.py    qg_candidate_read.py
```

**Impact:** the test is a genuine two-sided ratchet (`test_architecture.py:336` and `:339`) — it fails both when a router *gains* data access and when a cleaned router is *left in* the baseline. That design is correct and unusually good. It has simply never been run in a loop, so 12 violations accumulated silently. Note that 7 of the 12 are the assessment-workflow modules the attached audit specification targets — the layering rule and the workflow audit are the same problem viewed twice.

### D3 — The gate cannot start under the checked-in configuration

**Severity:** P1 · **Status:** CONFIRMED
**Evidence:** `backend/.env` → `DATABASE_URL=…@localhost:5432/Final_Location_Analysis`; `backend/tests/conftest.py:196` → `pytest.exit(returncode=97)`.
**Impact:** "run the tests before you commit" is not a usable instruction, because the cheapest, database-free guards are gated behind a database *identity* check. A reviewer who has not provisioned `project1_pg18_migrated_tests@5544` or a `project1_pg18_test_*` clone gets exit 97 and no information. The practical result is that reviewers skip the step — which is exactly how D2 went unnoticed. The comment at `conftest.py:210` says the code 97 exists "so 'isolation refused' can never be mistaken for 'internal error' in CI" — there is no CI, so the code is currently only ever seen by a human who then gives up.

### D4 — Document 12 mandates an artifact that does not exist

**Severity:** P2 · **Status:** CONFIRMED
**Evidence:** `docs/12` §7.2.3–§7.2.4 require every request body to be a `BaseModel` declared in `backend/schemas/` and every response to declare `response_model=`. `ls -d backend/src/sitewise/schemas` → **absent**. `docs/12` §3.1 itself records "There is no `schemas/` package anywhere under `backend/src/sitewise`".
**Impact:** a standard that cannot be satisfied produces permanent, ignorable noise. `-> dict` handlers remain widespread (`assessments.py` 14, `capture_360.py` 22, `agent_only_flow.py` 14, `catalog.py` 9, `explore.py` 9). A reviewer applying §7.2.4 today must either waive the rule or reject the entire codebase — both destroy the credibility of the checklist. The rule must be restated as a **ratchet** (no new violations; baseline enumerated) until the package exists, exactly as `LEGACY_ROUTER_DATA_ACCESS` already does for Rule 1.

### D5 — No evidence standard, in a project repeatedly burned by unproven claims

**Severity:** P1 · **Status:** CONFIRMED (process) / see §6
**Evidence:** the repository's own history records the failure modes — a byte hash proving the file but not the render; `jaspr build` returning a misleading exit code; a prompt-eval harness returning PASS while persistence was 0 for all four versions; `provider_reported_cost` being `null` while `cumulative_cost_usd` read `0.0`. Each was a claim that outran its evidence.
**Impact:** `docs/12` §8.2 asks reviewers to verify behaviour but never says *what counts as verification*. In this codebase the difference between "the handler returns 200" and "the state transition actually occurred" is where every real defect has lived.

### D6 — Three competing defect registers with no closure authority

**Severity:** P2 · **Status:** CONFIRMED
**Evidence:** `deliverables/PROJECT1_REMAINING_DEFECTS.md` (IDs `R1…`, P0–P3 scale), `deliverables/deferred-defect-backlog.md` (a stub redirecting to `backend/var/e2e/pg18/deferred_defects.md`), `deliverables/BDJ_SCREENSHOT_DEFECT_REGISTER_20261121.md`. Roughly 40 further `deliverables/*.md` audit files contain findings that belong to no register.
**Impact:** a finding has no lifecycle. Nothing distinguishes "found", "accepted", "fixed", "regressed", or "re-verified". `PROJECT1_REMAINING_DEFECTS.md` is honest about this ("Nothing here is fixed by being listed") but that sentence is a symptom, not a design.

### D7 — Document 12's enforcement commands point at paths that no longer exist

**Severity:** P1 · **Status:** CONFIRMED (found while building the gate)
**Evidence:** `docs/12` §8.2 and §8.4 instruct the reviewer to grep `fyp_jaspr_web/lib/pages` and `fyp_jaspr_web/lib/components`. Neither directory exists:

```
$ ls -d fyp_jaspr_web/lib/pages
ls: cannot access ...: No such file or directory
$ ls fyp_jaspr_web/lib
app.dart  core  features  main.client.dart  main.server.dart  shared
```

The Jaspr app was restructured into a feature-sliced layout, `lib/features/<feature>/presentation/{pages,components}`. A reviewer who runs the documented command today gets **zero matches and concludes Rule 4 passes**:

```
$ grep -rnE "WebAuth\.|HttpClient\(|http\.Client\(" fyp_jaspr_web/lib/pages
(no output)          # interpreted as PASS
```

Measured against the real tree, Rule 4 has **22 violating presentation files**, not the 4 reported in `docs/12` §5.1:

```
$ grep -rln "WebAuth\.\|HttpClient(\|http\.Client(\|package:http" \
    --include=*.dart fyp_jaspr_web/lib/features/*/presentation | wc -l
22
```

Sample: `administration/presentation/pages/user_detail_page.dart`, `assessment/presentation/components/business_understanding_panel.dart`, `listing/presentation/pages/property_detail_page.dart`, `profile/presentation/pages/{admin,agent,entrepreneur,owner}_profile_page.dart`, `property_management/presentation/pages/owner_{add_property,dashboard,properties}_page.dart`, plus seven `authentication/presentation/*` files that plausibly warrant a documented exception under §7.5 (`docs/12` never enumerated them).

**Impact:** this is the worst failure mode a review mechanism can have — **a silent pass**. A stale check is more dangerous than no check, because it produces evidence-shaped reassurance. It is also the strongest possible argument for §7: a checklist in a document rots within weeks; only an executed gate stays true. `fyp_mobile_app/lib/presentation` remains clean (0 matches), matching `docs/12` §5.2.

### D8 — Document 12 is stale in both directions

**Severity:** P3 · **Status:** CONFIRMED
**Evidence:** `docs/12` §4 reports Rule 3 as **FAIL**, citing `shared_logic/lib/src/data/repositories/api_intelligence_repository.dart` for `_rating` / `_competitionRating` / `_populationRating` / `analysisFromJson`. That file is now **79 lines** (from ~224) and contains none of those symbols:

```
$ grep -nE "_rating|_competitionRating|_populationRating|threshold|clamp" \
    shared_logic/lib/src/data/repositories/api_intelligence_repository.dart
(no output)
$ grep -rlE "(double _|int _)[a-zA-Z]*(score|rating)|(score|rating|threshold)\s*[<>=]|clamp\(" \
    --include=*.dart shared_logic/lib/src/data/repositories | wc -l
0
```

**Impact:** the document simultaneously **over-reports** (Rule 3 fixed, still shown FAIL) and **under-reports** (Rule 4 4 files, actually 22). A reader cannot tell which verdicts are current. This is not a criticism of the 2026-11-09 review — it was accurate at `a9f4ad8` — it is evidence that a point-in-time audit must not be used as a standing standard. Verdicts belong in the register (§9) with a date; the gate (§7) belongs in the repository.

---


## 4. Review tiers

Not every change deserves the same scrutiny; equal scrutiny everywhere produces uniform skipping. Four tiers, chosen by **blast radius**, not by line count.

| Tier | Trigger | Scope | Reviewer | Output | Blocks merge |
|---|---|---|---|---|---|
| **T0 — Self-check** | Any commit | Changed files only | Author | Gate output pasted into the commit/PR | Yes (gate must be green) |
| **T1 — Change review** | Any change to `api/v1`, `services`, `shared_logic`, a Pydantic model, or a Dart `fromJson` | The diff + every consumer of a changed symbol | One peer | Review record (T1) | Yes |
| **T2 — Stage / contract review** | A change to a stage transition, a status enum, an authorization check, an LLM prompt, or a request/response shape | The stage end-to-end: endpoint → service → table → UI state | Author + owner | Contract checklist (`docs/12` §8.3) + record | Yes |
| **T3 — Adversarial audit** | Before a release, before an owner acceptance, or on request | A named workflow or subsystem, read-only | Independent (not the author) | Full audit report (§10) | Advisory → owner decision |

**Tier assignment is not negotiable by the author.** The rule of thumb: if a wrong answer would be *visible* (a bad label, a broken layout), T1. If a wrong answer would be *invisible and consequential* (a stage advances that should not have, a validation that silently passes, a consent that is consumed twice), T2 or T3.

The 12 modules in D2 all sit at T2 minimum: they own data access *and* stage transitions.

---

## 5. Severity and blocking matrix

Reuse the existing P0–P3 scale from `deliverables/PROJECT1_REMAINING_DEFECTS.md` — do not invent a fourth scale. What is added here is the **blocking** column, which the existing registers lack.

| Level | Definition (unchanged) | Blocks merge | Blocks release | Decided by |
|---|---|---|---|---|
| **P0** | Blocks a stated acceptance criterion or exposes a secret | **Yes, always** | Yes | Owner |
| **P1** | Real functional or evidentiary gap a reviewer would call a failure | **Yes**, unless a dated waiver exists | Yes | Reviewer + owner |
| **P2** | Correctness or hygiene problem, contained blast radius | No, but must be registered | No | Reviewer |
| **P3** | Cosmetic, bookkeeping, documentation | No | No | Author |

Three additional classifications, orthogonal to severity, because they change *who acts*:

| Class | Meaning | Action |
|---|---|---|
| `RULE-VIOLATION` | Breaks a `docs/12` rule | Fix, or add to the ratchet baseline with a waiver (§8) |
| `STALE-TEST` | Test no longer exercises what it claims | Fix the test in the same commit as anything it guards |
| `UNVERIFIED` | Cannot be settled by reading code; needs execution | Escalate to T2/T3; never close as "looks fine" |

---

## 6. Evidence standard

### 6.1 The ladder

Every finding must declare its evidence level. A finding's severity caps the evidence it may claim.

| Level | Name | What it is | Sufficient for |
|---|---|---|---|
| **E0** | Assertion | "This looks wrong" / model recollection | Nothing. Must not appear in a report. |
| **E1** | Code read | `file:line` + the exact statement, quoted | P3, `UNVERIFIED` |
| **E2** | Executed | Command + verbatim output, reproducible by the reader | P2 |
| **E3** | Attribute proof | The specific attribute the change altered was observed to alter — not a proxy (not a file hash, not an exit code, not "the page loaded") | P1, P0 |
| **E4** | Counter-test | A test that **fails** without the fix and passes with it, or an independent reproduction by a second method | P0, and any claim that a defect is *fixed* |

**Hard rules**

1. A byte hash proves the file, never the behaviour. A green exit code proves the command ran, never that the output is correct.
2. "The test passes" is E2 unless the test asserts the attribute in question. A test asserting a *neighbouring* attribute is E1 at best.
3. A claim that a defect is **fixed** requires E4. A claim that it is **absent** requires E3.
4. `UNVERIFIED` is a legitimate, reportable outcome. It is never silently converted into "passes".
5. Every command in a report must be copy-pasteable and must state the working directory and any required environment.

### 6.2 Worked example — why E2 alone is not enough

This inspection produced a case study worth keeping.

**E2 observation:** `test_identity_email_collision_fails_closed_without_rekey` fails.
**E1 read of the test:** it asserts that `ensure_staff_profile(...)` raises `ConflictError` when an email is already bound to a different UUID. A failing security test reads as *"identity rekey fails open"* — a P0.

**E1 read of the implementation** (`backend/src/sitewise/services/user_service.py:179-208`): the guard is present and correct —

```python
collision = self.repo.get_by_email(email)
if collision is not None and collision.user_id != user_id:
    raise ConflictError(...)
```

**The actual cause** (`user_service.py:200-201`):

```python
if role not in rbac.INVITED_PROVIDER_ROLES or not rbac.is_valid_status(account_status):
    raise ValueError("Invalid invited provider role or account status")
```

`rbac.py:120` defines `INVITED_PROVIDER_ROLES = (ROLE_OWNER, ROLE_AGENT)`. The test passes `role='admin'`, so `ValueError` is raised at line 201 — **before** the collision check at line 204 is ever reached.

**Correct finding:** not a vulnerability; a **`STALE-TEST`** (P2). The role vocabulary moved and the fixture was not updated, so a real fail-closed guard is now permanently unexercised. If someone later broke lines 204-208, this test would still fail for the *wrong reason* and nobody would notice the difference.

Had the report stopped at E2, it would have shipped a false P0 — the most expensive kind of error in a review, because it burns owner trust and the next real P0 gets discounted.

---

## 7. The gate

Four layers, cheapest first. A layer that cannot run must say so loudly rather than pass silently.

### L0 — Static bans (no database, < 5 s)

Derived from `docs/12` §8.4, **with the paths corrected** for the feature-sliced tree (D7). Implemented in `scripts/review-gate.ps1`.

| Check | Rule | Scope | Accepted (baseline) |
|---|---|---|---|
| R1 — ORM / session / repository in API | R1 | `backend/src/sitewise/api/v1/**.py` | 36 files |
| R2 — handler returns untyped `dict` | R2 | same | 29 files |
| R3 — scoring / rating / threshold in shared data layer | R3 | `shared_logic/lib/src/data/repositories/**.dart` | **0** (remediated — D8) |
| R4 — transport client in a UI tree | R4 | `fyp_jaspr_web/lib/features/**/presentation/**.dart`, `fyp_mobile_app/lib/presentation/**.dart` | 22 files |

```powershell
./scripts/review-gate.ps1 -SkipTests        # L0 only, for a pre-commit hook
./scripts/review-gate.ps1                   # L0 + L1
./scripts/review-gate.ps1 -UpdateBaseline   # accept current state (waiver policy, §8)
```

**Enforcement mode:** all four are **ratchets**, not bans. A raw ban today would fail on 87 pre-existing files and be disabled within a week. The baseline lives in `scripts/review-baseline.json` and is subject to §8.

**Verified behaviour** (not asserted — executed):

| Scenario | Exit | Observed |
|---|---|---|
| Clean tree, L0 only | `0` | 4 checks PASS |
| Clean tree, L0 + L1 | `11` | `2 failed, 14 passed` — the L1 red of §1 |
| One baseline entry removed | `10` | `NEW VIOLATION: backend/src/sitewise/api/v1/assessments.py` |
| Baseline missing | `12` | gate refuses rather than passing |

The third row is the important one: it proves the ratchet **detects** a new violation rather than merely tolerating a baseline.

### L1 — Architectural guard (no database needed, but currently blocked)

```powershell
cd backend
$env:SITEWISE_TEST_ISOLATION = "off"     # AST-only run; no SQL is issued
./.venv/Scripts/python.exe -m pytest tests/test_architecture.py -q
```

The 16 guards are pure AST/regex over source files. They must be runnable **without** a database identity, because a reviewer's first action should not require provisioning a cluster. Recommended fix (owner decision, not applied here): mark them `@pytest.mark.no_db` and make the `conftest.py:196` session fixture skip the identity check for that marker. Until then the override above is the documented workaround, and it is honest — the destructive-statement guard at `conftest.py:214` is only installed for the authoritative database, and these tests issue no statements.

### L2 — Contract fixtures

Per `docs/12` §7.4 and §8.3. Currently **not gate-enforced**. A payload change must carry a golden-JSON fixture containing `null`, `0`, an empty list and a missing optional key. Blocking for T2.

### L3 — Manual checklist

`docs/12` §8.1 (author) and §8.2 (reviewer). Ticking boxes without running L0–L2 is not a review. The record in §9 must state which layers were executed.

### Gate exit semantics

| Exit | Meaning |
|---|---|
| `0` | All runnable layers green |
| `10` | L0 violation **not** in a baseline |
| `11` | L1 architecture guard failed |
| `12` | Gate could not run (missing tool, missing DSN) — **not** a pass |

`12` is deliberately distinct from `0`. A gate that cannot run has not passed.

---

## 8. Ratchet and waiver policy

The `LEGACY_ROUTER_DATA_ACCESS` pattern (`test_architecture.py:326-340`) is the single best mechanism in this repository and should be generalised. Its value is the **two-sided assertion**:

```python
assert offenders <= set(LEGACY_ROUTER_DATA_ACCESS)          # no new violations
assert offenders == set(LEGACY_ROUTER_DATA_ACCESS)          # cleaned modules must be de-listed
```

The second assertion is what stops the baseline becoming a graveyard. Keep it in every ratchet.

**Adding to a baseline** requires all four, in the same commit:

1. A dated entry with the reason the fix is deferred.
2. A named owner.
3. An expiry (90 days maximum).
4. A linked register entry (§9).

**Removing from a baseline** requires only that the module is clean — the ratchet will demand it.

**Expiry is enforced, not remembered:** a baseline entry past its expiry fails the gate. Otherwise "temporary" means "permanent", which is how D2 happened.

---

## 9. Review record

One register. Not three (D6). Format follows the existing `PROJECT1_REMAINING_DEFECTS.md` conventions so it reads as the same family:

```
### <ID>. <one-line title>
Severity: P0|P1|P2|P3   Class: RULE-VIOLATION|STALE-TEST|UNVERIFIED   Status: OPEN|WAIVED|FIXED|REGRESSED|RE-VERIFIED
Evidence: E1|E2|E3|E4 — <command or file:line>
Location: <file:line> · <function> · <endpoint> · <table>
Claim: <what is wrong>
Proof: <what was observed, verbatim>
Impact: <what breaks, and for whom>
Owner decision needed: <yes/no + the question>
```

**Status transitions are one-way except `REGRESSED`:** `OPEN → FIXED → RE-VERIFIED`. `FIXED` requires E4. `RE-VERIFIED` requires the gate to be green *and* the counter-test to exist. `WAIVED` requires §8's four conditions.

**Closure authority:** the author may move `OPEN → FIXED`. Only a reviewer may move `FIXED → RE-VERIFIED`. No one may close a P0 without the owner.

---

## 10. Track C — the deep workflow audit, placed inside this process

The attached specification ("End-to-End Assessment Workflow and Business Rule Audit") is a **T3 adversarial audit**. It is not a separate activity that competes with this standard; it is the top tier of it. Mapping:

| Spec section | Process home | Tier |
|---|---|---|
| §1 Business rules and constraints | T2 — each stage reviewed against its transition matrix | T2 |
| §2 LLM governance | T2 — every LLM call site is a status/authorization boundary | T2 |
| §3 Workflow and data integration | T2 — contract review across endpoint → service → table → UI | T2 |
| §4 Adversarial review | T3 — independent, read-only, no author involvement | T3 |
| §5 Eight deliverables | T3 report, using §9 record format per finding | T3 |

### 10.1 Why the two halves of the request are the same problem

The specification asks to verify the assessment workflow end-to-end. D2 already found that **7 of the 12 ratchet-violating modules are exactly that workflow**:

`assessments.py` · `customer_questionnaire.py` · `project1_workflow.py` · `project1_objective_proposals.py` · `project1_stage4_preview.py` · `project1_stage5_composed.py` · `qg_candidate_read.py`

These modules perform data access directly in the transport layer. That matters for the audit specifically because **business rules implemented in an endpoint are not visible to the service layer, are not unit-testable there, and are not covered by the architecture guards.** A rule that lives in `project1_workflow.py` can be bypassed by any other caller of the same tables, and no test will notice. The audit's §4 question — "implemented rules that are not enforced during actual execution" — has a structural cause, and it is this one.

### 10.2 Execution constraints (from the specification, restated as gate rules)

- Read-only: no source, prompt, contract, database record or business rule may be modified.
- One agent, sequential — no parallel stage inspection, because stage findings depend on the previous stage's exit criteria.
- Every finding carries `file:line` + function + endpoint + table, at E1 or above.
- The four-way distinction must be preserved per finding: **documented requirement / implemented behaviour / tested behaviour / unverified assumption**. These are four different columns, not one verdict.
- Findings are presented for owner review **before** implementation. Track C produces decisions, not commits.

### 10.3 Deliverable ordering

The eight deliverables are not independent; later ones consume earlier ones.

```
1 Workflow diagram (actual, from source — not the documented order)
   └─ 2 Business rule catalogue
        └─ 3 System constraint catalogue
             └─ 4 Stage transition & status matrix
                  └─ 5 LLM invocation & response-handling matrix
                       └─ 6 API / engine / database traceability matrix
                            └─ 7 Launch eligibility decision table
                                 └─ 8 Defects, risks, recommendations
```

Deliverable 7 is the one that answers the question the owner actually cares about: *under what exact conditions can a questionnaire launch?* It must be a complete decision table — every row a reachable combination, every cell a definite verdict — not a prose summary. If any row cannot be decided from source, it is `UNVERIFIED` and belongs in deliverable 8 as a P0, because an undecidable launch condition is itself the defect.

### 10.4 Findings from this inspection that feed Track C

These are process-adjacent but product-relevant, and should enter the register now rather than wait for the audit:

| ID | Severity | Class | Finding |
|---|---|---|---|
| CR-01 | P1 | RULE-VIOLATION | 12 route modules gained data access; ratchet red (D2) |
| CR-02 | P1 | RULE-VIOLATION | Gate unreachable under checked-in `DATABASE_URL`; exit 97 (D3) |
| CR-03 | P2 | STALE-TEST | `test_identity_email_collision_fails_closed_without_rekey` no longer exercises the fail-closed guard (§6.2) |
| CR-04 | P2 | RULE-VIOLATION | `docs/12` §7.2.3/4 mandate `backend/src/sitewise/schemas/`, which does not exist (D4) |
| CR-05 | P1 | UNVERIFIED | 159 modified + 57 untracked paths at `27475a22`; no review record exists for any of them |
| CR-06 | P1 | RULE-VIOLATION | Rule 4 has **22** violating presentation files, not 4; `docs/12`'s own grep paths no longer exist and return a false clean (D7) |
| CR-07 | P3 | STALE-TEST | `docs/12` reports Rule 3 as FAIL; the violation was remediated — the document is stale in both directions (D8) |

CR-05 deserves emphasis: the working tree contains unreviewed changes to `assessments.py`, `customer_questionnaire.py`, `m2.py`, `project1_workflow.py`, `qg_candidate*.py` and `consent_authorization.py` — the exact modules where authorization and stage-transition rules live. Under §4 these are T2. None has a review record.

CR-06 matters for Track C specifically: `docs/12` §5.1 lists the four Jaspr page files that bypass the service layer, and **that list is obsolete**. A workflow audit that trusts it would examine the wrong files. Any Rule 4 statement in the Track C report must be re-derived from the gate, not quoted from `docs/12`.

---

## 11. Rollout

Three steps. Each has an acceptance condition; none requires a decision from the owner except step 3.

**Step 1 — make the gate runnable (delivered, pending wiring)**
- `scripts/review-gate.ps1` implements L0 + L1 with the exit codes from §7. **Written and verified** — see the table in §7.
- `scripts/review-baseline.json` records the 87 accepted pre-existing violations (36 + 29 + 0 + 22).
- *Remaining:* point `DATABASE_URL` at `project1_pg18_migrated_tests@5544` for full-suite runs, or add the `no_db` marker to the AST-only guards so L1 does not need the override at all.
- *Acceptance:* **met** — L0 returns `0`, L1 returns `11` (correctly, because the tree is red), a removed baseline entry returns `10`, a missing baseline returns `12`.

**Step 2 — make the gate run automatically (1 day)**
- Add `.pre-commit-config.yaml` running L0 only (fast, no DB) on staged files.
- Add `.github/pull_request_template.md` embedding `docs/12` §8.1 plus a field for gate output.
- *Acceptance:* a commit that adds `session.exec(` to an `api/v1` file is refused before it is written.

**Step 3 — clear the red (owner decision required)**
- Either fix the 12 ratchet offenders, or add them to the baseline under §8 (dated, owned, expiring).
- Either fix or de-list the stale identity test.
- *Acceptance:* `pytest tests/test_architecture.py` → `16 passed`.

**Do not start Track C until step 1 completes.** An audit whose findings cannot be gated will produce a report that is filed and forgotten — which is precisely what happened to `docs/12` §8.4.

---

## 12. What this document does not do

- It does not fix any defect it identifies. Every finding is `OPEN`.
- It does not decide whether the 12 ratchet offenders should be fixed or waived — that is an owner call (§11 step 3).
- It does not verify the Dart side. `dart analyze` was not executed; both apps use `package:lints/recommended.yaml` with no custom rules, so Rule 4 has **no** automated enforcement and its current violation count is `UNVERIFIED`.
- It does not verify L2 (contract fixtures) — the golden-fixture inventory was not established.
- It does not audit the assessment workflow itself. That is Track C, and it has not been executed.
- It does not claim the 14 passing guards prove compliance with `docs/12`. They encode 4 rules partially; `docs/12` §7 contains roughly 30 normative statements. 14 passing tests is not 14 rules verified.

---

## Appendix A — Commands used in this inspection

```bash
# working directory: repository root, branch merge_main_jed @ 27475a22
git rev-parse --abbrev-ref HEAD; git rev-parse --short HEAD; git status --short | wc -l
ls -d .github .pre-commit-config.yaml 2>/dev/null          # both absent
ls -d backend/src/sitewise/schemas                        # absent
ls backend/.venv/Scripts | grep -iE "^ruff|^pytest"        # pytest only; no ruff

cd backend
./.venv/Scripts/python.exe -m pytest tests/test_architecture.py -q
#   -> exit 97, TEST ISOLATION REFUSED (Final_Location_Analysis@5432)

SITEWISE_TEST_ISOLATION=off ./.venv/Scripts/python.exe -m pytest tests/test_architecture.py -q
#   -> 2 failed, 14 passed

./.venv/Scripts/python.exe -c "
import sys; sys.path.insert(0,'src'); sys.path.insert(0,'.')
import tests.test_architecture as t
off = t._router_violations(t._router_sources())
print(sorted(off - set(t.LEGACY_ROUTER_DATA_ACCESS)))    # 12 names
print(len(t.LEGACY_ROUTER_DATA_ACCESS), len(off))        # 7 19
"

grep -rn "INVITED_PROVIDER_ROLES" src/sitewise/domain/rbac.py    # :120 = (OWNER, AGENT)
```

### D7 / D8 evidence — the tree restructured, the standards did not

```bash
ls -d fyp_jaspr_web/lib/pages fyp_jaspr_web/lib/components   # both ABSENT
ls fyp_jaspr_web/lib                                        # app.dart core features shared ...

# Rule 4, as docs/12 §8.2 instructs (stale path -> false clean):
grep -rnE "WebAuth\.|HttpClient\(|http\.Client\(" fyp_jaspr_web/lib/pages
#   -> no output

# Rule 4, measured against the real tree:
grep -rln "WebAuth\.\|HttpClient(\|http\.Client(\|package:http" \
    --include=*.dart fyp_jaspr_web/lib/features/*/presentation | wc -l
#   -> 22

# Rule 3, which docs/12 §4 still reports as FAIL:
wc -l shared_logic/lib/src/data/repositories/api_intelligence_repository.dart   # 79
grep -rlE "(double _|int _)[a-zA-Z]*(score|rating)|clamp\(" \
    --include=*.dart shared_logic/lib/src/data/repositories | wc -l
#   -> 0
```

### The gate

```powershell
cd <repo root>
./scripts/review-gate.ps1 -UpdateBaseline   # wrote 36 / 29 / 0 / 22
./scripts/review-gate.ps1 -SkipTests        # exit 0
./scripts/review-gate.ps1                   # exit 11 (L1: 2 failed, 14 passed)
```

The `10` and `12` paths were exercised by removing one entry from a copy of the baseline and by pointing `-BaselinePath` at a non-existent file.

## Appendix B — Review record template (copy into the register)

```markdown
### CR-XX. <title>
Severity: P?   Class: RULE-VIOLATION | STALE-TEST | UNVERIFIED
Status: OPEN
Evidence: E? — <command run, verbatim output, or file:line quoted>
Location: <file:line> · <function> · <endpoint> · <table>
Claim:
Proof:
Impact:
Owner decision needed:
```

## Appendix C — Initial backlog

CR-01 … CR-07 as tabled in §10.4, all `OPEN`, all requiring a decision at §11 step 3.

Two of them (CR-06, CR-07) are findings about `docs/12` itself rather than about the code. They are included because a review standard that cites a stale audit as its source of truth will propagate the staleness — and because the cheapest way to prevent a repeat is to record that it happened.
