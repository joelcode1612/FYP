# CP-R09 — Measurement reconciliation, chart admission and explanation

**Date:** 2026-12-10 (+08:00)
**Verdict:** **PASS** for the offline core (measurement reconciliation, chart
admission discipline, explanation provenance). The **live** per-question
reconciliation over a fresh campaign is **BLOCKED** with CP-R08.
**Rows written:** none. **Provider requests:** none.

---

## 1. What CP-R09 covers

1. **Per-question measurement reconciliation** — the EE-01 funnel
   (Q/S/A/V), per-question denominator, and substantive-vs-valid handling.
2. **Chart admission discipline** — ``chart_spec.from_ee01`` must refuse, never
   repair, a malformed or non-synthetic snapshot.
3. **Explanation verification** — deterministic registry prose bound to the
   chart's own counts; a **mocked provider** must never be required for a held
   line.

The offline core is verified against the one complete EE-01-shaped synthetic
fixture in the repository, `sitewise/project1/q01_synthetic_preview.py` (a 40-
respondent frozen fixture — no database, no provider, no fielded data). New test
module: `backend/tests/test_report_measurement_reconciliation.py` (**34 tests**).

---

## 2. Per-question measurement reconciliation

| Fact | Value | Reading |
|---|---|---|
| Funnel Q / S / A / V | 44 / 41 / 40 / 40 | `0 ≤ V ≤ A ≤ S ≤ Q` holds |
| Respondents | 40 | 34 substantive + 6 exclusive-terminal-only |
| Affiliation selections | 53 | overlaps over 34 respondents (19 overlap selections) |
| Exclusive selections | 6 | RARELY 3, NEVER 2, NOT_SURE 1 — counted separately |
| Cell denominator | every cell `v == V` | EE-01 stores one denominator **per item** |

Verified properties:

- **Counts are derived, not declared.** `aggregate_counts()` re-derives the
  cells from the raw records and raises `SYNTHETIC_PREVIEW_COUNT_DRIFT` if an
  edited record would change the chart.
- **The denominator is the item's own `V`.** No cell carries a private
  denominator; a per-cell figure is a different fault (`CHART_CELL_DENOMINATOR_MISMATCH`).
- **Exclusive terminals never enter an affiliation count.** The six
  exclusive-only respondents sit inside `V` (they gave a valid answer) but are
  excluded from the affiliation total, which is exactly the declared
  denominator decision recorded in the fixture's module docstring.
- **Substantive vs valid is distinguished.** `V` counts valid answers (40);
  substantive respondents are 34. The two are never conflated.

---

## 3. Chart admission discipline

`chart_spec.from_ee01` was exercised against the valid preview as a baseline and
then mutated. Every path **refuses** rather than repairing, and the preview chart
this tool emits stays `HELD`:

| Refusal code | Trigger |
|---|---|
| `CHART_SNAPSHOT_VERSION_MISMATCH` | snapshot contract version changed |
| `CHART_READBACK_VERSION_MISMATCH` | readback contract version changed |
| `CHART_OVERRIDE_CANNOT_AUTHORIZE` | `render_state_override='RENDERABLE'` |
| `CHART_OVERRIDE_UNKNOWN` | unknown override state |
| `CHART_READBACK_CONTEXT_MISSING` | empty readback context |
| `CHART_READBACK_STALE_SNAPSHOT` | context names another snapshot |
| `CHART_READBACK_FINGERPRINT_MISMATCH` | context fingerprint differs |
| `CHART_READBACK_INTEGRITY_INVALID` | `context_hash` does not match the context |
| `CHART_MEASUREMENT_AUTHORITY_UNVERIFIED` | scope `PRODUCTION` (no proof) or not `ISOLATED_TEST` |
| `CHART_SYNTHETIC_ORIGIN_MISSING` | `metadata_json.origin != SYNTHETIC_TEST` |
| `CHART_COUNTS_NEGATIVE` | any funnel count < 0 |
| `CHART_STATUS_UNKNOWN` | status outside the render vocabulary |
| `CHART_QUESTION_CODES_MISSING` | question declares no codes |
| `CHART_CELLS_MISSING` | snapshot carries no cells |
| `CHART_UNKNOWN_CELL_CODE` | a cell code is not a question code |
| `CHART_CELL_DENOMINATOR_MISMATCH` | a cell's `v` differs from the item `V` |
| `PER_FEATURE_SLOT_UNSUPPORTED` | `ordinal_matrix` (no per-feature rule/scale) |
| `CHART_RESPONSE_KIND_UNSUPPORTED` | unknown question type |
| `CHART_REPORT_SECTION_MISSING` | question declares no report section |
| `CHART_LIMITATION_MISSING` | no limitation text available |
| `CHART_ADMISSION_AUTHORITY_UNEXPECTED` | readback context authority is not `AUTHORITY_UNVERIFIED` |

