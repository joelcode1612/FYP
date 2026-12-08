# Legacy Architecture Retirement — Consolidated Manifest

| Field | Value |
|---|---|
| Checkpoint | `CP-LEGACY-CODE-RETIREMENT-01` |
| Status | `DEFERRED_IMPLEMENTATION` |
| Branch / HEAD at time of audit | `merge_jed_branch_2` / `f48034dc` (`ui: finalize Stage 5 published surface and respondent target`) |
| Scope of this document | Investigation, scoped corrections, and a resumable retirement plan. No M2 V1/V2, BDJ, table or endpoint was removed. |
| Rule applied | Preserve Restored V3, BCB, question generation, Adaptive Routing LLM, EGD-CS, questionnaire publication, Explanation Engine and report generation. Do not remove executable functionality or modify database objects under this checkpoint. |

This manifest records every finding with exact `file:line` evidence so the retirement task can resume without re-running the investigation.

---

## 0. Executive summary

| Item | Verdict | Action taken |
|---|---|---|
| 1. Stage 2 loading UI correction | **Door** | Duplicate "Continue to Stage 3" control eliminated; contract v4 accepted; transition now reports its own verdict. |
| 1b. Stage 2 performance investigation | **Root cause identified** | `workflow_readiness` ≈ 4,987 ms; `confirmed_question_pool.build` runs **3×** (3,454 ms, 69%). Fix designed, **not implemented** (refactor deferred). |
| 2. `objective_resolution.py` legacy dependencies | **Live and authoritative** | No M2 V1/V2 imports. "Legacy" strings are persisted data vocabulary. No change. |
| 3. Duplicate Stage 3 completion paths | **Single authoritative path** | `stage3_completion.evaluate/decide`; Restored V3 is an intentional branch. One residual `_OBJECTIVES_SQL`. Consolidation deferred. |
| 4. Obsolete M2 V1/V2 implementations | **Mapped** | Instrument dirs are tools-only; V1 candidate rules are test-only (dead in prod); V2 rules remain registry-reachable (live for historical codes). |
| 5. Unused historical frontend BDJ components | **Mapped** | `research_objective_card.dart` fully dead (0 refs); `project1_research_stage_panel.dart` test-only; others referenced. |
| 6. Inaccurate source comments | **None verified** | `questionnaire_readiness` (cited in a docstring) exists at `project1/questionnaire_readiness.py`. No edit made — correcting a correct comment would be wrong. |
| 7. This manifest | **Delivered** | — |

No cloud execution was performed. No persisted data, prompt, validator or report artifact was modified.

---

## 1. Stage 2 loading UI corrections (authorised — completed)

All changes are in the working tree (uncommitted at audit time) and are presentation/state-flow only.

### 1.1 Duplicate primary action eliminated

The defect: after a declaration was confirmed, the panel restored its primary button while the host was already navigating, producing two "Continue to Stage 3" controls.

- `fyp_jaspr_web/lib/features/assessment/presentation/components/m2_workflow_panel.dart`
  - `onSubmittedToStage3` changed from `void Function()?` to `Future<bool> Function()?` (decl ~L79) so the panel can adopt the host's verdict.
  - New state `_stage3TransitionPending` (~L127), set when submission succeeds (L2514, L2575).
  - New `_handOffToStage3()` (~L2594) awaits the host and restores the action only if the transition was refused.
  - `_stage2ActionSection()` returns `Component.empty()` while pending (L4780) — no second control during the transition window.
- `fyp_jaspr_web/lib/features/assessment/presentation/pages/assessment_workspace_page.dart`
  - `_refreshWorkflowReadiness(... String? untilStageEnterable)` (~L320) settles on the destination stage's own enterability instead of Stage 2 completion.
  - `_continueToBusinessReview` now returns `Future<bool>` (~L432) — `true` only when the checkpoint actually moved; every refusal returns `false`.

### 1.2 Contract version tolerance

- `fyp_jaspr_web/lib/features/assessment/data/assessment_api.dart` (~L933) accepts `sitewise-assessment-workflow/3` **and** `/4` so the frontend does not reject the server's current contract.

