# CP-R04 — Screening item resolution (F05 final verification)

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Verdict:** `PASS`
**Recorded:** 2026-12-10 06:50 (+08:00)

The initial F05 correction matched question-purpose text. Verification showed that
path can never fire, because the release contract admits only `VALIDATION` and
`EXPLORATION` as purposes. The screening item is now resolved from the adopted
transition design, which is the structured authority the specification asked for.

## 1. Why the first implementation was insufficient

```python
purpose = str(q.get('question_purpose') or '').upper()
if any(tag in purpose for tag in ('SCREEN',)):
```

`dynamic_question_registry` enforces:

```python
_require(purpose in ('VALIDATION','EXPLORATION'), 'PURPOSE_REQUIRED')
```

So no released question can carry a screening purpose. The branch was dead code
that would have reported `applies: false` for a questionnaire that genuinely
screens — a silent misclassification, not a safe default.

## 2. The structured authority

Screening is a routing outcome. The adopted EGD-CS design declares it as a
terminal of kind `SCREEN_OUT`, and the screening item is the question whose
transition routes to that terminal:

```json
"terminals":   [{"terminal_id": "SCREENED", "kind": "SCREEN_OUT"}]
"transitions": [{"source": "v7:…", "destination": "SCREENED"}]
```

`_screening_slot()` now resolves in this order:

| Order | Basis | Meaning |
|---|---|---|
| 1 | `TRANSITION_DESIGN_SCREEN_OUT` | the design declares a `SCREEN_OUT` terminal and a transition into it |
| 2 | `INDEPENDENT_QUALIFICATION_POLICY` | a `SCREEN_OUT` terminal exists with no source question — eligibility is decided before the first item, so no released slot carries it |
| 3 | `RELEASE_SCREEN_OUT_DECLARATION` | an item declares `validation.screen_out` |
| 4 | `LEGACY_FIXED_SLOT` | the release genuinely contains `Q01` |
| 5 | `RELEASE_HAS_NO_SCREENING_ITEM` | none of the above; the comparison does not apply |

Purpose text is no longer consulted at all.

## 3. Verification against the required cases

| Case | Expected | Observed |
|---|---|---|
| No-screening questionnaire | `applies: false`, no `Q01` query | PASS — `RELEASE_HAS_NO_SCREENING_ITEM` |
| Independent questionnaire (screen-out terminal, no source) | `applies: false`, reason `INDEPENDENT_QUALIFICATION_POLICY` | PASS (unit) |
| One declared screening question | slot = that question | PASS (unit) |
| Conditional screening | slot resolved from the transition, not from wording | PASS (unit: source of the transition) |
| Legacy `Q01` compatibility | `LEGACY_FIXED_SLOT` only when `Q01` is present | PASS (unit) |
| Unavailable or invalid routing policy | falls through to "no screening item" rather than guessing | PASS — missing `design` returns `RELEASE_HAS_NO_SCREENING_ITEM` |
| Authoritative counts unchanged | the check never feeds a headline count | PASS — it is a comparison only; `stored_eligible` is reported, not altered |

Live releases, all three campaigns on the reference assessment:

```
reference V7  (None, 'RELEASE_HAS_NO_SCREENING_ITEM')
other V7      (None, 'RELEASE_HAS_NO_SCREENING_ITEM')
third         (None, 'RELEASE_HAS_NO_SCREENING_ITEM')
```

The reference design confirms it: its only terminal is
`{"terminal_id": "POOL_COMPLETE", "kind": "NORMAL_COMPLETE"}`.

## 4. Limit of this verification

Multiple simultaneous screening rules are **not** supported as a set: the function
returns one slot, because `cq_session_controls.eligibility` is a single stored
verdict and the cross-check compares one answer against it. A design with two
independent screen-out sources would report the first deterministically and hide
the second.

That is recorded as a known limitation rather than fixed here: supporting it needs
a per-rule comparison and a decision about what "agrees" means when two rules
disagree, which is a measurement-policy question, not a diagnostic one.

## 5. Tests

`tests/test_release_derived_diagnostics.py` — 11 tests, including:

- `test_transition_design_screen_out_identifies_the_slot`
- `test_purpose_text_alone_never_creates_a_screening_item`
- `test_screen_out_terminal_without_a_source_is_an_independent_policy`
- `test_cross_check_does_not_compare_when_no_screening_item_exists`

Combined report-adjacent run: **157 passed, exit 0**.

## 6. Rollback

```
git checkout -- backend/src/sitewise/services/cq_collection_state_service.py
```

No database write.
