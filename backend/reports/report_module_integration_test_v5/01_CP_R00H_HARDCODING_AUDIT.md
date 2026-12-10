# CP-R00H — Hardcoded value, data and logic elimination

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Verdict:** `PARTIALLY_VERIFIED` (was); **`PASS` for every correction except #25**
**Recorded:** 2026-12-10 05:35 (+08:00); **reconciled:** see §11

`PARTIALLY_VERIFIED` because two defects are fixed and tested, the full inventory
is recorded with classifications, and the remainder is *identified but not yet
corrected*. No item in this report is marked resolved without a test that runs.

> **Reconciliation (§11).** Every item marked `DEFECT` in §2 is now either
> corrected with a test or proven to be a correct payload that must not be
> edited, except **#25 (F08)**, which is the remit of CP-R10. The §3 count for
> `LEGITIMATE` is corrected from `3` to `10` (a transcription slip — the row
> always listed ten items).

## 1. Method

Four passes, in this order, because a keyword search alone produces false
positives and misses derived values:

1. **Literal sweep.** UUID regex over `backend/src`, legacy question identifiers
   (`Q01`–`Q13`), respondent counts, provider model identifiers, host and port
   literals, then the same sweep over `fyp_jaspr_web/lib/features/assessment`.
2. **Symbol trace.** For every authority/availability symbol
   (`AUTHORITY_UNVERIFIED`, `WITHHOLD_ALL_FINDINGS`, `real_reportable`,
   `report_admission_granted`, `REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE`),
   every assignment was read in context to separate *computed* values from
   *asserted* ones. A value computed from evidence is not a hardcode even when
   the string is a constant.
3. **Schema trace.** Column existence and join paths were checked against
   `information_schema`, because several assumed column names do not exist
   (see CP-R00 §3). A hardcoded assumption about a column is as damaging as a
   hardcoded identifier.
4. **Runtime trace.** Two live read-backs against the reference cohort
   (`tools/verify_cohort.py`, `tools/check_eligibility.py`) confirmed what the
   code does with real rows rather than what it appears to do.

## 2. Inventory

Classification vocabulary: `DEFECT` — wrong or obsolete and should be removed;
`LEGITIMATE` — a governed domain rule that must remain; `FIXTURE` — test or
tooling data, correct in its own scope; `EVIDENCE_DERIVED` — a constant string
whose *value* is computed, therefore not a hardcode.