### 1.3 Verification status

`dart analyze lib` — 0 errors, 0 warnings.

Three tests in `test/stage2_single_action_test.dart` fail, but they **also fail at HEAD `f48034dc`** on the stashed baseline, so they are pre-existing and unrelated to this work:

| Test | Why it fails |
|---|---|
| `never confirmed offers Submit & Continue to Stage 3` | Guided `presentationV3` layout renders the action only when `_guidedReviewing` (`m2_workflow_panel.dart:384`); the test asserts it on first render. |
| `a confirmation from an earlier revision offers Reconfirm…` | Same gate. |
| `an edited answer turns a current confirmation into Reconfirm` | Same gate. |

Root cause is a stale test expectation (written before the action moved to the review screen), not a production defect. Deliberately **not** modified under this checkpoint, to avoid changing Stage 2 behaviour immediately before submission. Recorded here as a follow-up.

---

## 2. Stage 2 performance investigation (authorised — investigation only)

### 2.1 Measurement

Probes (read-only, no writes):

- `backend/var/tmp/_stage2_perf_probe.py`
- `backend/var/tmp/_stage2_perf_group.py`
- `backend/var/tmp/_stage2_perf_phases.py`
- `backend/var/tmp/_stage2_perf_v7.py`

Result for one readiness call on assessment `c019c67f-…` / M2 `58c02b83-…`:

```
workflow_readiness total                      4,986.6 ms
 calls   total_ms  function
     3    3454.5    confirmed_question_pool.build
    75    1640.7    v7_question_selection.project
     3    1522.1    v7_question_selection.current
     3      66.6    v7_question_selection.rows
     4      20.9    questionnaire_composition.resolve_current_context
     3      11.8    v7_question_selection.events
     1       0.2    question_coverage.derive
```

### 2.2 Root cause

`confirmed_question_pool.build` is computed **three times** per readiness pass, once in each of three independent attach helpers, each inside its own savepoint:

- `assessment_progress._attach_canonical_objectives` (def L996) → build at **L1022**
- `assessment_progress._attach_coverage` (def L1099) → build at **L1130**
- `assessment_progress._compose_evidence` (def L1293) → build at **L1327**

Each build calls `v7_question_selection.project` ~25× (75 total), which dominates the remaining cost.

### 2.3 Recommended correction (deferred)

Compute the pool once in `load_evidence` (L717) for a given `(m2_id, revision, confirmation_id)` and thread it into the three helpers, preserving each helper's savepoint semantics for its own extra reads. Expected saving up to ~2 builds ≈ **2.3 s** (roughly 46% of the readiness call).

**Why deferred:** the change touches shared transactional helpers and objective resolution — both explicitly on the deferred list (`Objective resolution service refactoring`, `Shared backend dependency restructuring`). It must not ride in immediately before submission. This is the single highest-value performance fix in the codebase and should be the first item of the next functional-baseline pass.

---

## 3. `objective_resolution.py` — legacy dependencies (authorised — investigation only)

### 3.1 Verdict: live and authoritative; no legacy code dependency

- Imports are only `sitewise.project1.objective_identity` and `sitewise.project1.qg_v7_input.exact_offer_hold_reason` (L42–L43).
- **No import of any M2 V1/V2 module.** The word "legacy" in this file is *data vocabulary*:
  - item keys `'M2V2-09'` (L99), `'M2V2-09','M2V2-10','M2V2-11'` (L456);
  - the `legacy_objective_id` field (L140, L214, L294);
  - comment at L372 ("Restored V3 registers permanent scope directly; it has no M2V2-09").

### 3.2 Live consumers (do not remove)

| Consumer | Evidence |
|---|---|
| `confirmed_question_pool` | `import` L29; uses `QUESTIONNAIRE` L188; `collect`/`resolve_from_records` L224–L226 |
| `v7_question_selection` | L45–L52 |
| `stage3_completion` | `fixed_registration` L283, L289 |
| `question_coverage` | references L112, L138 |
| `report_decision_register` | reference L117 |

