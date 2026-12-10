# CP-R01 — Report dependency and database inventory

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Verdict:** `PARTIALLY_VERIFIED`
**Recorded:** 2026-12-10 05:45 (+08:00)

The inventory is complete for the report module's own dependency chain. It is not
claimed exhaustive for the 233-table application; the boundary is stated in §6.

## 1. The report path as built

```
GET report eligibility
  └── CollectionStateService.report_eligibility()      cq-report-eligibility/2
        ├── _campaign()      cq_campaigns  (owner-scoped, newest for assessment)
        ├── _state()         cq_collection_state
        ├── _progress()
        │     ├── _counts()          cq_sessions + cq_session_controls
        │     ├── _receipts()        cq_submission_receipts integrity
        │     ├── _ee01()            newest ee01_measurement_snapshots row
        │     ├── _eligibility_cross_check()   [corrected, CP-R00H §4.1]
        │     └── _measurement_inventory()     [added, CP-R00H §4.2]
        └── ee01_measurement_snapshots.metadata_json.authority
              └── ee01_report_readbacks.status
```

```
Report composition
  └── report_composition.compose()   (also called by assessment_progress, stage5_completion)
        ├── report_question_inventory.released_report_rows()   cq_question_assignments
        ├── report_additional_research / report_decision_register
        ├── chart_spec.from_ee01()      -> ChartAdmission
        └── a10.AdmissionEvaluator.admit()   -> ReportAdmissionDecision
```

Two admission systems coexist and are **not connected**: `cq-report-eligibility/2`
decides whether the report can be *opened*; A10 decides whether an individual
*claim* may be *rendered*. A10's output reaches `chart_spec` only through
`held_admission()` defaults, never through a live `admit()` call — `AdmissionEvaluator`
has no production construction site outside `a10_synthetic`.

## 2. Report access requirements — before and after

Contract `cq-report-eligibility/2`, `report_viewable` requires all of:

