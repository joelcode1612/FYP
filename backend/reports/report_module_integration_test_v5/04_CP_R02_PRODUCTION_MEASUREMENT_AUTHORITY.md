# CP-R02 — Production measurement authorisation and derived authority

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Verdict:** `PARTIALLY_VERIFIED`
**Recorded:** 2026-12-10 06:15 (+08:00)

F02's core defect is corrected: the measurement's authority is now derived from
its own evidence by one function, and the report's "scientific evidence accepted"
and "findings authorized" requirements read that derivation instead of a constant.
F01 (the report-mapping gate) is **not** corrected here; it moves to CP-R03.

## 1. What was wrong

Three constants described the same snapshot, and all three were fixed strings:

| Location | Constant | Consequence |
|---|---|---|
| `ee01_service.py:186` | `'authority': 'AUTHORITY_UNVERIFIED'` | every snapshot unverified |
| `ee01_service.py:189` | `scientific_gaps: [...]` | one fixed gap list for every case |
| `ee01_measurement_metadata.py:185-186` | `scientific_acceptance: 'NOT_ACCEPTED'`, `report_authorization: 'NOT_AUTHORIZED'` | the projection restated the same verdict |

A correctly authorised production measurement with 55 valid substantive responses
and an empty synthetic replay with zero were therefore described identically.

## 2. The derivation

`derive_authority()` in `ee01_measurement_metadata.py` is a pure function; both
readers call it, so one snapshot cannot be described two ways.

| State | Condition | Reportable |
|---|---|---|
| `AUTHORITY_UNVERIFIED` | content hash mismatch, or no MEASUREMENT authority event | no |
| `AUTHORITY_SYNTHETIC_TEST_ONLY` | synthetic origin or `ISOLATED_TEST` scope | no |
| `AUTHORITY_MEASUREMENT_AUTHORIZED` | production + MEASUREMENT event + integrity, but `V = 0` | no |
| `AUTHORITY_VERIFIED` | as above **and** `V > 0` | yes |

Every promotion requires its own condition; nothing is granted by default. The
two design gaps — `POPULATION_MEMBERSHIP_NOT_VERIFIED` and
`MEASUREMENT_CLAIM_UNAUTHORIZED` — persist on every verified measurement, because
invited respondents are not a probability sample and a descriptive distribution is
not a viability claim. They are reported, not used as a blanket blocker.

The metadata projection does not select `Q/S/A/V` (a deliberate privacy boundary),
so it passes `measurement_status` instead: `NOT_SHOWN` and `NOT_ESTIMABLE` mean
`V = 0`, `WITHHELD_NOT_AUTHORIZED` means `V > 0`. No count crosses that boundary.

## 3. Two constraints discovered during implementation

### 3.1 The readback status is pinned by the schema

```sql
CHECK (status = 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE')
```

`ee01_report_readbacks` can express exactly one status. The hardcode is in the
database, not only in the code. Widening it requires a migration, so the
derivation was designed not to depend on it.

### 3.2 The explanation engine refuses an adopted authority

`ee01_explanation_service.prepare()` raises `EXPLANATION_ADAPTER_UNVERIFIED`, and
`explanation_read_service.read()` raises `EXPLANATION_SOURCE_BINDING_INVALID`, for
any readback context whose `authority` is not `AUTHORITY_UNVERIFIED`. Its own
comment states why: V1.0 has no disclosure gate for an adopted authority.

Writing a verified authority into that context would have broken a working
(subject to its own gates) path. The first implementation did exactly that and was
reverted; the readback context is unchanged.

## 4. The decoupling decision

Report access previously depended on the explanation readback for its
"findings authorized" requirement. That coupling made the report depend on a
subsystem that refuses an adopted authority by design — a structural deadlock.