Two load-bearing properties confirmed:

- **The readback hash binds the evidence context.** Changing the context without
  rehashing refuses at `CHART_READBACK_INTEGRITY_INVALID`; rehashing the
  *upgraded* context then refuses at `CHART_ADMISSION_AUTHORITY_UNEXPECTED`, so an
  authority can never be introduced by editing a dict.
- **The preview is a presentation state, never an authorised line.**
  `SYNTHETIC_PREVIEW_ONLY` shows counts but the admission block stays `HELD`
  with `real_reportable == False`; building without an explicit
  `allow_synthetic=True` opt-in refuses.

---

## 4. Explanation verification

Two layers:

1. **Deterministic provenance (this module).** The preview narrative's
   `narrative_basis` is `REGISTRY_VALID_TEMPLATE_FILLED_WITH_VERIFIED_SYNTHETIC_COUNTS`,
   its `claim_scope` is `SYNTHETIC_PREVIEW_ONLY_NOT_A_REPORT_FINDING`, its
   sentence counts equal the snapshot counts, and `affiliation_total +
   exclusive_total == Σ counts`. A structural guard asserts the preview module
   exposes **no** provider/dispatch/model seam (`inspect.signature` over the three
   builders, plus a source scan for `ModelRunner` / `configured_runner` /
   `provider.complete` / `TokenHarbor`).
2. **Governed mocked-provider behaviour** is covered by the existing
   `tests/api/test_ee01_explanation.py` (unchanged, still green): a mocked
   `candidate_source` that is absent, malformed, or invents a number falls back
   to the deterministic template (`REJECTED_FELL_BACK`) and never emits partial
   prose; a valid model candidate is kept and marked `LLM`; and there is no
   dispatch path from the HTTP surface to the explanation prompt. This is the
   "mocked Explanation LLM" the session was authorised to use — **no paid LLM
   dispatch was performed**.

---

## 5. Commands and results

```
SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest \
  tests/test_report_measurement_reconciliation.py -q
→ 34 passed, 2 warnings (isolation override + Starlette deprecation), exit 0

SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest \
  tests/test_report_measurement_reconciliation.py tests/api/test_ee01_explanation.py \
  tests/project1/test_transition_execution.py tests/project1/test_egd_ready_set.py \
  tests/test_report_inventory_provenance.py tests/test_a10_gate_taxonomy.py \
  tests/test_report_access_levels.py tests/test_release_derived_diagnostics.py -q
→ 223 passed, 2 warnings, exit 0
```

---

## 6. What remains (BLOCKED with CP-R08)

The **live** per-question reconciliation — reading a fresh campaign's genuine
snapshot and reconciling Q/S/A/V per released question — cannot run: the
operator DSN config, the 60-account CSV and the `project1_pg18_migrated_tests@5544`
cluster are all absent (see `13_CP_R08_PARAMETERISATION_AND_BLOCKED_EXECUTION.md` §3).
This checkpoint therefore verifies the reconciliation **mechanics** against a
complete synthetic fixture and reports the live half as **BLOCKED**, not PASS.
No count here is claimed to be a fielded measurement.

---

## 7. Constraints a resuming agent must not break

- A chart cell's denominator is the item's own `V`; never a per-cell figure.
- Counts are derived from records; a declared count that disagrees with the
  records must raise, not be trusted.
- Exclusive terminals are counted separately and never folded into a
  substantive/affiliation total.
- `from_ee01` refuses; it never repairs. A missing denominator, a version
  mismatch, a stale readback, an upgraded authority or a non-synthetic scope is
  never worked around into a presentable chart.
- A synthetic preview is a presentation state, not an admission. It can never
  produce `RENDERABLE`, and it can never coexist with `real_reportable`.
- The preview explanation is registry prose filled with verified counts — never
  model output — and the preview module must expose no provider seam.
