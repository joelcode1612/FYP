# CP-R03 — F01 report mapping and the remaining asserted admission holds

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Verdict:** `PARTIALLY_VERIFIED`
**Recorded:** 2026-12-10 06:45 (+08:00)

F01 is corrected: report mapping is derived from the adopted objective contract
instead of requiring an event only the retired Stage 5 form could produce. Four
asserted `HELD` blocks are classified, and the one that was a genuine defect is
corrected. A10 claim admission is **not** resolved and is documented as owner
decisions, not as engineering work.

## 1. F01 — the gate and why it blocked

`cq_production_authority.require_report_mapping()` called `current(..., scope='REPORT_MAPPING')`,
which raises `CQ_REPORT_MAPPING_AUTHORIZATION_REQUIRED` when no such event exists.
The only producer of that event was `record(..., scope='REPORT_MAPPING')`, reachable
from the Stage 5 authority endpoint whose UI section is unmounted (F04). Every
production chart request therefore failed before a chart could be built.

## 2. The correction

`derived_report_mapping(release, question_id, question_version)` derives the
section from two records that already exist:

| Input | Source |
|---|---|
| the question's objective | `cq_manifest_releases.manifest_json.questions[].objective_id` |
| the objective's report section | `project1/objective_registry.py` — versioned `P1-OBJECTIVE-REGISTRY-1.0` |

`require_report_mapping()` now prefers an explicit `REPORT_MAPPING` event when one
exists and falls back to the derivation only on `*_AUTHORIZATION_REQUIRED`. A
non-authorisation refusal is still raised, so a broken release is not silently
mapped.

### 2.1 Identifier vocabulary mismatch found

The live release writes `O01`–`O06`; `objective_registry` keys `O1`–`O6`. Every
lookup missed. `objective_registry_key()` normalises the padded form rather than
maintaining a second copy of the mapping under a second spelling.

Live result on release `d90251ff…`:

| Questions | Objective | Derived section |
|---|---|---|
| 4 | `O01` | `R03` |
| 2 | `O05` | `R07` |
| 5 | `O04`, `O06` | refused `CQ_REPORT_MAPPING_NOT_ESTABLISHED` |

**6 of 11 questions map; 5 refuse.** The refusal is the contract's own position:
`objective_registry` declares O4 and O6 with `report_section=None` and an explicit
`mapping_blocker` rather than inventing an R-number. That is a *section-level*
limitation, which is exactly what CP-R03 §5.1 asks for — it no longer blocks the
other six questions or the report as a whole.

## 3. The four asserted `HELD` blocks, classified

| Location | Block | Classification |
|---|---|---|
| `customer_questionnaire.py:958` | `chart-preview/1` envelope, `synthetic: True` | **Legitimate** — a synthetic preview is not reportable by definition |
| `:1366` | per-row default before evidence is read | **Legitimate** — fail-closed default, overwritten by `measured['admission']` |
| `:1585` | dynamic-row default before evidence is read | **Legitimate** — same, overwritten at `dynamic.update(admission=measured['admission'])` |
| `:1726` | question-charts **envelope**, unconditional | **Defect — corrected** |

### 3.1 The envelope

The envelope asserted `HELD` regardless of its rows, so an admitted row could
never be visible at the section level. It now summarises the rows it contains:
`ADMITTED` when every row is admitted, `PARTIAL` when some are, `HELD` when none
are, and `NO_RELEASED_QUESTION_ADMITTED` when there are no rows at all.

The current value is still `HELD`, because A10 holds every claim — but it is now
*derived*. `PARTIAL` is a new value and cannot occur until a claim is admitted.

## 4. What A10 still requires, and from whom

Nothing in this checkpoint changes A10. The inventory from CP-R01 stands:

| Decision | Owner | Proposed resolution | Consequence of not deciding |
|---|---|---|---|
| D-01 claim register | owner | Adopt `PROPOSED_CLAIMS` per section with a dated reference, or restrict the report to descriptive counts | every claim stays `A10_CLAIM_NOT_REGISTERED` |
| D-02 suppression floor | owner | State a minimum cell size; `evaluate_suppression` already enforces ≥2 plus three structural controls | every claim stays `A10_SUPPRESSION_FLOOR_NOT_APPROVED` |
| D-03 reportable sections | owner | Adopt the subset the report publishes | zero sections `REPORTABLE_WITH_VALID_EVIDENCE` |
| D-05..D-20 gates | owner | Retire the 5 undefined ids; close the 15 with a decision reference | 0 of 24 gates closed |

These are claim-level. The descriptive report is no longer gated on them: CP-R02
moved report access onto measurement authority, and this checkpoint made chart
preparation automatic.

## 5. Tests

```
pytest tests/test_report_mapping_derivation.py -q          → 13 passed
pytest <12 report-adjacent modules> -q                     → 157 passed, exit 0
```

`tests/test_report_mapping_derivation.py` pins:

- the objective contract supplies the section, including the padded vocabulary;
- O4/O6 are refused rather than assigned an invented section;
- an explicit owner mapping wins over the derivation;
- a non-authorisation refusal is not swallowed by the fallback.

## 6. Rollback

```
git checkout -- backend/src/sitewise/services/cq_production_authority.py
git checkout -- backend/src/sitewise/api/v1/customer_questionnaire.py
rm backend/tests/test_report_mapping_derivation.py
```

No database write. No `REPORT_MAPPING` event was created, so historical
`policy_hash` values are untouched.
