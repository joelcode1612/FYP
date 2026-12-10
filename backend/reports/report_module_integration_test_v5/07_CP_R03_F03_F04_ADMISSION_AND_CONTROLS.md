# CP-R03 — F03 report admission, F04 unmounted controls

**Executed:** 2026-12-10 07:20–08:10 (+08:00)
**Branch:** `merge_jed_branch_2` · **Baseline:** `0457b935`
**Scope:** the A10 admission chain (F03) and the questionnaire controls that live
inside a component the product does not mount (F04).

---

## 1. F03 — A10 report admission

### 1.1 Verdict

**PARTIALLY_VERIFIED.** The *code* gap is closed: the production adoption path
that `AdmissionEvaluator` was missing now exists and is tested. The *admission*
gap is not closed and cannot be closed by code: four owner decisions are
genuinely outstanding, and one of them (D-03) is a precondition for any section
being admissible at all.

### 1.2 Measured state

Live read of `sitewise.project1.a10_gates.counts()`:

| Quantity | Value |
|---|---|
| Distinct gate identities | 24 |
| Gates with an `approval_gate_matrix` row | 19 |
| Identifiers referenced but undefined | 5 |
| — of which a construct id in a gate field | 1 (`G01`) |
| — of which truly undefined | 4 (`G03`, `G07`, `G08`, `G10`) |
| **Gates closed** | **0** |
| Gates with a *closing decision identified* | 15 |
| Gates with no closing decision at all | 9 |

Section states (`report_availability`), all 12:

| Section | State | May carry a measurement |
|---|---|---|
| R01 | `NOT_A_CUSTOMER_SECTION` | no |
| R02 | `RENDERABLE_ADMINISTRATIVE` | no |
| R03 | `SPECIFICATION_ONLY` | no |
| R04 | `SPECIFICATION_ONLY` | no |
| R05 | `UNAVAILABLE_MISSING_APPROVED_STIMULUS` | no |
| R06 | `SPECIFICATION_ONLY` | no |
| R07 | `SPECIFICATION_ONLY` | no |
| R08 | `SPECIFICATION_ONLY` | no |
| R09 | `SEPARATE_INPUT_PUBLISHER` | no |
| R10 | `SEPARATE_INPUT_ENTREPRENEUR_PLAN` | no |
| R11 | `NEVER` | no |
| R12 | `RENDERABLE_ADMINISTRATIVE` | no |

**Zero of twelve sections is `REPORTABLE_WITH_VALID_EVIDENCE`.** This is the
single most important fact in F03: even with a perfect claim register, an
approved floor and every gate closed, `AdmissionEvaluator.admit()` would still
return `A10_SECTION_NOT_REPORTABLE` (C4) before it reached the gate check (C5).
D-03 — "confirm report scope R03–R08" — is therefore not one blocker among
many; it is the blocker that makes the others non-decisive.

### 1.3 What was missing in code, and what was added

`AdmissionEvaluator.__init__` defaults to `AdoptedClaimRegister.empty()` and an
`AdmissionPolicy` whose `floor_value is None`. Both defaults refuse, which is
correct. The defect was that **nothing could ever produce anything else**:
`AdoptedClaimRegister.from_adoption()` was the only path to a non-empty
register, and no module called it outside the synthetic fixture. So the system
could not distinguish these two states, which call for different actions:

| State | Correct response | Previous observable |
|---|---|---|
| No owner act recorded | hold, name the decision | `HELD` |
| Owner act recorded, record unreadable | **operational defect** | `HELD` (identical) |

Added: `backend/src/sitewise/project1/a10_registers.py`.

