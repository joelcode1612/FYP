# CP-R07 — Adaptive patterns P01–P05 (F10, fixture verification)

**Date:** 2026-12-10 (+08:00)
**Scope:** verify the five adaptive execution patterns through the existing
transition-engine fixtures, and persist the observed outcome of every scenario.
**Verdict:** **PASS** (all five patterns, 11 scenarios, through existing fixtures)

No database row was written, no provider request was dispatched, and no
production source file was changed. The authority objects used carry the
non-scientific receipt `UNIT-TEST-ONLY-NOT-SCIENTIFIC-ADOPTION` and scope
`INTERNAL_TEST_ONLY`.

---

## 1. What the five patterns are

The five patterns are an **execution invariant of EGD-CS**, not an AR output.
They are expressed by the pure transition engine
`sitewise/project1/routing_design_engine.py` and consumed at runtime by
`CustomerQuestionnaireService._transition_route` / `execute_release_transitions`.

| Pattern | Name | Engine mechanism |
|---|---|---|
| P01 | Screen-out | `AuthorizedTerminalPolicy(kind='SCREEN_OUT')` terminal, restricted to `RESPONDENT_QUALIFICATION`-mapped questions |
| P02 | Conditional branching | `QuestionTransition.conditions` (`EQ` / `CONTAINS`) selecting the next node |
| P03 | Question skipping | `TransitionQuestion.applicability` → `_ready_condition_state()` returns `INAPPLICABLE` → trace state `SKIP_NOT_APPLICABLE`, no answer event |
| P04 | Early completion | `AuthorizedTerminalPolicy(kind='EARLY_COMPLETE')` gated by the ready-set `evidence_completion_policy_id` |
| P05 | Normal completion | the single `NORMAL_COMPLETE` terminal required by `validate_transition_design` |

The AR prompt/validator contract emits **question-level dispositions only** and
has no field for a terminal policy; screen-out and early completion are prepared
and adopted through EGD-CS. Any claim that the cloud model "produced" a terminal
policy would be false.

---

## 2. Fixtures used (existing, unchanged)

| Fixture | File | Coverage |
|---|---|---|
| AR_CP073 unit fixtures | `tests/project1/test_transition_execution.py` | T01–T22: unconditional/conditional transition, earlier-answer dependency, multiselect follow-ups, SKIP_NOT_APPLICABLE, screen-out authorization, early stop, premature-completion refusal, normal completion, replay identity, and the full refusal vocabulary |
| EGD ready-set fixtures | `tests/project1/test_egd_ready_set.py` | OR01–OR16: distinct-mandatory vs negative answer, equivalence authority, blocked high-priority work, permutation-stable ordering, inapplicable skip, non-response handling, sufficiency/terminal authority, 11-item normal completion, qualification-vs-negative-interest |

Neither module imports the shared DB conftest at runtime (they are pure); the
session-scoped isolation fixture still runs, so both were executed with
`SITEWISE_TEST_ISOLATION=off` (acknowledged smoke override) exactly as the
AR_CP073 docstring directs. **No row was written.**

```
SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest \
  tests/project1/test_transition_execution.py \
  tests/project1/test_egd_ready_set.py -q
→ 65 passed, 2 warnings (the isolation override warning + a Starlette deprecation), exit 0
```

---

## 3. Per-pattern evidence (persisted)

`tools/verify_adaptive_patterns.py` replays each pattern through
`execute_test_transitions` and writes `adaptive_pattern_evidence.json`
(contract `sitewise-adaptive-pattern-evidence/1`). Observed outcomes:

### P01 — Screen-out — PASS (3/3)