### 3.3 Residual duplication (risk to document, not fix now)

`assessment_progress._OBJECTIVES_SQL` (L601) is still executed at L769 (`_absorb`) alongside the newer `objective_resolution` path. The module docstring (L8–L18) presents `_OBJECTIVES_SQL` as the *superseded* mechanism, yet it remains on the live read path. This is the one genuine duplicate objective enumeration left; consolidating it is deferred (`Objective resolution service refactoring`).

---

## 4. Stage 3 completion validation paths (authorised — investigation only)

### 4.1 Single authoritative implementation

- `stage3_completion.py` is the only Stage 3 completion module. Public surface: `collect` (L514), `decide` (L1086), `evaluate` (L1280).
- `_registration` (L249) delegates to `objective_resolution.fixed_registration` (L289) — already consolidated, not a duplicate.
- `assessment_progress._attach_stage3` (def L883) is a **wrapper**, not a second rule set:
  - Restored V3 branch (L908–L922) uses `RestoredV3Review` and its own `restored-v3-review/1` contract — an intentional per-instrument semantic, not a duplicate.
  - All other instruments delegate to `stage3_completion.evaluate` via a raw cursor on the same connection (L943).

### 4.2 Other `_OBJECTIVES_SQL` definitions (report-scoped, separate)

- `report_additional_research._OBJECTIVES_SQL` (L108, used L217)
- `report_decision_register._OBJECTIVES_SQL` (L150, used L290)

These are report readers, not Stage 3 completion validators. Consolidation deferred.

### 4.3 Conclusion

No true duplicate Stage 3 *completion* validator exists. What looks like duplication is (a) one intentional instrument-version branch and (b) three report/objective SQL readers. Removal/consolidation must preserve `RestoredV3Review` semantics; this is why `Stage 3 completion consolidation` is deferred.

---

## 5. Obsolete M2 V1 / V2 implementations (authorised — investigation only)

### 5.1 Instrument definitions — tools-only

- `src/sitewise/instruments/m2v1_20261114/`
- `src/sitewise/instruments/m2v2_20261122/`

No `src/` module loads these at runtime; they appear only in comments/docstrings (`project1/objective_proposal.py:90`, `rules/bdj_m2v2_expanded_a.py:15`). They are read by `tools/*` authoring/verification scripts (`bdj_objective_shadow_20261121.py`, `m2v2_author_20261122.py`, `pg18_register_m2v2_e2e.py`, `stage34_synthetic_source_fixture.py`, …). **Not runtime code; do not delete while tooling depends on them.**

### 5.2 V1 candidate rules — dead in production

- `src/sitewise/domain/bdj_m2v1_candidate_rules.py`
- `src/sitewise/domain/bdj_candidate_rules_m2v1.py`

Imported only by tests — `tests/project1/test_bdj_m2v1_rules.py:14`, `tests/project1/llm_campaign/test_m2v1_rekeyed_rules.py:19`. **No `src/` importer.** These are the safest removal candidates, but removal also retires their tests (historical replay coverage). Deferred (`Removal of M2 V1 and V2 executable implementations`).

### 5.3 V2 rules — live for historical BDJ codes

- `src/sitewise/project1/rules/bdj_m2v2_expanded_a.py`
- `src/sitewise/project1/rules/bdj_m2v2_ig_proposal.py`

Reachable through the rule registry in `project1/bdj.py` (`'BDJ-M2V2-A-2.0' → …bdj_m2v2_expanded_a` at L72; M2V1 IG entry at L47). Because persisted historical BDJ proposals may reference these rule codes, they remain conditionally live. **Do not remove without an audit of stored `bdj_results` rule codes.**

---

## 6. Unused historical frontend BDJ components (authorised — investigation only)

Import reachability across `lib` and `test` (self-references excluded):