| Element | Purpose |
|---|---|
| `AdoptionOutcome` | Carries `status`, the decision it answers, the record's digest, the act's attribution/date/basis/evidence hash, and the payload. `usable` / `absent` / `is_defect` keep the three states apart. |
| `load_adopted_claim_register()` | D-01. A record may only **reference** a proposed claim id. Text, section, construct and question come from `PROPOSED_CLAIMS`; the record sets `approved` and the act. A record that names an unknown id is refused **whole** — a partial adoption would make the register look fuller than the owner approved. |
| `load_admission_policy()` | D-02. `floor_value: null` loads as `NOT_ADOPTED` (a floor nobody set is not a floor); `< 2` loads as `RECORD_INVALID` (a policy that cannot protect one person is not a valid approval). |
| `admission_readiness()` | Both outcomes plus the section and gate state, and `blocking_decisions` naming `D-01`, `D-02`, `D-03`, `D-05..D-22` as applicable. `can_admit` is computed from the whole chain, never from the two records alone. |
| `production_evaluator()` | Returns `(None, readiness)` unless both records are adopted, so a caller cannot obtain a `PRODUCTION` evaluator that silently runs on the defaults. |

Two configuration fields were declared in `core/config.py`
(`project1_a10_claim_register_path` / `_sha256` and
`project1_a10_suppression_policy_path` / `_sha256`). **No table, column or
migration was added.** The pin is optional; when set, a record whose bytes
differ is refused as `HASH_MISMATCH`, because a policy edited after adoption is
not the policy that was adopted.

Live state of this checkout:

```
claim_register  : NOT_CONFIGURED  NO_ADOPTION_SOURCE_CONFIGURED:D-01
suppression_policy: NOT_CONFIGURED  NO_ADOPTION_SOURCE_CONFIGURED:D-02
reportable_sections: []
gates_closed    : 0
blocking_decisions: [D-01, D-02, D-03, D-05..D-22]
can_admit       : false
defects         : []
```

`defects: []` is the point. Nothing is broken; the decisions have not been
taken. If a record is later published and cannot be read, this list stops being
empty and the reason is specific.

### 1.4 Where the answer is now visible

`services/report_composition.compose()` gained an `adoption` parameter
(defaulted from `admission_readiness()`) and the composed document's
`admission` block now carries:

```json
"adoption": {
  "claim_register_status": "NOT_CONFIGURED",
  "claim_register_reason": "NO_ADOPTION_SOURCE_CONFIGURED:D-01",
  "suppression_policy_status": "NOT_CONFIGURED",
  "suppression_policy_reason": "NO_ADOPTION_SOURCE_CONFIGURED:D-02",
  "blocking_decisions": ["D-01","D-02","D-03","D-05..D-22"],
  "can_admit_a_measurement": false,
  "defect_count": 0
}
```

Previously the document could only say *"no A10 admission decision is adopted
for any measurement"* — a sentence that is equally true of a working system and
of a broken loader. `report_release_authorized` stays `False`: releasing the
whole report is a separate act from admitting one measurement, and the two must
not be conflated.

### 1.5 The five undefined identifiers

`G03`, `G07`, `G08`, `G10` appear in `report_availability.*.blocking_gates` and
`items[].gate_dependencies` but have **no row** in `approval_gate_matrix`: no
owner, no status, no closing decision. They block R03, R04, R06, R07 and R08 —
every substantive section. `G01` is a different defect: it is
`G01_AREA_ELIGIBILITY` in `construct_registry`, a construct that is *measured*
rather than approved, appearing in a field where a gate identifier is expected.

Neither defect can be repaired here. Removing the four identifiers from the
contract would silently unblock five sections without anyone approving them;
inventing matrix rows would fabricate owners and statuses. They are therefore
reported with `defined: False` and disposition `GATE_ID_UNDEFINED` /
`CONSTRUCT_ID_IN_GATE_FIELD`, and D-22 in the decision register owns the
correction. **The code "retires" them in the only honest sense available: they
are excluded from any path that could report a gate as closed, and they are
named rather than counted away.**

### 1.6 Decisions genuinely required

