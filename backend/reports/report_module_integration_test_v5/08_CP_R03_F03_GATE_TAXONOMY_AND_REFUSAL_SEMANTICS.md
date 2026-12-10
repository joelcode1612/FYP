# CP-R03 §5.2 — A10 gate classification, corrected references and refusal semantics

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Findings:** F03 (A10 report admission), F02 remainder (asserted holds)
**Status:** PARTIALLY_VERIFIED — implementation complete and verified by test; claim-level
admission still correctly impossible in this checkout (D-01, D-02, D-03 and D-05..D-20 are
owner acts, not code).

---

## 1. The defect underneath "0 sections in REPORTABLE_WITH_VALID_EVIDENCE"

The earlier inventory recorded the symptom: 24 gate identities, 0 gates closed, 0 sections in
`REPORTABLE_WITH_VALID_EVIDENCE`. The cause is not that the owner has not yet decided. It is a
**namespace collision**:

| Vocabulary | Source in the contract | Example values |
|---|---|---|
| Availability state (design ceiling) | `report_availability.<section>.state` | `SPECIFICATION_ONLY`, `RENDERABLE_ADMINISTRATIVE`, `NEVER` |
| Render status (render-time outcome) | `report_render_status.statuses` | `REPORTABLE_WITH_VALID_EVIDENCE`, `NOT_MEASURED`, `WITHHELD_PRIVACY` |

`a10_gates.Section.state` was filled from the **first** and tested against a name from the
**second**:

```python
# before
def reportable_with_valid_evidence(self) -> bool:
    return self.state == 'REPORTABLE_WITH_VALID_EVIDENCE'
```

No `report_availability` value is ever `REPORTABLE_WITH_VALID_EVIDENCE`, so the predicate was
**unsatisfiable for every section the contract defines**. It could never become true, even if
the owner adopted D-03 — because the field it read did not hold render statuses at all.

Consequence: A10's C4 refused *every* section before C5 could run, so the real blocker was never
named, and no operational path existed for an owner act to make a section reportable. That is
the "silent permanent refusal" the specification prohibits.

## 2. Gate classification (all 24 identities)

Classification is carried on the `Gate` record (`category`, `rationale`,
`corrected_reference`) and summed in `counts()['by_category']`.

| Category | Count | Identifiers |
|---|---|---|
| `GENUINE_OWNER_POLICY_DECISION` | 10 | `P-1/SD-03`, `SD-01`, `SD-02`, `SD-05`, `G06`, `M2`, `B-17`, `ROUTING-01`, `ROUTING-02`, `ROUTING-03` |
| `EXTERNAL_INSTITUTIONAL_DEPENDENCY` | 4 | `G04`, `G05`, `OD-08`, `institutional` |
| `ESSENTIAL_PRODUCTION_SAFEGUARD` | 3 | `SD-09`, `SD-11`, `OD-07` |
| `INCORRECT_REFERENCE` | 5 | `G01`, `G03`, `G07`, `G08`, `G10` |
| `CLAIM_SPECIFIC_RESTRICTION` | 1 | `ROUTING-04` |
| `OBSOLETE_DEVELOPMENT_RESTRICTION` | 1 | `P-3` |
| `REDUNDANT_VALIDATION` | 0 | — (vocabulary member; nothing in this contract is redundant) |

Notes:
- `SD-11 minimum publishable cell` is the privacy floor itself. The **control** is an essential
  safeguard; its **value** requires D-02. The category names the control.
- `P-3 demand benchmark for R11` is obsolete because R11 is `NEVER` in `report_availability`,
  so no benchmark can ever unblock a customer section.
- `G04`/`G05`/`OD-08`/`institutional` are external: they require a panel, institution, DPO or
  IRB, not an owner minute.

## 3. Correction of the five undefined / incorrectly referenced identifiers

Nothing was deleted. Each is reported by `admission_defects()` and each remains in the register.

| Id | What it actually is | Corrected reference |
|---|---|---|
| `G01` | The construct family `G01_AREA_ELIGIBILITY` in `construct_registry` — respondent-answered by Q01/Q02 and **measured**, never approved | Recoverable: *"a measurement dependency, not a gate; remove it from `blocking_gates` and record it as a construct dependency."* |
| `G03` | No `approval_gate_matrix` row; referenced by R03/R06 and items 2–4 | `null` — not recoverable from the package; an owner act (D-05..D-20) must supply the mapping |
| `G07` | No matrix row; referenced by R03/R08 and items 0, 1, 11 | `null` |
| `G08` | No matrix row; referenced by R03/R04/R08 and item 0 | `null` |
| `G10` | No matrix row; referenced by R03/R04 and by **no item** | `null` |