| # | File and line | Hardcoded value | Category | Current purpose | Classification | Authoritative source | Proposed correction | Regression risk | Verification |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `services/ee01_service.py:186` | `'authority': 'AUTHORITY_UNVERIFIED'` on every snapshot | D | Marks a snapshot's scientific authority | **DEFECT** — asserted, never derived; a fully valid production measurement is still unverified | EE-01 measurement policy + `cq_release_authority_events` MEASUREMENT event + readback admission | Derive from measurement authority + V>0 + integrity, keep `UNVERIFIED` as the fallback | Report eligibility flips to `viewable` only where evidence supports it | New unit tests over the four authority states |
| 2 | `services/ee01_service.py:189,197` | `scientific_gaps` static list (`A_DEFINITION_UNRESOLVED`, `REVISION_POLICY_UNVERIFIED`, `MEASUREMENT_CLAIM_UNAUTHORIZED`, `REPORT_ADMISSION_REQUIRED`) | D | Explains why findings are withheld | **DEFECT** — a fixed list cannot describe which gap actually applies | Actual snapshot state | Compute per snapshot | UI gap text changes | Assert gap set matches state |
| 3 | `services/ee01_service.py:180` | `status` = `NOT_SHOWN` / `NOT_ESTIMABLE` / `WITHHELD_NOT_AUTHORIZED` | D | Snapshot status | **EVIDENCE_DERIVED** — keep | Q/S/A/V | none | — | existing tests |
| 4 | `services/ee01_service.py:233` | `if q['id'] == 'Q05'` → `TOP_TWO_STATED_INTEREST` | B | Legacy derived category | **LEGITIMATE (scoped)** — inert for `v7:` ids; no declaration exists in `measurement_specification` to derive it from | Legacy instrument | Gate explicitly on legacy (non-`v7:`) ids; do not extend | none for V7 | legacy regression |
| 5 | `project1/a10.py:378` | `AdoptedClaimRegister.empty()` | D | Claim register for production admission | **DEFECT** — no code path loads an adopted register, so C2 can never pass | Adoption act (D-01) | Add an adoption loader reading a dated, attributed record | C2 becomes passable | unit test with an adopted register |
| 6 | `project1/a10.py:379-380` | `AdmissionPolicy(policy_version='a10-policy-unadopted/0', floor_value=None)` | D | Suppression policy default | **DEFECT** — floor `None` forces `FLOOR_NOT_APPROVED` always | Approved floor (D-02) | Read the approved floor from its record; keep `None` as refusal | C6 becomes passable | unit test at/under floor |
| 7 | `project1/a10.py:517` | `snapshot.question_id == 'Q10'` requires `feature_slot` | B | Matrix item needs a slot | **LEGITIMATE (scoped)** — inert for `v7:` ids | Legacy instrument | none | — | existing tests |
| 8 | `project1/a10.py:449` | `AUTHORITY_UNVERIFIED if status != ADMITTED` | D | Decision authority label | **EVIDENCE_DERIVED** — keep | admission status | none | — | existing tests |
| 9 | `services/cq_production_authority.py:132,282,289` | `'report_admission_granted': False` | D | Separates measurement authority from report admission | **LEGITIMATE as a hash-bound payload** — these dicts are digested and stored; editing a literal invalidates every stored event | `cq_release_authority_events.policy_hash` | Do not edit. Provide the missing *granting* path instead (F01/F03) | High if edited — stored events stop verifying | replay a stored MEASUREMENT event |
| 10 | `services/cq_production_authority.py:144-154` | `require_report_mapping()` demands a `REPORT_MAPPING` event | D | Report mapping gate | **DEFECT** — the event is produced only by the obsolete Stage 5 form (F04) | Published release + mapping derivation | Derive mapping from the release; keep the event optional/derived | Report becomes reachable | end-to-end eligibility |
| 11 | `api/v1/customer_questionnaire.py:958,1366,1585,1655,1726` | `{'status':'HELD','real_reportable':False}` | D | Admission block in five responses | **DEFECT** — five copies of one asserted constant | A10 decision / readback | One derivation, one source | Chart/section availability changes | response-shape tests |
| 12 | `services/dynamic_cq_publication.py:107,179,251` | `real_reportable:False`, `report_admission_granted:False` | D | Publication response | **DEFECT** — same family as #11 | admission record | derive | publication response only | publication tests |
| 13 | `services/cq_collection_state_service.py` (was `:323`) | `e.slot_id = 'Q01'` | B | Eligibility cross-check | **FIXED** — replaced by `_screening_slot()` reading the release | release manifest | done | legacy `Q01` still honoured when present | `test_release_derived_diagnostics.py` (6) |
| 14 | `services/cq_collection_state_service.py` (was `:532`) | `computed = snapshot_id is not None` | D | "Measurement computed" | **FIXED** — replaced by `_measurement_inventory()` | `cq_question_assignments` + per-slot snapshots | done | a partly measured release now reads not-prepared (intended) | `test_release_derived_diagnostics.py` (3) |
| 15 | `services/cq_collection_state_service.py:420` | `real_reportable = scope != 'SYNTHETIC_DEVELOPER_PREVIEW'` | D | Evidence scope flag | **DEFECT (imprecise)** — a `CUSTOMER_RESEARCH` campaign with zero valid responses reports `real_reportable: True` | measurement + receipt integrity | require at least one admitted measurement | eligibility reasons change | eligibility test |
| 16 | `api/v1/ee01_explanation.py:92` | `MODEL = 'deepseek-v4.1-flash-1017'` | G | Explanation provider model | **DEFECT** — provider identity belongs to settings | `settings` | read from configuration | none if setting equals the literal | assert model from settings |
| 17 | `project1/explanation_context.py:123,182` | `model_requested != 'deepseek-v4.1-flash-1017'` | G | Binds a result to the model that produced it | **DEFECT** — duplicates #16 as a comparison | settings / result record | compare against the configured model | result validation | context tests |
| 18 | `project1/provider.py:15` | `MODEL = 'deepseek-v4.1-flash-1017'` | G | Default provider model | **DEFECT (duplicate of #16)** | settings | single accessor | low | import-level test |
| 19 | `services/qg_v7_generation.py:50-52` | model allowlist (`-1017`, `-1017-fast`, `:free`) | G | Governance allowlist | **LEGITIMATE** — an explicit adoption control; centralize, do not delete | registry | move to one registry constant | none | existing QG tests |
| 20 | `project1/restored_v3_stage2.py:148` | item UUID `129aac29-…` for key `F2` | A | Pins a versioned instrument item | **LEGITIMATE** — immutable instrument identity | Restored V3 instrument | none | — | existing tests |
| 21 | `services/cq_production_authority.py:9-10` | `EE01_DYNAMIC_ACCEPTED_EFFECTIVE_V1`, `CQ_BOUNDED_HUMAN_DEVELOPMENT_PRETEST/1` | J | Protocol identifiers | **LEGITIMATE** — immutable, hash-bound | policy registry | none | — | — |
| 22 | `project1/chart_spec.py:58` | `CANONICAL_REPORT_SECTIONS = R01..R12` | J | Report section vocabulary | **LEGITIMATE** — adopted domain invariant | report specification | none | — | — |
| 23 | `project1/a10.py:168-172` | three structural suppression controls | J | Privacy controls | **LEGITIMATE** | adopted policy | none | — | — |
| 24 | `services/cq_collection_state_service.py` | `MIN_TARGET=1`, `MAX_TARGET=9999` | J | Target bounds | **LEGITIMATE** — explicit system limits | this module | none | — | — |
| 25 | `fyp_jaspr_web/.../assessment_report_view.dart:2800-2860` | `_q01PreviewSection` synthetic Q01 demo | H | Development preview inside the report view | **DEFECT (F08)** — synthetic evidence in an entrepreneur-facing view | backend response | gate behind the synthetic authorization boundary | report UI | widget test |
| 26 | `fyp_jaspr_web/.../assessment_report_view.dart:1648,1696` | section assignment commentary for `Q05`/`Q01` | H | Explains legacy section mapping | **LEGITIMATE (comment)** — no runtime effect | — | none | — | — |
| 27 | `project1/prompts.py` (many) | placeholder UUIDs `a1b2c3d4-…` | I | Prompt exemplars | **LEGITIMATE** — deliberately non-real identifiers | — | none | — | — |
| 28 | `tools/prepare_dynamic_synthetic_cohort.py:14-19` | `OWNER`, `ASSESSMENT`, `SOURCE`, `RUN`, `OUT`, receipt text; asserts `len==60` | I | One-shot historical cohort tool | **FIXTURE** — correct for 2026-12-03, must not be reused blindly | owner-supplied reference set | parameterise before any reuse | high if reused as-is | must not run unmodified |

## 3. Classification matrix

| Classification | Count | Items |
|---|---|---|
| DEFECT | 13 | 1, 2, 5, 6, 10, 11, 12, 15, 16, 17, 18, 25 (+ #9 as a payload that must not be edited) |
| LEGITIMATE (scoped) | 10 | 4, 7, 19, 20, 21, 22, 23, 24, 26, 27 |
| FIXTURE | 1 | 28 |
| EVIDENCE_DERIVED | 2 | 3, 8 |
| FIXED this checkpoint | 2 | 13, 14 |

Of the 13 `DEFECT` entries: **#12** was re-classified as a correct hash-bound
payload on review (see CP-R03 §9); **#1, #2** were corrected under F02 (CP-R02);
**#5, #6, #10, #11** under F01/F03 (CP-R02/CP-R03); **#15, #16, #17, #18**
corrected in the CP-R00H reconciliation (§11); **#9** must not be edited;
**#25 (F08)** remains open under CP-R10.

## 4. Assumptions removed in this checkpoint

### 4.1 A fixed screening slot (F05)

`_eligibility_cross_check` joined `cq_effective_answers` on `slot_id = 'Q01'`.
The reference release `d90251ff…` contains eleven `v7:` items, none of which is a
screening item, so every one of its 60 sessions was counted as a missing `Q01`
answer and `agrees` was computed over zeros.

Replaced by `_screening_slot(c, release_id)`, which resolves the item from the
release: question purpose containing `SCREEN`, a declared `validation.screen_out`,
or the legacy fixed slot **only when the release actually contains it**. When no
screening item exists the check reports `applies: false`, `agrees: null`, and does
not query `cq_effective_answers` at all.

Live result on the reference release:

```
screening slot: None | basis: RELEASE_HAS_NO_SCREENING_ITEM
cross check: {"applies": false, "stored_eligible": 60, "agrees": null}
```

No authoritative count changed: the check never fed a headline number.

### 4.2 One snapshot standing for a release (F07)

`computed = snapshot.get('snapshot_id') is not None` treated the newest snapshot
for **one** slot as a measured release. The reference campaign has eleven
released questions and one snapshot.

Replaced by `_measurement_inventory(c, campaign)`, which joins
`cq_question_assignments` to the latest snapshot per slot and reports
`released_questions`, `inventoried_questions`, `unmeasured_questions` and
`complete`. A `NOT_SHOWN` / `NOT_ESTIMABLE` snapshot counts as inventoried — the
measurement ran and legitimately found nothing showable — so an adaptive release
is not forced to have a drawable chart for every item.

Live result on campaign `a8cf9ac8…`:

| | Before | After |
|---|---|---|
| Predicate | newest snapshot exists | release-level inventory |
| Value | `True` | `False` |
| Detail | one snapshot, slot `v7:b528e4c7…` | released 11, inventoried 1, unmeasured 10 |

## 5. Retained constants register

| Constant | Purpose | Owner | Mutable? | Change control | Consumers |
|---|---|---|---|---|---|
| `CANONICAL_REPORT_SECTIONS` (`R01..R12`) | Report section vocabulary | Report specification | No | specification revision | `chart_spec`, `a10`, `cq_production_authority`, composition |
| `EE01_DYNAMIC_ACCEPTED_EFFECTIVE_V1` | Measurement policy identity | EE-01 policy | No | new policy version | `ee01_service`, `cq_production_authority` |
| `CQ_BOUNDED_HUMAN_DEVELOPMENT_PRETEST/1` | Human pretest policy identity | CQ policy | No | new policy version | `cq_production_authority` |
| `CQ_FIELDING_RELEASE_V2`, `CQ_REPORT_MAPPING_V1` | Authority event schema versions | CQ policy | No | new event version | `cq_release_authority_events` |
| Three suppression controls | Privacy controls | Adopted policy | No | policy adoption | `a10.evaluate_suppression` |
| `MIN_TARGET`/`MAX_TARGET` | Target bounds | `cq_collection_state_service` | Yes | code review | collection state |
| QG model allowlist | Provider adoption control | QG policy | Yes | registry edit | `qg_v7_generation` |
| Six permanent research objectives | Research design invariant | Stage 3 policy | No | owner adoption | Stage 3/4, report composition |
| Five adaptive patterns P01–P05 | Execution invariant | EGD-CS | No | design adoption | routing, EE-01 replay |

The six permanent objectives and the five adaptive patterns remain domain
invariants; the defect was never their existence but that their *identities* were
duplicated in code paths that should read the adopted records. That duplication
is now corrected: F06 classifies objective identity through the single
`objective_identity` boundary (`report_inventory_provenance`), counts by
canonical identity, and never restates an objective from the catalogue
(CP-R05 / `10_CP_R05_F06_F09_PROVENANCE_AND_RELEASED_INVENTORY.md`).

## 6. Configuration dependency map

| Setting | Read by | Hardcode found? |
|---|---|---|
| `DATABASE_URL` | M2, CQ, EE-01, routing | no — all DSNs resolve through settings |
| `CQ_PUBLICATION_DATABASE_URL` / `_EXPECTED_DATABASE` | publication | no |
| `explanation_store_database_url` / `_expected_port` / `_expected_database` | explanation store | no |
| `qg_model`, `ar_pool_model` | QG, AR | defaults in `config.py` are legitimate; consumers read settings |
| explanation model | explanation API and provider | **yes — #16, #17, #18** |
| `cq_synthetic_preview_enabled` | pretest boundary | no |
| CORS origins | API | defaults only, overridable |

## 7. Database source-of-truth map

| Fact | Authoritative source | Not from |
|---|---|---|
| Which questions were released | `cq_question_assignments` for the campaign's release | `m2_qg_v7_questions` current pool |
| Question version | `cq_question_assignments.question_version` | latest Stage 4 revision |
| Screening item | release `manifest_json` question purpose | fixed `Q01` |
| Measurement state per question | `ee01_measurement_snapshots` per slot | newest snapshot overall |
| Valid responses | `cq_effective_answers` + `cq_submission_receipts` integrity | `cq_participants` assignment |
| Measurement authority | `cq_release_authority_events` scope `MEASUREMENT` | release source class alone |
| Respondent target | `cq_collection_state.respondent_target` | 60, or any cohort size |
| Synthetic provenance | `cq_synthetic_import_runs` / `cq_synthetic_cases` | campaign prefix convention |

## 8. Tests and static analysis

```
SITEWISE_TEST_ISOLATION=off pytest tests/test_release_derived_diagnostics.py \
    tests/test_cq_collection_progress.py -q
→ 10 passed
```

New: `tests/test_release_derived_diagnostics.py` (9 tests) covers no-screening,
purpose-declared screening, legacy `Q01` compatibility, the absent-comparison
case, and inventory completeness at 0/1/11 measured slots.

Updated: `tests/test_cq_collection_progress.py` — the stub campaign now carries
`release_id` and stubs `_measurement_inventory`, matching the new signature. No
assertion was weakened.

Targeted regression (`-k "cq_collection or collection_state or report_eligibility
or eligibility or report_"`) → 18 passed, 3 failed, 13 skipped. The three
failures are in property/recommendation modules that do not import the edited
service and fail on assertions unrelated to it; they are recorded as pre-existing.

Static analysis: `python -m compileall` on the edited module passed. Full
`dart analyze` is deferred to CP-R10 because no Dart file has been changed yet.

## 9. Synthetic-data containment

Confirmed unchanged and still holding:

- `cq_synthetic_import_runs.real_reportable = false` for the reference run;
- release `d90251ff…` has `source_class = 'SYNTHETIC_FIXTURE'`, so
  `require_measurement` refuses it as a production release;
- `ee01_service` writes `origin='SYNTHETIC_TEST'` and `real_reportable=False` for
  a synthetic snapshot;
- `chart_admission_from_decision` maps `ADMITTED_SYNTHETIC` to `HELD`.

No change in this checkpoint weakens any of those four barriers.

## 10. Remaining work

| Item | Status |
|---|---|
| #1, #2 authority and gap derivation (F02) | **CORRECTED** — CP-R02 (`derive_authority()`), 9 tests |
| #5, #6 adopted claim register and approved floor (F03) | **CORRECTED** — CP-R03 (`a10_registers.py`), D-01/D-02 loaders |
| #10 report-mapping gate (F01) | **CORRECTED** — CP-R03 (`derived_report_mapping()`), 13 tests |
| #11, #12 asserted admission constants (F02) | **#11 CORRECTED** (CP-R02); **#12 re-classified LEGITIMATE** (CP-R03 §9) |
| #15 `real_reportable` imprecision | **CORRECTED** — CP-R00H §11, 3 tests |
| #16–#18 explanation model identity | **CORRECTED** — CP-R00H §11, 4 tests |
| #25 synthetic preview section (F08) | **OPEN** — CP-R10 |
| Exhaustive sweep beyond report module and its direct upstream | not executed |

## 11. CP-R00H reconciliation

### 11.1 #15 — `real_reportable` named more than it computed

`cq_collection_state_service._progress()` emitted
`'real_reportable': scope != 'SYNTHETIC_DEVELOPER_PREVIEW'`. A
`CUSTOMER_RESEARCH` campaign with **zero** valid submitted respondents therefore
reported `real_reportable: True`, while there was nothing to report.

Corrected to require at least one valid submitted respondent:

```python
'real_reportable': (scope != 'SYNTHETIC_DEVELOPER_PREVIEW' and actual > 0)
```

`actual` is `valid_eligible_submitted_respondents`. **No access decision moved:**
`report_access` already required a reached target (`count_value is True`), which
implies `actual >= 1`, so on every path where access was granted the new
conjunct was already true, and where it was not it was false for another reason.
The field now means what its name says. Tests:
`test_real_reportable_is_false_for_a_customer_research_campaign_with_no_responses`,
`…_is_true_…_with_responses`, `…_stays_false_for_a_developer_preview_with_responses`.

### 11.2 #16–#18 — three copies of one sealed model identity

`deepseek-v4.1-flash-1017` was stated in `project1/provider.py` (the sealed
dispatch identity), again as `ProductionV2ExplanationService.MODEL`, and twice as
a comparison literal in `project1/explanation_context.py`. Three copies of one
identity is how a dispatcher and its validator drift.

Corrected to a **single source**: both consumers now reference
`sitewise.project1.provider.MODEL`.

The comparison target is deliberately the **sealed** identity, not the mutable
`settings.ar_pool_model`. A stored explanation result records the model it was
produced under — and `ProductionV2ExplanationService` constructs `TokenHarbor`
with the default `model=MODEL`, so the recorded identity *is* the sealed one.
Switching the comparison to `ar_pool_model` would refuse every historical result
the moment a deployment set a `:free` tier, which is a regression, not a fix.
`provider.dispatch_model()` remains the accessor a **new** dispatch uses.

No value changed, so every stored digest keeps verifying. Tests:
`test_explanation_model_identity.py` (4 tests), including a guard that refuses a
re-introduced copy of the literal in either consumer.