| Scenario | Expected | Observed |
|---|---|---|
| Authorized screen-out on a qualification answer (`a = INELIGIBLE`, policy condition `a EQ INELIGIBLE`) | `SCREEN_OUT` | `SCREEN_OUT`, `next_question_id = None` |
| Negative business interest on the same screen terminal (`a = NO`) | refused `AR_TERMINATION_UNAUTHORIZED` | refused `AR_TERMINATION_UNAUTHORIZED` |
| Screen-out with no adopted stopping policy (`a = INELIGIBLE`, no policy) | refused `AR_TERMINATION_UNAUTHORIZED` | refused `AR_TERMINATION_UNAUTHORIZED` |

A negative-interest answer can never act as screen authority, and an
unauthorized screen terminal never completes.

### P02 — Conditional branching — PASS (2/2)

| Scenario | Expected | Observed |
|---|---|---|
| `a = YES` with a dependent question `b` | route to `b` | `next_question_id = b` (status `AWAITING_ANSWER`) |
| `a = NO` (other branch) | complete | `NORMAL_COMPLETE` |

### P03 — Question skipping — PASS (2/2)

| Scenario | Expected | Observed |
|---|---|---|
| `b` inapplicable when `a = NO` | `b` → `SKIP_NOT_APPLICABLE`, complete normally | trace `b = SKIP_NOT_APPLICABLE`, `NORMAL_COMPLETE` |
| Routed-out prerequisite chain (`b`,`c` both depend on the `a` chain) | both `b` and `c` skipped, only `a` `RESOLVED` | skipped `[b, c]`, resolved `[a]` |

An inapplicable question is **skipped, not recorded as a negative answer**
(`routing_exclusion_is_negative_response = false`).

### P04 — Early completion — PASS (2/2)

| Scenario | Expected | Observed |
|---|---|---|
| Authorized early completion on the adopted stop condition (`a = STOP`) | `EARLY_COMPLETE` | `EARLY_COMPLETE` |
| Early policy over an outstanding mandatory measurement | refused `AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED` | refused `AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED` |

### P05 — Normal completion — PASS (2/2)

| Scenario | Expected | Observed |
|---|---|---|
| Every required question answered | `NORMAL_COMPLETE`, no unresolved mandatory | `NORMAL_COMPLETE`, `unresolved_mandatory = []` |
| Jump past a mandatory measurement | refused `AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED` | refused `AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED` |

---

## 4. Relationship to the 2026-12-08 questionnaire evaluation

The earlier evaluation (`reports/cp_report05_20261205/ADAPTIVE_PATTERN_EVALUATION_20261208.md`)
asked a **different question**: whether P01–P05 are *applicable to a specific
real questionnaire* (EP-02341), and correctly concluded that P02/P03/P04 were
not applicable there because that pool genuinely contains only independent
questions — forcing them would fabricate a dependency.

CP-R07 asks whether the five **patterns themselves are implemented and behave
correctly**. They are, and this checkpoint proves it at the fixture level for
all five. The two findings are consistent:

- P05 is exercised by the real production session (`28d168c1…`, `NORMAL_COMPLETE`).
- P02/P03/P04 are correctly *not* claimed for EP-02341, but the mechanics they
  would use are verified here on synthetic designs.

---

## 5. F10 status

**F10 = PARTIALLY_VERIFIED.** The five adaptive **patterns P01–P05** are now
verified through the existing fixtures (this checkpoint). What remains under F10
is the **live EE-01 replay over a fresh campaign** (the transition trace recorded
against a real release), which depends on CP-R08's parameterised campaign and is
carried by CP-R09. The fixture-level mechanics are no longer an open risk.

---

## 6. Constraints a resuming agent must not break

- The AR LLM never emits a terminal policy; a "cloud-generated screen-out" claim
  is false by contract.
- A negative-interest answer must never authorize a screen-out
  (`AR_TERMINATION_UNAUTHORIZED`).
- An inapplicable question is skipped, never recorded as a negative answer.
- Early completion must never override an unresolved mandatory measurement
  (`AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED`).
- The fixture authority is `INTERNAL_TEST_ONLY` with a non-scientific receipt —
  it is a mechanics proof, never adoption of the actual instrument.