`corrected_reference` is left `null` where the intended gate cannot be recovered, rather than
inventing one. The `eight_gate_corrections` block in CUST03 lists only
`P301C-GATE-01..08` with no mapping to the matrix, so the intent genuinely cannot be derived
from the package.

### The load-bearing consequence

| Section | Incorrect references blocking it | **Real** gates blocking it |
|---|---|---|
| R03 | `G03`, `G07`, `G08`, `G10` | `G04`, `G05`, `G06` |
| R04 | `G01`, `G08`, `G10` | `G06` |
| R06 | `G03` | `G04`, `G05` |
| R07 | `G01` | `G06` |
| R08 | `G01`, `G07`, `G08` | **(none)** |

**R08 was blocked exclusively by three identifiers the contract never defines.** It has no real
gate. Before this correction R08 was permanently and silently refused by identifiers that no
owner act could ever close — a genuine unreachable section, not a pending approval.

## 4. Separation of availability from render status

`Section` now carries both vocabularies distinctly:

- `availability_state` — the contract's design ceiling (unchanged value).
- `adopted_report_status` — the render status adopted by decision **D-03**, or `None`.
- `state` — a property returning `adopted_report_status or availability_state` (wire-compatible
  with every existing renderer and with the section contract).
- `reportable_with_valid_evidence` — true **only** when an adopted render status is exactly
  `REPORTABLE_WITH_VALID_EVIDENCE`.
- `admissibility` / `section_admissibility()` — whether the section is a real customer section
  at all, read from the availability vocabulary:

| Availability | Admissibility |
|---|---|
| `NEVER`, `NOT_A_CUSTOMER_SECTION`, `SEPARATE_INPUT_*` | `NOT_A_CUSTOMER_SECTION` |
| `RENDERABLE_ADMINISTRATIVE` | `ADMINISTRATIVE_ONLY` |
| `UNAVAILABLE_MISSING_APPROVED_STIMULUS` | `MISSING_APPROVED_STIMULUS` |
| `SPECIFICATION_ONLY`, `REPORTABLE_WITH_VALID_EVIDENCE` | `EVALUABLE` |

Live: R03/R04/R06/R07/R08 are `EVALUABLE`; R01/R09/R10/R11 are not customer sections; R02/R12
are administrative only.

## 5. The missing production adoption path (D-03)

`a10_registers.py` now loads a third adoption record alongside D-01 and D-02:

```
project1_a10_reportable_sections_path     (config)
project1_a10_reportable_sections_sha256   (config, optional pin)
```

Record format `a10-reportable-sections-adoption/1`, mapped to `{section_id: render_status}`.
Validation refuses, whole-record:

- a section id that is not a canonical R-id in the contract;
- a render status outside `report_render_status.statuses`;
- an empty `sections` list (would satisfy D-03 while declaring nothing);
- a missing act (`adopted_by` / `adopted_at` / `authority_basis` / `evidence_hash`).

An adoption may **approve the contract's own vocabulary**; it cannot introduce a section or
invent a status. `a10_gates.adopted_report_status_map()` reads it, and
`a10_gates.reload_sections()` lets a readiness read observe a record configured after first use.

## 6. Refusal semantics — held vs refused

New refusal code and a testable split (`a10.refusal_status(code)`):

| Code | Status | Meaning |
|---|---|---|
| `A10_GATE_OPEN` | **HELD** | A real gate a dated act can close |
| `A10_GATE_REFERENCE_UNDEFINED` (new) | **REFUSED** | An identifier the contract never defines; no act can close it |
| `A10_SECTION_NOT_REPORTABLE` | HELD | Not a customer section, or D-03 not adopted |
| `A10_SECTION_ADMINISTRATIVE_ONLY` | HELD | Administrative, not a measured finding |

C4 now tests availability; a section that is merely specified-but-gated **passes C4** and is
refused at **C5 with its gate list**, so the blocker is always named. A new C5b refuses when
every real gate is closed but D-03 has not declared the section reportable — which is what
makes D-03 reachable.

## 7. Report document now states the full outstanding set

`report_composition.compose()['admission']['adoption']` gained `reportable_sections_status`,
`reportable_sections` and `incorrect_gate_references`. Live:

```json
{
  "claim_register_status": "NOT_CONFIGURED",
  "suppression_policy_status": "NOT_CONFIGURED",
  "reportable_sections_status": "NOT_CONFIGURED",
  "reportable_sections": [],
  "blocking_decisions": ["D-01", "D-02", "D-03", "D-05..D-22"],
  "incorrect_gate_references": ["G01", "G03", "G07", "G08", "G10"],
  "can_admit_a_measurement": false
}
```

## 8. Test gap closed