| Decision | What it unblocks | Why code cannot substitute |
|---|---|---|
| D-01 | C2 — a claim may be authorised | The claim register is a scientific act. `PROPOSED_CLAIMS` is derived from the instrument and every entry is `approved=False`; promoting one is an owner/panel signature. |
| D-02 | C6 — a cell may be published | The floor `k` is a disclosure-control decision (DPO). Any default would be an invented privacy threshold. |
| D-03 | C4 — any section may be reportable | All twelve sections are `SPECIFICATION_ONLY`/administrative/never. Whether R03–R08 exist in a customer report at all is an owner decision. |
| D-05..D-22 | C5 — a gate may close | 24 gates, 0 closed; 4 cannot be closed because they are undefined (D-22). |

None of these was fabricated, and none is required for the synthetic test path,
which uses `a10_synthetic` with a `TEST_ONLY` identity the production evaluator
refuses at construction.

---

## 2. F04 — controls inside an unmounted component

### 2.1 Verdict

**PASS.** The component was traced, every active consumer of its backend was
identified, the capability it uniquely provided was found to be unreachable
from the product, and a mounted surface was added that restores it without
mounting the historical form.

### 2.2 The trace

`fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart`

| Symbol | Line | Call sites | Mounted? |
|---|---|---|---|
| `_participationSection(bool)` | 1930 | **none** (definition only, `// ignore: unused_element`) | **no** |
| `_scopeStatusRow(String)` | 2166 → now 2186 | only from `_participationSection` | **no** |
| `_authorizeScientificScope(scope:)` | 2697 | 2093 (`MEASUREMENT`), 2149 (`REPORT_MAPPING`) — both inside `_participationSection` | **no** |
| `_inviteRespondent` | 2734 | only `_participationSection` | **no** |
| `_revokeFielding` | 2663 | only `_participationSection` | **no** |
| `_loadParticipation` | 2515 | 660, 3097, 2647, 2689, 2728 | **yes** |
| `_distributionStatusCard` | 2561 | `_aside()` 1330 | **yes** |
| `_retryDistribution` | 2632 | `_participationSection` 1998 **and** `_distributionStatusCard` 2590 | **yes** |

`_participationSection` was already annotated *"Retained as a backend capability
adapter for a future dedicated access surface. The simplified Stage 5 does not
mount it."* The annotation was accurate about the mount and incomplete about
the consequence.

### 2.3 Backend consumers of the same functionality

| Endpoint | Route | Client method | Reachable from the product |
|---|---|---|---|
| `GET …/campaigns/{c}/authority` | `customer_questionnaire.py:479` | `Stage5FieldingApi.read` | yes — fetched on every load, **and its result is only read by unmounted code** |
| `POST …/campaigns/{c}/authority` | `customer_questionnaire.py:485` | `Stage5FieldingApi.decide` | **no** |
| `POST /campaigns/{c}/participants/by-email` | `customer_questionnaire.py:638` | `Stage5FieldingApi.inviteByEmail` | **no** |
| `GET …/campaigns/{c}/distribution` | (distribution router) | `Stage5FieldingApi.readDistribution` | yes |
| `POST …/campaigns/{c}/distribution/retry` | `customer_questionnaire.py:297` | `Stage5FieldingApi.retryDistribution` | yes |

A repository-wide search for the three route fragments found exactly one client
in the whole tree — `stage5_publication_api.dart` — and no other Dart, Python,
TypeScript or JavaScript caller outside the router itself.

### 2.4 Consequence, measured

`cq_release_authority_events` (schema `public`), full table:

| Observation | Value |
|---|---|
| Campaigns in `cq_campaigns` | 45 |
| Campaigns with any authority event | 11 |
| Campaigns with a `MEASUREMENT` event | 2 (`bf18c599…`, `45d3f7c4…`, both 2026-12-08) |
| Campaigns with a `REPORT_MAPPING` event | 2 (the same two) |
| Authority events for the cohort campaign `a8cf9ac8…` | **0** |

The two campaigns that carry `MEASUREMENT`/`REPORT_MAPPING` predate the
simplified Stage 5 and were written when the form was mounted (their receipts
are hand-typed prose: *"Owner mapped O01 to R03, O02 to R04 and O05 to R07…"*).
Every campaign published since carries `FIELDING` alone — and the cohort
campaign carries nothing at all, because the synthetic cohort tool writes rows
directly rather than through the governed publication path.