| File | refs in lib | refs in test | Verdict |
|---|---|---|---|
| `presentation/components/research_objective_card.dart` | 0 | 0 | **Fully dead** — safest removal candidate |
| `presentation/components/project1_research_stage_panel.dart` | 0 | 3 | **Test-only** — dead in production |
| `presentation/components/research_workflow_panel.dart` | 1 | 1 | Referenced once in lib — verify before removal |
| `presentation/components/stage_four_question_review.dart` | 1 | 1 | Live (Stage 4 review) |
| `application/stage_reason_copy.dart` | 1 | 1 | Live (reason copy) |
| `data/bdj_objective_proposal*.dart`, `m2_workflow_panel.dart`, `stage_four_five_api.dart`, etc. | ≥1 | — | Live |

Removal deferred (`Removal of historical frontend BDJ components`). Prefer removing `research_objective_card.dart` first, then `project1_research_stage_panel.dart` together with its three tests.

---

## 7. Verified inaccurate source comments (authorised — none found)

A candidate was `objective_resolution.py:24`, which cites `questionnaire_readiness` as one of three modules applying its own stage rule. Verification: `src/sitewise/project1/questionnaire_readiness.py` **exists** and is imported by `api/v1/project1_stage5_composed.py:58` and `services/assessment_progress.py:1387`. The reference is correct.

No inaccurate comment was verified in the retirement-scoped files. No comment was edited. Rationale: "correct verified inaccurate comments" authorises only verified fixes; changing a correct comment would itself introduce an inaccuracy.

---

## 8. Deferred work (not executed under this checkpoint)

| Deferred item | Preconditions / rationale |
|---|---|
| Remove M2 V1/V2 executable implementations | Audit stored `bdj_results` rule codes first; V2 rules still registry-reachable |
| Remove historical frontend BDJ components | Start with `research_objective_card.dart` (0/0) |
| Objective resolution service refactoring | `_OBJECTIVES_SQL` still live at `assessment_progress:769`; shared with report readers |
| Stage 3 completion consolidation | Preserve `RestoredV3Review` vs `stage3_completion` branch |
| Shared backend dependency restructuring | Touches `confirmed_question_pool` pool-build caching (see §2) |
| Question-generation module renaming | Cross-cutting; no functional gain |
| Database table removal / schema consolidation | Explicitly prohibited here |

---

## 9. Regression risk register

| Change (when resumed) | Risk | Required guard |
|---|---|---|
| Cache pool build (perf) | Medium — savepoint/transaction semantics | Re-run readiness tests; compare `evidence` byte-for-byte on the fixture assessment |
| Remove V1 candidate rules | Low — production-dead | Confirm zero `src/` importers; keep or retire the two test modules |
| Remove V2 rules | High — historical BDJ codes | Query `m2_bdj_*` for distinct rule codes before deletion |
| Consolidate `_OBJECTIVES_SQL` | Medium — objective counts | Assert identical objective sets on `1ec3e873` (rev 35) fixture |
| Remove frontend BDJ components | Low | `dart analyze` + full widget test pass |

---

## 10. Resumable checklist

1. [x] Stage 2 loading UI duplicate-action correction (working tree).
2. [x] Stage 2 performance root cause measured and documented (§2).
3. [x] `objective_resolution.py` dependency audit (§3).
4. [x] Stage 3 completion path audit (§4).
5. [x] M2 V1/V2 inventory and reachability (§5).
6. [x] Frontend BDJ unused-component inventory (§6).
7. [x] Comment accuracy scan — no verified inaccuracies (§7).
8. [ ] Fix 3 stale `stage2_single_action_test.dart` expectations (pre-existing at HEAD).
9. [ ] Implement pool-build caching (§2.3) after submission-critical freeze lifts.
10. [ ] Execute deferred removals in the order of §8/§9 once functional baseline is verified.

---

## 11. Confirmations

- No executable functionality removed; no database object modified.
- Restored V3, BCB, question generation, Adaptive Routing LLM, EGD-CS, questionnaire publication, Explanation Engine and report generation untouched.
- No cloud execution; no persisted answers, measurements, prompt, validator or report artifact changed.
- All findings carry `file:line` evidence above.

`LEGACY_RETIREMENT_IMPLEMENTATION_DEFERRED_PENDING_FUNCTIONAL_BASELINE`