| # | Requirement | Concept key | Authority | Classification | Status |
|---|---|---|---|---|---|
| 1 | Respondent target reached | `respondent_count_requirement_satisfied` | `cq_collection_state.respondent_target` vs receipt-verified distinct eligible submissions | **Genuine prerequisite** | unchanged |
| 2 | Measurement computed | `measurement_computed` | **was**: newest snapshot exists. **now**: every released question inventoried | **Incorrect implementation — corrected** | changed (CP-R00H §4.2) |
| 3 | Scientific evidence accepted | `scientific_evidence_accepted` | `metadata_json.authority == 'AUTHORITY_VERIFIED'` | **Incorrect implementation** — the writer never emits that value (CP-R00H #1) | open |
| 4 | Findings authorized | `findings_authorized` | `ee01_report_readbacks.status` without `WITHHELD` | **Incorrect implementation** — the only writer emits `REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE` | open |
| 5 | Report context present | `report_context_present` | readback row exists | **Redundant** — same source as #4, cannot pass while #4 fails | open |
| 6 | Genuine reportable evidence scope | `real_reportable` | `evidence_scope != 'SYNTHETIC_DEVELOPER_PREVIEW'` | **Imprecise** — a `CUSTOMER_RESEARCH` campaign with no valid responses passes | open |
| 7 | Collection closure | not a requirement | — | correctly absent (owner direction 2026-12-08) | unchanged |

### 2.1 The dependency that makes 3, 4 and 5 unreachable

`ee01_service.build_diagnostic()` writes the snapshot metadata:

```python
'authority': 'AUTHORITY_UNVERIFIED', 'privacy_policy': 'WITHHOLD_ALL_FINDINGS'
```

unconditionally (line 186), and for a production release:

```python
scientific_gaps=['MEASUREMENT_CLAIM_UNAUTHORIZED','REPORT_ADMISSION_REQUIRED'],
real_reportable=False, report_admission_granted=False        # lines 197-199
```

Nothing in the codebase writes `AUTHORITY_VERIFIED`, and nothing writes a readback
status other than `REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE`
(`explanation_read_service.WITHHELD_STATE`,
`explanation_execution.EXECUTABLE_ADMISSION_STATE`). Requirements 3, 4 and 5 are
therefore **structurally unsatisfiable**: the report can never open, for any
campaign, with any evidence.

This is not an evidence-dependent restriction. It is a fixed outcome, and it is
the central defect of F02.

## 3. A10 report-admission inventory

Measured at runtime, not read from documentation:

| Measure | Value |
|---|---|
| Gate identities in the contract | 24 |
| Gates with a closing decision identified | 15 |
| Gates **closed** | **0** |
| Gate identifiers undefined in the matrix | 5 (`G03`, `G07`, `G08`, `G10` truly undefined; `G01` is a construct id in a gate field) |
| Gates requiring external approval | 3 |
| Sections in the contract | 12 |
| Sections with state `REPORTABLE_WITH_VALID_EVIDENCE` | **0** |
| Section states present | `SPECIFICATION_ONLY` ×5, `RENDERABLE_ADMINISTRATIVE` ×2, `NOT_A_CUSTOMER_SECTION`, `UNAVAILABLE_MISSING_APPROVED_STIMULUS`, `SEPARATE_INPUT_PUBLISHER`, `SEPARATE_INPUT_ENTREPRENEUR_PLAN`, `NEVER` |
| Decisions in the register | 22 (20 `PROPOSED`, 1 `SUPERSEDED`, 1 `CLOSED_ENGINEERING`) |

`a10_gates.open_gates_for_section()` states its own position:

> "All of them, always — because no closure evidence exists."

Consequences, in evaluation order, for any real request:

| Order | Code | Cause | Classification |
|---|---|---|---|
| C2 | `A10_CLAIM_NOT_REGISTERED` | `AdoptedClaimRegister.empty()` at `a10.py:378`; `from_adoption` is reachable only from `a10_synthetic` | **Obsolete development restriction** |
| C4 | `A10_SECTION_NOT_REPORTABLE` | zero sections are reportable | **Existing policy decision requiring adoption** |
| C4 | `A10_ITEM_NOT_IN_SECTION` | `section.items` comes from the legacy `explanation_registry` (`Q01..Q13`); a `v7:` question is never in it | **Incorrect implementation** for dynamic releases |
| C5 | `A10_GATE_OPEN` | 0 of 24 gates closed | **Unavailable infrastructure dependency** — no closure writer exists |
| C6 | `A10_SUPPRESSION_FLOOR_NOT_APPROVED` | default `floor_value=None`, `policy_version='a10-policy-unadopted/0'` | **Existing policy decision requiring adoption** (a real privacy floor needs an owner) |

`a10.py`'s own module docstring already states that reaching `ADMITTED` requires
D-01, D-02, D-03 and D-05..D-20 and that none holds. The code is honest; the
wiring is absent.

## 4. Decisions that genuinely require the owner

These are not engineering defects and must not be invented:

| Ref | Decision required | Why it cannot be derived | Proposed resolution |
|---|---|---|---|
| D-01 | Adopt the claim register (which sentences may be published) | It is a scientific statement about permissible inference | Adopt `PROPOSED_CLAIMS` per section with a dated reference, or narrow the report to descriptive counts only |
| D-02 | Approve a suppression floor (minimum cell size) | Privacy policy, not a technical parameter | State the floor; `evaluate_suppression` already enforces ≥2 and the three structural controls |
| D-03 | Declare which sections are `REPORTABLE_WITH_VALID_EVIDENCE` | Institutional report specification | Adopt the subset the report actually publishes |
| D-05..D-20 | Close or retire the 24 gates | Each names an external approval or an undefined identifier | Retire the 5 undefined ids; close the 15 with a decision reference; classify the 3 external-approval gates |

**Engineering position:** none of these should block *opening a descriptive report
of authorised measurements*. They govern *claims*. The correction is therefore to
separate "the report opens" from "this sentence may be published", not to
fabricate an approval.

## 5. Database dependency matrix (report chain)

| Schema.table | Purpose | Read by | Written by | Active? |
|---|---|---|---|---|
| `public.cq_campaigns` | campaign ↔ release ↔ owner | collection state, EE-01, publication | publication | active |
| `public.cq_manifest_releases` | immutable published manifest | EE-01, composition, authority | publication | active |
| `public.cq_question_assignments` | released question identity and version | **inventory (new)**, composition | publication | active |
| `public.cq_sessions` | respondent execution | counts, EE-01 | respondent runtime | active |
| `public.cq_session_controls` | persisted eligibility, consent basis | counts, EE-01 | respondent runtime | active |
| `public.cq_effective_answers` | accepted answer per slot | EE-01 replay, cross-check | respondent runtime | active |
| `public.cq_submission_receipts` | completion proof | counts, integrity | submission | active |
| `public.cq_collection_state` | target and lifecycle | eligibility | collection state | active |
| `public.cq_release_authority_events` | FIELDING / MEASUREMENT / REPORT_MAPPING acts | authority, EE-01 | authority service | active |
| `public.ee01_measurement_snapshots` | per-slot measurement | eligibility, charts | EE-01 | active |
| `public.ee01_source_units` | per-session provenance | integrity check | EE-01 | active |
| `public.ee01_category_cells` | per-code counts | charts | EE-01 | active |
| `public.ee01_report_readbacks` | admission readback | eligibility | EE-01 | active, single status value |
| `project1_ai.explanation_results` | bound explanation | report | explanation service | active |
| `project1_ai.explanation_result_validations` | validation ledger | explanation service | explanation service | active |

## 6. Inventory boundary

Inspected in full: `ee01_service`, `ee01_measurement_metadata`,
`ee01_explanation_service`, `explanation_read_service`, `cq_production_authority`,
`cq_collection_state_service`, `dynamic_cq_publication`, `report_composition`,
`report_question_inventory`, `report_additional_research`,
`report_decision_register`, `confirmed_question_pool`, `chart_spec`, `a10`,
`a10_claims`, `a10_gates`, `a10_synthetic`, `explanation_context`,
`explanation_prompt`, `explanation_execution`, `explanation_store`,
`api/v1/customer_questionnaire`, `api/v1/ee01_explanation`,
`api/v1/assessments`, and the three report Dart pages.

Not inspected line-by-line: recommendation, property, listing and ingestion
domains, and the remaining `m2_*` QG modules beyond their report-facing
projections. Those are outside the report chain and are recorded as
**NOT_EXECUTED**, not as clean.

## 7. Active blockers, ranked

| Rank | Blocker | Owner of the fix | Checkpoint |
|---|---|---|---|
| 1 | `authority` asserted `AUTHORITY_UNVERIFIED`; no writer of `AUTHORITY_VERIFIED` | engineering | CP-R02 |
| 2 | Readback has one status value; findings can never be authorised | engineering | CP-R02 |
| 3 | `require_report_mapping` demands an event only the retired Stage 5 form produces | engineering | CP-R03 |
| 4 | A10 has no adopted register, no approved floor, no reportable section | owner decision + engineering | CP-R03 |
| 5 | A10 section items are legacy `Q01..Q13` only | engineering | CP-R05 |
| 6 | Five asserted `HELD` admission blocks in `customer_questionnaire.py` | engineering | CP-R02 |
| 7 | `real_reportable` passes on scope alone | engineering | CP-R02 |

## 8. Next checkpoint

CP-R02 — production measurement integration (F01, F02).