This closes the causal loop between three findings:

1. **F04** — no mounted surface could write `MEASUREMENT` or `REPORT_MAPPING`.
2. **F01** — `require_report_mapping()` demanded a `REPORT_MAPPING` event, so
   every live question on a campaign published after the form was retired was
   refused `CQ_REPORT_MAPPING_NOT_ESTABLISHED`. The derivation added in CP-R03
   is the correction.
3. **F02** — production measurement authority is asserted only when a
   `MEASUREMENT` event exists, so no recent campaign could ever produce
   `AUTHORITY_MEASUREMENT_AUTHORIZED` through an owner act.

The structured mapping *does* exist when the event exists:
`policy_json.report_sections` maps slot id → canonical sections and
`policy_json.question_versions` pins the version per slot, with
`report_admission_granted: false`. So the stored path is authoritative when
present; the derived path is only the fallback for its absence.

### 2.5 Correction applied

`_scientificAuthorityCard()` was added and mounted in the publication rail
(`_aside()`, after `_distributionStatusCard`, both gated on `published`). The
identical block inside `_participationSection` was replaced by a call to it, so
one implementation serves both mount points and cannot drift.

The card:

* lists `FIELDING`, `MEASUREMENT`, `REPORT_MAPPING` with the server's own
  status and reason code per scope — it never infers authorisation;
* offers the `MEASUREMENT` acknowledgement and the
  `Authorize measurement policy` action, disabled until acknowledged;
* offers the per-question canonical-section chips, the mapping
  acknowledgement and `Authorize report mapping`, disabled until every released
  question carries at least one section;
* states in the body that neither scope admits a finding into a report.

Deliberately **not** mounted: invite-by-email and revoke-fielding. Those are
participation actions, not scientific authority; the existing
`_distributionStatusCard` already exposes retry, and revoking distribution
remains available through the API. Mounting the whole historical form was
rejected because it would re-expose an editor the product has intentionally
retired.

### 2.6 Verification

```
dart analyze lib/features/assessment/presentation/components/customer_questionnaire_step5.dart
→ No issues found!

dart analyze lib
→ No issues found!
```

---

## 3. Files changed in this checkpoint

| File | Change |
|---|---|
| `backend/src/sitewise/project1/a10_registers.py` | **New.** Adoption loader: D-01 claim register, D-02 suppression policy, readiness, production evaluator. |
| `backend/src/sitewise/core/config.py` | Four optional A10 adoption settings declared. No storage, no schema change. |
| `backend/src/sitewise/services/report_composition.py` | `adoption` parameter; the composed document's `admission` block now states why nothing was admitted. |
| `backend/tests/test_a10_adoption_loading.py` | **New.** 24 tests. |
| `fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart` | `_scientificAuthorityCard()` added and mounted; the block in `_participationSection` now calls it. |

No database row was written. Every statement executed was a `SELECT`.

## 4. Verification runs

```
SITEWISE_TEST_ISOLATION=off pytest tests/test_a10_adoption_loading.py \
  tests/test_report_mapping_derivation.py tests/test_ee01_authority_derivation.py \
  tests/test_release_derived_diagnostics.py tests/test_cq_collection_progress.py \
  tests/api/test_ee01_explanation.py -q
→ 98 passed, 2 warnings in 4.21s, exit 0
```

The two warnings are the pre-existing `StarletteDeprecationWarning` and the
test-isolation acknowledgement for this checkout's `DATABASE_URL`; neither is
produced by the new code.

## 5. What remains open in CP-R03

| Item | State |
|---|---|
| F02 remainder — four asserted `HELD` blocks in `customer_questionnaire.py` (958, 1366, 1585, 1655) and three in `dynamic_cq_publication.py` | not yet converted to the derived state |
| F03 — D-01/D-02/D-03/D-05..D-22 adoption | owner decisions; the loading path is ready for them |
| F04 — invite/revoke surface | deliberately not mounted; recorded as a retained capability |
