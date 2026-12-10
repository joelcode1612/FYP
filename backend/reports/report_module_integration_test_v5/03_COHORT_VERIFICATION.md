# Existing 60-account synthetic cohort — verification

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Verdict:** identities `PASS`, evidence sufficiency `FAIL`, reuse decision `BLOCKED`
**Recorded:** 2026-12-10 05:50 (+08:00)
**Tool:** `tools/verify_cohort.py` (read-only, `SELECT` only)
**Raw output:** `cohort_evidence.json`

The reference identifiers were supplied by the owner for this investigation and
are **not** written into any production source file. They live only in the
report tooling under `backend/reports/…`, which is not imported by the application.

## 1. Identity checks

| Check | Expected | Observed | Verdict |
|---|---|---|---|
| M2 assessment exists | `15ad0136…` | present, revision 44, confirmed revision 44 | PASS |
| Marketplace link | `bd70d7c6…` → M2 assessment | link `0ee0cfa6…`, not revoked | PASS |
| Campaign → assessment | `a8cf9ac8…` → `15ad0136…` | matches | PASS |
| Campaign → release | `a8cf9ac8…` → `d90251ff…` | matches | PASS |
| Manifest hash | `f42e19f0…931c` | matches exactly | PASS |
| Released questions | 11 | 11 | PASS |
| Participants | 60 distinct | 60 rows, 60 distinct `respondent_user_id` | PASS |
| Synthetic cases | 60 | 60 | PASS |

Owner of the assessment, campaign and import run: `32ef694a…` (single owner, no
cross-owner contamination).

## 2. Execution evidence

| Fact | Value | Reading |
|---|---|---|
| Sessions | 60, **all `ACTIVE`** | none submitted |
| Submission receipts | **0** | no session completed |
| Effective answers | **11** total across 60 sessions | essentially no answer data |
| Synthetic execution events | 45 | partial operator history |
| Import run mode | `DEVELOPER_PREVIEW` | correct isolation |
| `real_reportable` on the run | `false` | correct isolation |
| Consent semantics | `SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT` | correct for a synthetic run |

## 3. Measurement evidence

| Fact | Value |
|---|---|
| Snapshots for the campaign | **1** |
| Snapshot slot | `v7:b528e4c7-…` (1 of 11 released) |
| Snapshot status | `NOT_SHOWN` |
| Q / S / A / V | 0 / 0 / 0 / 0 |
| Authority | `AUTHORITY_UNVERIFIED` |
| Source units | 60 |
| Category cells | 6 |
| Readback | `REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE` |

This single snapshot is exactly the case CP-R00H §4.2 corrected: it exists, it is
for one slot, it measured nothing, and the previous predicate read its existence
as "the release is measured".

## 4. Is the historical evidence sufficient for report regression?

**No.** Three independent reasons:

1. **No completion.** 60 of 60 sessions are `ACTIVE` and there are zero submission
   receipts. Respondent-count progress and receipt integrity cannot be exercised
   against this data at all.
2. **No substantive answers.** 11 effective answers across 60 sessions cannot
   populate per-question denominators, and cannot distinguish substantive from
   non-substantive, refused or skipped responses.
3. **No measurement coverage.** 1 of 11 released questions has a snapshot, and it
   is `NOT_SHOWN` with `V = 0`.

The historical records remain valuable for **identity, isolation and provenance**
regression — that is what they are used for here — but not for chart, denominator
or admission regression.

## 5. Compatibility with the current Report Module

| Aspect | Compatible? | Note |
|---|---|---|
| Release identity and manifest | yes | hash verifies |
| Question identity (`v7:` slots) | yes | dynamic ids, not `Q01..Q13` |
| Screening item | none declared | the corrected cross-check reports `applies: false` |
| Measurement snapshot shape | yes | columns match the current schema |
| Report admission | no | release is `SYNTHETIC_FIXTURE`; `require_measurement` refuses it as production |
| Session completion | no | nothing submitted |

## 6. Decision

| Option | Decision |
|---|---|
| Reuse historical sessions for report regression | **rejected** — insufficient evidence (§4) |
| Reuse historical identities for isolation regression | **accepted** — used in this checkpoint |
| Create new respondent accounts | **forbidden** by the specification |
| Fresh execution | **required** for chart/denominator/admission regression |

Fresh execution must reuse the same 60 account identities through a new isolated
synthetic campaign and the existing governed execution service. It is **not
executed in this checkpoint**: the measurement-authority defect (CP-R01 §2.1) would
make the resulting report unopenable regardless of the evidence, so executing first
would produce 60 sessions of unusable data.

## 7. Reuse hazard recorded

`tools/prepare_dynamic_synthetic_cohort.py` hardcodes:

```python
OWNER=UUID('32ef694a-…')
ASSESSMENT=UUID('15ad0136-…')
SOURCE=UUID('8597e328-…')          # a *different* release from the reference one
RUN=uuid5(NAMESPACE_URL,'sitewise:20261203:eleven-sixty-owner-authorized')
OUT=Path('var/stage5_ar_20261203/synthetic_sixty_eleven')
```

and asserts `len(selected) == 60`. Run unmodified against a new questionnaire it
would bind the new campaign to the 2026-12-03 assessment, release and run
identity. It must be parameterised before any reuse, as the specification requires.

## 8. What this checkpoint does not claim

- It does not claim the 60 accounts are currently usable; their fixture status was
  not modified and no login was attempted.
- It does not claim the historical sessions are corrupt; they are simply
  incomplete.
- It does not claim a fresh execution has been authorised by this document. The
  session authorization covers the controlled scope; the execution itself is a
  separate, recorded act at CP-R08.