Before this change **no test in `backend/tests` exercised the gate register or the A10
evaluator at all** — which is why two structural defects could not fail a test. New module
`tests/test_a10_gate_taxonomy.py` (24 tests) pins: the seven-category vocabulary; the 24/19/5
split; the construct-vs-undefined distinction; corrected-reference recoverability; that no
section is reportable on availability alone; that a D-03 record makes only the named section
reportable; the C5 partition per section; and `HELD` vs `REFUSED`.

## 9. F02 remainder — status of the remaining asserted holds

Reviewed; the survivors are correct, not defects:

| Site | Verdict |
|---|---|
| `customer_questionnaire.py:964` (`chart-preview/1` envelope) | **Retained constant.** The route forces `SYNTHETIC_PREVIEW_ONLY` on every slot, so no slot can be `ADMITTED`. Documented in-line. |
| `customer_questionnaire.py:1372`, `:1601` (per-row defaults) | **Correct default.** A row with no snapshot is genuinely not measured; the default is replaced by `measured['admission']` when a snapshot exists. |
| `customer_questionnaire.py:1671` | **Error path.** `context_aware_explanation` unavailable on a named exception. |
| `customer_questionnaire.py:1736/1746/1750` (envelope) | **Derived** from its own rows (`ADMITTED` / `PARTIAL` / `HELD`), not asserted. |
| `dynamic_cq_publication.py:179`, `:251` | **Correct at publication time.** `report_admission_granted: False` is definitionally true: publication precedes any respondent answer, so no measurement exists to admit. |

## 10. Owner decisions outstanding (not fabricated)

| Decision | Question | Recommendation |
|---|---|---|
| **D-01** | Permissible report claims | Adopt the subset of `PROPOSED_CLAIMS` the panel approves; record via `project1_a10_claim_register_path` |
| **D-02** | Suppression floor | Adopt a floor ≥ 2 (the builder enforces `MINIMUM_FLOOR`); record via `project1_a10_suppression_policy_path` |
| **D-03** | Reportable sections | Declare which of R03–R08 are reportable, with render status `REPORTABLE_WITH_VALID_EVIDENCE`; record via `project1_a10_reportable_sections_path` |
| **D-05..D-20** | Gate closure | Two separate acts: (a) close the *real* gates listed per section; (b) **fix the contract** so `G03`/`G07`/`G08`/`G10` name real gates — otherwise R08, which has no real gate, stays unreachable |

## 11. Commands and results

```
python -m compileall -q src/sitewise/project1/a10_gates.py \
    src/sitewise/project1/a10.py src/sitewise/project1/a10_registers.py
→ compile_ok

pytest tests/test_a10_gate_taxonomy.py -q
→ 24 passed

pytest <13 report-adjacent modules> -q
→ 159 passed, 5 errors
   errors are the pre-existing test_explanation_cache.py disposal guard
   ("Set explicit project1_test_ disposable database names"), unrelated to this change
```

## 12. Modified files

| File | Change |
|---|---|
| `src/sitewise/project1/a10_gates.py` | vocabularies; gate `category`/`rationale`/`corrected_reference`; `_CATEGORY` + `_UNDEFINED_CATEGORY`; `Section.availability_state` + `adopted_report_status`; `admissibility`; `admission_defects()`; `substantive_/defective_gates_for_section()`; `adopted_report_status_map()`; `canonical_section_ids()`; `render_statuses()`; `reload_sections()`; `by_category` in `counts()` |
| `src/sitewise/project1/a10.py` | `refusal_status()`; new `A10_GATE_REFERENCE_UNDEFINED`; C4 reads availability; C5 splits real vs undefined; new C5b D-03 check; docstring |
| `src/sitewise/project1/a10_registers.py` | `load_adopted_reportable_sections()`; `reportable_sections_source()`; D-03 in `admission_readiness()`/`production_evaluator()`; `incorrect_gate_references` |
| `src/sitewise/core/config.py` | `project1_a10_reportable_sections_path` / `_sha256` |
| `src/sitewise/services/report_composition.py` | `admission.adoption` exposes D-03 status, reportable sections and incorrect references |
| `tests/test_a10_adoption_loading.py` | D-03 loader tests; `production_evaluator` now requires D-03 |
| `tests/test_a10_gate_taxonomy.py` | **New.** 24 tests |
| `.gitignore` | allowlist for the new test module |

## 13. Remaining risk

`R08` has **no real gate**; until the contract's `G03`/`G07`/`G08`/`G10` references are corrected
it cannot be admitted by any act. That is now reported as a contract defect
(`A10_GATE_REFERENCE_UNDEFINED`, `REFUSED`) rather than silently held, but the correction itself
is a customer-contract change and is therefore an owner decision, listed under D-05..D-20.
