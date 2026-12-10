# CP-R06 — F07 measurement-inventory verification

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Finding:** F07 (incomplete measurement readiness)
**Status:** PASS — per-slot states derived from verified identity, not from row existence.

---

## 1. What F07 was

`report_eligibility()` read the *newest* snapshot and treated it as though it spoke for the
whole release. A campaign with eleven released questions and one snapshot for one of them
therefore read as prepared. The first correction (`_measurement_inventory()`) replaced that
single-snapshot predicate with a release-level count — but it still only answered "does a
snapshot row exist for this slot", which is not the same question as "is this slot measured
for *this* release".

## 2. What was incomplete

The inventory joined `cq_question_assignments` to `ee01_measurement_snapshots` on **`slot_id`
alone**. It did not check that the snapshot:

- belongs to the same **release**;
- carries the **question version the release ships**;
- has an **integrity fingerprint** (`fingerprint`, `source_hash`);
- records a **usable status** rather than a held, failed or unshown outcome.

A row for the same slot id from a different release, or a version the release no longer ships,
would have been counted as this release's evidence — exactly the "combine incompatible
snapshots into a falsely completed inventory" the specification prohibits. And a snapshot whose
measurement **failed** counted as measured.

## 3. What is implemented

`_measurement_inventory()` now:

- joins on the released assignment and selects the snapshot's **own** `release_id`,
  `question_version`, `fingerprint` and `source_hash` alongside the release's version;
- verifies identity (`snapshot_version == released_version`) and integrity (both digests are
  64-hex) **before** accepting a row;
- assigns each released slot exactly one state from a fixed nine-value vocabulary, by
  `_slot_state()`, in this order:

| Order | State | Condition |
|---|---|---|
| 1 | `UNMEASURED` | no snapshot for the slot |
| 2 | `OUTDATED` | snapshot version ≠ released version |
| 3 | `MEASUREMENT_FAILED` | fingerprint or source hash is not 64-hex |
| 4 | `NOT_SHOWN` / `NOT_ESTIMABLE` / `WITHHELD` / `MEASUREMENT_FAILED` | snapshot status maps to a held or terminal outcome |
| 5 | `REPORT_ADMITTED` | metadata records `report_admission_granted = true` |
| 6 | `VERIFIED` | `authority == AUTHORITY_VERIFIED` |
| 7 | `MEASURED` | otherwise (a usable funnel, no verification) |

- returns, in addition to the retained `released_questions` / `inventoried_questions` /
  `unmeasured_questions` / `complete`, the new `by_state`, `outdated_questions`,
  `drawable_questions`, `report_admitted_questions`, `states`, and per-slot
  `state_reason` / `identity_matches_release` / `integrity_ok`.

`inventoried_questions` keeps its old meaning (the slot has an outcome at all), so no existing
consumer silently changes. `complete` now requires **every** released question to have an
explicit outcome, so `UNMEASURED` and `OUTDATED` both defeat it. A `NOT_SHOWN` slot counts as
inventoried but is not drawable — an adaptive questionnaire may legitimately show nothing, and
"inventoried" must not be read as "drawable".

## 4. Live verification (read-only)

Against the reference cohort (`a8cf9ac8…` / release `d90251ff…`):

```
released 11 · inventoried 1 · complete False · drawable 0 · authorized 0
by_state {"NOT_SHOWN": 1, "UNMEASURED": 10}
outdated []
v7:b528e4c7-…  NOT_SHOWN  SNAPSHOT_STATUS_NOT_SHOWN
               identity_matches_release True · integrity_ok True
```

The single snapshot is `NOT_SHOWN` and its identity and integrity both verify, so it is a
genuine "the measurement ran and the routing showed the question to nobody" outcome — not a
stale row counted by mistake. Ten released questions remain `UNMEASURED`, so the release is
correctly not complete.

## 5. Release-level readiness is not re-checked elsewhere on one snapshot

`report_eligibility()` reads the release-level inventory (`inventory['authorized_questions']`,
`inventory['inventoried_questions']`) and no longer consults a single arbitrary snapshot for
the completeness or authority verdict. The metadata and readback reads that remain are
**provenance only** (`explanation_readback_status`) and are not the basis of any verdict, as
recorded in `08_…md` §4 of the eligibility service.

## 6. Tests

`tests/test_release_derived_diagnostics.py` grew from 11 to 19 tests. The inventory fake was
extended to mirror the new projection (it is a fake of the query, not of the behaviour), and
new tests pin:

- a stale question version is `OUTDATED`, not measured, and does not make the release complete;
- a missing integrity digest is `MEASUREMENT_FAILED`, and is not drawable;
- `NOT_SHOWN` and `NOT_ESTIMABLE` are explicit outcomes with zero drawable questions;
- `WITHHELD` is explicit and never drawable;
- `AUTHORITY_MEASUREMENT_AUTHORIZED` → `MEASURED` (not authorized), `AUTHORITY_VERIFIED` →
  `VERIFIED` and authorized;
- a recorded report admission yields `REPORT_ADMITTED`;
- the inventory SQL carries the `WHERE release_id = :rid` predicate, so the join cannot fall
  back to `slot_id` alone.

```
pytest tests/test_release_derived_diagnostics.py tests/test_cq_collection_progress.py \
       tests/test_report_access_levels.py -q
→ 28 passed, exit 0

pytest <13 report-adjacent modules> -q
→ 164 passed, exit 0
```

## 7. Files changed

| File | Change |
|---|---|
| `src/sitewise/services/cq_collection_state_service.py` | Nine-state vocabulary; `_slot_state()`; `_is_hex64()`; `_measurement_inventory()` binds identity + integrity and returns `by_state` / `outdated_questions` / `drawable_questions` / `report_admitted_questions` |
| `tests/test_release_derived_diagnostics.py` | Fake mirrors the new projection; 8 new state tests |

## 8. Remaining limitation

`REPORT_ADMITTED` is derived from a `report_admission_granted` flag in snapshot metadata. A10
claim admission is per-claim rather than per-slot, so a slot in `VERIFIED` is exactly what the
measurement supports; the report-admitted state appears only once an admission is recorded
against the snapshot. No fabricated admission is inferred.