| Requirement | Before | After |
|---|---|---|
| `scientific_evidence_accepted` | newest snapshot metadata `authority == 'AUTHORITY_VERIFIED'` (never written) | `inventory.authorized_questions > 0` |
| `findings_authorized` | readback status without `WITHHELD` (never written) | same measurement derivation |
| `report_context_present` | readback row exists | unchanged |
| explanation readback | gating report access | provenance only, reported as `explanation_readback_status` |

The separation matches the specification's own distinction: **access to a factual
report** is governed by measurement authority; **authorisation of analytical
claims** remains A10's, per section. No claim admission was granted.

## 5. Before and after, measured

Historical synthetic snapshot (`a8cf9ac8…`, slot `v7:b528e4c7…`):

| Field | Before | After |
|---|---|---|
| `authority` | `AUTHORITY_UNVERIFIED` | `AUTHORITY_SYNTHETIC_TEST_ONLY` |
| `scientific_gaps` | `['A_DEFINITION_UNRESOLVED','REVISION_POLICY_UNVERIFIED','MEASUREMENT_CLAIM_UNAUTHORIZED']` | `['SYNTHETIC_DATA_NOT_REPORTABLE']` |
| `scientific_acceptance` | `NOT_ACCEPTED` (constant) | `NOT_ACCEPTED` (derived: synthetic) |
| `report_authorization` | `NOT_AUTHORIZED` (constant) | `NOT_AUTHORIZED` (derived: synthetic) |

The verdict is unchanged — correctly, because the evidence is synthetic — but it
is now *reached* rather than *asserted*, and the gap names the actual reason.

Eligibility for the same assessment after the change:

```
view_report_available: false
reasons: [COLLECTION_TARGET_NOT_REACHED, MEASUREMENT_NOT_COMPUTED]
```

Previously the reasons also carried `REPORT_CONTEXT_UNAVAILABLE` from the
decoupled readback; it now appears only when the readback is genuinely absent.

## 6. Tests

```
pytest tests/api/test_ee01_explanation.py tests/test_ee01_authority_derivation.py \
       tests/test_release_derived_diagnostics.py tests/test_cq_collection_progress.py \
       tests/test_ee01_consent_version_binding.py -q
→ 63 passed, exit 0
```

New `tests/test_ee01_authority_derivation.py` (9 tests) pins the ladder:

- integrity failure is never promoted;
- synthetic origin and preview scope are test-only even with answers;
- a `PRODUCTION` scope claiming a synthetic origin is resolved *downward*;
- production without a MEASUREMENT event stays unverified;
- authorised but empty is `MEASUREMENT_AUTHORIZED`, not verified;
- authorised with responses is verified and keeps both design gaps;
- the status stands in for counts without exposing them.

`tests/test_explanation_cache.py` reports 5 errors for a pre-existing reason
(`Set explicit project1_test_ disposable database names`), unrelated to this
change and unchanged from before it.

## 7. What this does not fix

| Item | Why not here |
|---|---|
| `require_report_mapping()` demanding a retired-form event (F01) | needs a derivation path, not a constant change — CP-R03 |
| Five asserted `{'status':'HELD','real_reportable':False}` blocks in `customer_questionnaire.py` | same family as #11/#12 in the CP-R00H inventory; they must read the new derivation, which is a separate edit set — CP-R03 |
| A10 claim register, suppression floor, reportable sections (F03) | owner decisions D-01/D-02/D-03 |
| Readback status vocabulary | schema CHECK; requires an approved migration |
| `real_reportable` still derived from scope in `_progress` | display flag, no longer a gate; recorded open |

## 8. Rollback

```
git checkout -- backend/src/sitewise/services/ee01_service.py
git checkout -- backend/src/sitewise/services/ee01_measurement_metadata.py
git checkout -- backend/src/sitewise/services/cq_collection_state_service.py
rm backend/tests/test_ee01_authority_derivation.py
```

No database write was performed. No readback row was inserted or altered, so the
63 existing rows and their hashes are untouched.
