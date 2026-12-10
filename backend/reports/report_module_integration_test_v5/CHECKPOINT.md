# Session checkpoint — `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`

**Last updated:** 2026-12-10 08:40 (+08:00)
**Branch:** `merge_jed_branch_2` · **Baseline HEAD:** `0457b935` (`test_V5`)
**Working tree:** 8 concurrent QG files preserved untouched, plus this session's changes
**Session verdict:** automated regression PASS; live-data checkpoints BLOCKED
(missing operator environment); report admission remains an owner act

A resuming agent should read, in order: `00_CP_R00_ENVIRONMENT.md`,
`01_CP_R00H_HARDCODING_AUDIT.md`, `02_CP_R01_REPORT_ACCESS_INVENTORY.md`,
`03_COHORT_VERIFICATION.md`, `04_CP_R02_PRODUCTION_MEASUREMENT_AUTHORITY.md`,
`05_CP_R03_F01_REPORT_MAPPING.md`, `06_CP_R04_SCREENING.md`,
`07_CP_R03_F03_F04_ADMISSION_AND_CONTROLS.md`,
`08_CP_R03_F03_GATE_TAXONOMY_AND_REFUSAL_SEMANTICS.md`,
`09_CP_R06_F07_MEASUREMENT_INVENTORY_VERIFICATION.md`,
`10_CP_R05_F06_F09_PROVENANCE_AND_RELEASED_INVENTORY.md`,
`11_CP_R10_F08_SYNTHETIC_PREVIEW_BOUNDARY.md`,
`12_CP_R07_ADAPTIVE_PATTERNS.md`,
`13_CP_R08_PARAMETERISATION_AND_BLOCKED_EXECUTION.md`,
`14_CP_R09_MEASUREMENT_CHART_EXPLANATION.md`,
`15_MANUAL_PRODUCTION_ACCEPTANCE_PROCEDURE.md`,
`16_CP_R11_FINAL_REGRESSION.md`.
Nothing in F01–F10 was inherited; all findings below were produced in this
session from source and from read-only database queries.

## Checkpoint register

| Checkpoint | Verdict | Evidence |
|---|---|---|
| CP-R00 environment and baseline | PASS | `00_CP_R00_ENVIRONMENT.md` |
| CP-R00H hardcoding audit | PASS (all corrections; #25 → CP-R10) | `01_CP_R00H_HARDCODING_AUDIT.md` §11; #15 and #16–#18 corrected with tests; §3 count reconciled |
| CP-R01 report dependency inventory | PARTIALLY_VERIFIED | `02_CP_R01_REPORT_ACCESS_INVENTORY.md` |
| CP-R08 cohort identity verification | PASS (identities) / FAIL (sufficiency) | `03_COHORT_VERIFICATION.md` |
| CP-R02 production measurement authority | PARTIALLY_VERIFIED | `04_CP_R02_…md`; authority ladder derived and tested (F02 core) |
| CP-R03 A10 admission and F01/F04 | PARTIALLY_VERIFIED | `05_CP_R03_F01_REPORT_MAPPING.md`, `07_CP_R03_F03_F04_ADMISSION_AND_CONTROLS.md`, `08_CP_R03_F03_GATE_TAXONOMY_AND_REFUSAL_SEMANTICS.md`; F01 derived mapping, F02 five-level access split, F03 gate taxonomy + D-03 loader + refusal semantics, F04 mounted surface. Claim admission still correctly impossible (owner acts outstanding) |
| CP-R04 screening resolution (F05) | PASS | `06_CP_R04_SCREENING.md` |
| CP-R06 measurement inventory (F07) | PASS | `09_CP_R06_F07_MEASUREMENT_INVENTORY_VERIFICATION.md`; per-slot identity + integrity verified, nine-state vocabulary |
| CP-R05 provenance separation (F06/F09) | PASS | `10_CP_R05_F06_F09_PROVENANCE_AND_RELEASED_INVENTORY.md`; permanent vs additional vs proposal vs design vs released classified once; live release verified |
| CP-R10 synthetic preview boundary (F08) | PASS | `11_CP_R10_F08_SYNTHETIC_PREVIEW_BOUNDARY.md`; the Q01 demo refuses itself when the dev gate is closed; 6 Dart tests; full Dart suite 54 passed |
| CP-R07 adaptive patterns P01–P05 (F10) | PASS | `12_CP_R07_ADAPTIVE_PATTERNS.md`; all five patterns replayed through the existing AR_CP073 and EGD ready-set fixtures — 65 passed, plus 11 persisted scenario outcomes (`adaptive_pattern_evidence.json`) |
| CP-R08 parameterisation / fresh cohort (F10) | parameterisation PASS · execution BLOCKED | `13_CP_R08_PARAMETERISATION_AND_BLOCKED_EXECUTION.md`; `tools/prepare_dynamic_synthetic_cohort.py` fully parameterised and fail-closed (no-arg refusal, retired-seed refusal, dry-run default). Live campaign blocked: operator DSN config, 60-account CSV and the `5544` cluster are all absent. No row written |
| CP-R09 measurement / chart / explanation (F07, F10) | PASS (offline core) · live BLOCKED | `14_CP_R09_MEASUREMENT_CHART_EXPLANATION.md`; 34 new tests reconcile the Q/S/A/V funnel and per-item denominator on the complete synthetic fixture, exercise 21 chart-refusal guards, and pin explanation provenance (no provider seam). Existing mocked-provider tests cover the governed path. Live reconciliation shares CP-R08's blocked environment |
| CP-R11 final regression | PASS | `16_CP_R11_FINAL_REGRESSION.md`; backend 353 passed, `import sitewise.main` OK, `compileall` clean; `dart analyze lib test` clean, `dart test` 54 passed, `jaspr build` completed to `/build/jaspr` |

## F01–F10 resolution matrix

| Ref | Finding | Status | What is actually known and done |
|---|---|---|---|
| F01 | Separate production measurement authorisation | **PARTIALLY_VERIFIED (implemented)** | `derived_report_mapping()` + `objective_registry_key()` in `cq_production_authority.py`; `require_report_mapping()` falls back to the derived mapping only on `*_AUTHORIZATION_REQUIRED`, never on a refusal with any other code. Live result: release `d90251ff…` now maps 6 of 11 questions (`O01`→`R03` ×4, `O05`→`R07` ×2) and still refuses 5 with `REPORT_MAPPING_SECTION_NOT_DEFINED` (O4/O6 carry `report_section=None` by contract). 13 tests. |
| F02 | Measurement authority remains unverified | **PARTIALLY_VERIFIED (core implemented)** | `derive_authority()` replaces the asserted `AUTHORITY_UNVERIFIED` and the static gap list in both readers. Report access derives from `inventory.authorized_questions`, not the explanation readback. The fixed-item row now carries the admission its own chart spec produced instead of a literal `HELD`, so a held row names its gates. Five-level access/disclosure split implemented (CP-R03 §5.1). **CP-R00H #15:** `real_reportable` now requires a valid submitted respondent — a customer-research campaign with zero responses no longer reports `True` (3 tests). The remaining `HELD`/`report_admission_granted: False` sites were reviewed and are correct, not defects (see `08_…md` §9). 9 + 9 tests. |
| F03 | A10 report admission held | **PARTIALLY_VERIFIED (code gap closed)** | Root cause proven: `Section.state` was filled from the **availability** vocabulary and tested against the **render-status** name `REPORTABLE_WITH_VALID_EVIDENCE` — two namespaces that share no value, so C4 refused every section before C5 could name the blocker. Fixed: all 24 identities carry one of seven categories; `availability_state` and `adopted_report_status` separated; C4 reads availability; C5 splits real gates (`A10_GATE_OPEN`, HELD) from undefined references (`A10_GATE_REFERENCE_UNDEFINED`, REFUSED); new C5b makes **D-03 reachable**; `a10_registers.load_adopted_reportable_sections()` loads the D-03 record. `admission_defects()` reports all five incorrect references; **R08 is blocked by no real gate at all**. 24 tests. No adoption is fabricated: live state is `NOT_CONFIGURED` for D-01/D-02/D-03. |
| F04 | Controls inside unmounted component | **PASS (traced and corrected)** | `_participationSection` has no call site; `_scopeStatusRow`, `_authorizeScientificScope`, invite and revoke were reachable only from it, so `POST …/authority` had no UI caller. `_scientificAuthorityCard()` added and mounted in the publication rail, and the block inside `_participationSection` now calls it. `dart analyze lib` clean. |
| F05 | Legacy `Q01` eligibility dependency | **PASS (implemented)** | `_screening_slot()` resolves the item from the release by structured transition design (`SCREEN_OUT` terminal → its transition source), then independent qualification policy, then an explicit release declaration, then the legacy fixed slot. No-screening releases report `applies: false` / `agrees: null`. 6 tests. |
| F06 | Additional research vs released question | **PASS (implemented and verified)** | New pure module `report_inventory_provenance.py` classifies objective identity (permanent / approved-additional / proposal-reference / unresolved) and question identity (released / confirmed / research-design) on two orthogonal axes. Section 06 counts the classes apart and labels every item; the old `startswith('proposal:')` heuristic is gone. The released inventory is built through the **preserved** `released_report_rows()` and carried as `released_inventory_provenance`. `questionnaire_stability()` reports a later Stage-4 change as `QUESTIONNAIRE_CHANGED_AFTER_PUBLICATION`. Live release `d90251ff…`: 11 released questions, 4 permanent objectives, stable true; a dropped identity flips it false. 31 tests. |
| F07 | Incomplete measurement-readiness | **PASS (verified)** | `_measurement_inventory()` now binds each released slot to the snapshot's **own** release, question version and integrity digest before accepting it, and assigns one of nine states (`UNMEASURED`, `OUTDATED`, `MEASUREMENT_FAILED`, `NOT_SHOWN`, `NOT_ESTIMABLE`, `WITHHELD`, `MEASURED`, `VERIFIED`, `REPORT_ADMITTED`). Live: 11 released, 1 inventoried (`NOT_SHOWN`, identity ok, integrity ok), 10 unmeasured, `complete` false. 19 tests. |
| F08 | Development-specific report UI | **PASS (corrected and verified)** | `_q01PreviewSection` now refuses itself (`if (!syntheticPreviewEnabled) return const [];`) and its mount pairs the fixture with the gate, so a future caller cannot leak a synthetic chart into the report. Gate: compile-time flag + dev build + local origin. `dart analyze lib test` clean; 6 new Dart tests; full Dart suite 54 passed. |
| F09 | Dynamic question inventory | **PASS (preserved and regression-run)** | `released_report_rows()` is byte-identical (`git diff` empty); its ordering and refusal behaviour are now exercised indirectly through `build_inventory()` and directly by its own tests, all passing. |
| F10 | EE-01 adaptive routing replay | **PARTIALLY_VERIFIED** | P01–P05 verified through the existing fixtures (CP-R07 / `12_…md`): screen-out, conditional branching, question skipping, early completion, normal completion all replayed with persisted traces (`adaptive_pattern_evidence.json`); 65 fixture tests pass. What remains is the live EE-01 replay over a fresh campaign (CP-R08/CP-R09). |

## Files changed in this session

| File | Reason |
|---|---|
| `backend/src/sitewise/services/cq_collection_state_service.py` | F05: release-derived screening slot replaces the fixed `Q01` join. F07: release-level measurement inventory replaces the single-snapshot predicate; new `measurement_inventory` in progress output. CP-R02: `scientific_evidence_accepted` and `findings_authorized` read the release-level derivation; inventory carries per-slot `authority`. |
| `backend/src/sitewise/services/cq_production_authority.py` | F01: `objective_registry_key()` normalises `O01`→`O1`; `derived_report_mapping()` builds the mapping from the published release and the objective registry; `require_report_mapping()` gains the narrow fallback. |
| `backend/src/sitewise/api/v1/customer_questionnaire.py` | F01/F02: the question-charts envelope admission is computed from its own rows (`ADMITTED` / `PARTIAL` / `HELD` / `NO_RELEASED_QUESTION_ADMITTED`) instead of the unconditional `HELD` literal at line 1726. |
| `backend/src/sitewise/services/ee01_measurement_metadata.py` | CP-R02: `derive_authority()` added; `_project()` derives `authority`, `scientific_acceptance`, `report_authorization` and `scientific_gaps` instead of asserting them. |
| `backend/src/sitewise/services/ee01_service.py` | CP-R02: snapshot metadata authority and gaps derived from the snapshot's own counts and MEASUREMENT event. `_store_held_context` deliberately unchanged — the explanation engine refuses any other authority. |
| `backend/tests/test_cq_collection_progress.py` | Stub campaign now carries `release_id`; `_measurement_inventory` stubbed. No assertion weakened. |
| `backend/tests/test_release_derived_diagnostics.py` | **New.** 19 tests covering screening resolution, inventory completeness and the nine per-slot measurement states. |
| `backend/tests/test_ee01_authority_derivation.py` | **New (CP-R02).** 9 tests pinning the authority ladder: no promotion without its own evidence. |
| `backend/tests/test_report_mapping_derivation.py` | **New (CP-R03).** 13 tests pinning the derived mapping: alias normalisation, no-section refusal, fallback only on `_AUTHORIZATION_REQUIRED`. |
| `backend/src/sitewise/project1/a10_registers.py` | **New (CP-R03, F03).** The adoption-loading path `AdmissionEvaluator` never had: D-01 claim register, D-02 suppression policy, **D-03 reportable sections**, readiness, `production_evaluator()`. |
| `backend/src/sitewise/project1/a10_gates.py` | CP-R03 §5.2: name the availability and render-status vocabularies; gate `category`/`rationale`/`corrected_reference` (7-way taxonomy over all 24 identities); `Section.availability_state` separated from `adopted_report_status`; `admissibility`, `admission_defects()`, `substantive_/defective_gates_for_section()`, `adopted_report_status_map()`, `canonical_section_ids()`, `render_statuses()`, `reload_sections()`, `by_category` in `counts()`. |
| `backend/src/sitewise/project1/a10.py` | CP-R03 §5.2: `refusal_status()`; new `A10_GATE_REFERENCE_UNDEFINED` (REFUSED); C4 tests availability, not a render status; C5 splits real gates from incorrect references; new C5b D-03 check; docstring records both corrections. |
| `backend/src/sitewise/core/config.py` | Four optional A10 adoption settings declared (now six: D-03 path + pin). Paths only — no table, no column, no migration. |
| `backend/src/sitewise/services/report_composition.py` | `adoption` parameter; the composed document's `admission` block now states *why* nothing was admitted, separating an absent decision from an unreadable one. **F06:** `summarise_additional()` annotates every Section B item with its provenance and counts permanent / approved-additional / proposal-reference objectives apart (the old `startswith('proposal:')` total is gone); Section 06 carries a `provenance` block; decision-register rows carry `objective_provenance`. |
| `backend/src/sitewise/services/report_inventory_provenance.py` | **New (F06).** Pure classification of objective provenance (permanent / approved-additional / proposal-reference / unresolved) and question provenance (released / confirmed / research-design); `build_inventory()` (derives from the published release through the preserved `released_report_rows()`); `questionnaire_stability()` (a later Stage-4 change is reported, not absorbed). |
| `backend/src/sitewise/services/report_decision_register.py` | F06: every register objective carries `objective_provenance`; `_counts()` separates permanent from approved-additional objectives. |
| `backend/src/sitewise/services/report_additional_research.py` | F06: the restored-sources register objectives carry `objective_provenance`. |
| `backend/tests/test_report_inventory_provenance.py` | **New (F06).** 31 tests pinning the two provenance axes, the inventory projection, and Stage-4 stability. |
| `backend/reports/report_module_integration_test_v5/tools/verify_f06_provenance.py` | **New (F06).** Read-only live verification of the catalogue, the release manifest inventory and stability. |
| `backend/src/sitewise/services/cq_collection_state_service.py` | CP-R00H #15: `real_reportable` requires at least one valid submitted respondent; access unchanged. |
| `backend/src/sitewise/project1/explanation_context.py` | CP-R00H #17: the two model-identity comparisons read `provider.MODEL` instead of restating the literal. |
| `backend/src/sitewise/api/v1/ee01_explanation.py` | CP-R00H #16/#18: `ProductionV2ExplanationService.MODEL` is `provider.MODEL`, not a second copy. |
| `backend/tests/test_explanation_model_identity.py` | **New.** 4 tests — one sealed identity, and a guard against re-introducing the literal. |
| `backend/tests/test_release_derived_diagnostics.py` | CP-R00H #15: 3 tests for `real_reportable` over scope × valid responses. |
| `.gitignore` | Allowlist line for `test_explanation_model_identity.py` (and, above, `test_report_inventory_provenance.py`). |
| `backend/tests/test_a10_adoption_loading.py` | **New.** 31 tests (D-01, D-02 and the D-03 record). |
| `backend/tests/test_a10_gate_taxonomy.py` | **New (CP-R03 §5.2).** 24 tests — before this module nothing in `backend/tests` exercised the gate register or the A10 evaluator at all, which is why two structural defects could not fail a test. |
| `backend/src/sitewise/services/cq_collection_state_service.py` | CP-R03 §5.1: `report_access` / `measurement_available` / `chart_disclosure` / `finding_disclosure` / `recommendation_support` are now separate; `reasons` holds access blockers and `limitations` holds disclosure limits. The metadata and readback reads no longer depend on `computed`, so a partially measured release can still carry report context. |
| `backend/tests/test_report_access_levels.py` | **New.** 9 tests pinning the five levels, including that access never implies disclosure and that an unmet target still closes everything. |
| `backend/src/sitewise/api/v1/customer_questionnaire.py` | The fixed-item row's admission is taken from its own chart spec instead of a literal `HELD`; the synthetic preview envelope is documented as a retained constant. **F06:** the released inventory is built with `build_inventory()` (reusing `released_report_rows()` verbatim) and returned as `released_inventory_provenance`. |
| `fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart` | `_scientificAuthorityCard()` added and mounted; the block in `_participationSection` calls it. |
| `fyp_jaspr_web/lib/features/assessment/presentation/pages/assessment_report_view.dart` | CP-R10 (F08): the `_q01PreviewSection` mount is paired with `syntheticPreviewEnabled`, and the section refuses itself (`if (!syntheticPreviewEnabled) return const [];`) so no future caller can leak the synthetic Q01 fixture into a real report. |
| `fyp_jaspr_web/test/synthetic_preview_boundary_test.dart` | **New (CP-R10, F08).** 6 tests pinning `syntheticPreviewAllowed` (compile-time flag × build env × host), the closed default, the inert lookalike host, and two source-guards over the mount and the section body. |
| `backend/reports/report_module_integration_test_v5/tools/verify_adaptive_patterns.py` | **New (CP-R07).** Read-only pure-engine replay of P01–P05 through the existing fixtures; writes `adaptive_pattern_evidence.json`. No DB, no provider. |
| `backend/reports/report_module_integration_test_v5/adaptive_pattern_evidence.json` | **New (CP-R07).** Persisted outcome of 11 scenarios across the five patterns; overall `PASS`. |
| `backend/tools/prepare_dynamic_synthetic_cohort.py` | **CP-R08.** Parameterised: owner / assessment / source release / run seed / out / receipt / accounts CSV / expected counts are all required arguments; the historical seed is retired; writes require `--commit`. Fixes the reuse hazard in `03_COHORT_VERIFICATION.md` §7. |
| `backend/tests/test_report_measurement_reconciliation.py` | **New (CP-R09).** 34 tests: funnel invariant + per-item denominator + exclusive-terminal reconciliation on the synthetic Q01 fixture; 21 chart-refusal guards; explanation provenance and the no-provider-seam guard. |
| `.gitignore` | Allowlist line for `test_report_measurement_reconciliation.py` (CP-R09). |
| `.gitignore` | Three allowlist lines for the new tests (repository ignores `/backend/tests/*` and whitelists each committed test). The two lines added by the concurrent QG agent are untouched. |
| `backend/reports/report_module_integration_test_v5/` | **New.** This checkpoint set and its read-only tools. |

Not changed: every file listed in `01_CP_R00H_HARDCODING_AUDIT.md` §2 as
identified-but-open, and the eight concurrent QG files.

## Commands and results

```
SITEWISE_TEST_ISOLATION=off pytest tests/test_a10_adoption_loading.py \
  tests/test_a10_gate_taxonomy.py tests/test_report_access_levels.py \
  tests/test_report_mapping_derivation.py tests/test_release_derived_diagnostics.py \
  tests/test_cq_collection_progress.py tests/test_dynamic_progress_composition.py \
  tests/api/test_ee01_explanation.py tests/test_ee01_authority_derivation.py \
  tests/test_ee01_consent_version_binding.py tests/test_cq_collection_closure_gate.py \
  tests/test_dynamic_publication_development_scope.py \
  tests/test_cq_publication_metadata_contract.py -q
→ 164 passed, 2 warnings, exit 0

SITEWISE_TEST_ISOLATION=off pytest tests/test_report_inventory_provenance.py \
  tests/test_report_access_levels.py tests/test_report_mapping_derivation.py \
  tests/test_restored_additional_objectives.py tests/test_dynamic_progress_composition.py \
  tests/test_a10_gate_taxonomy.py tests/test_a10_adoption_loading.py \
  tests/test_release_derived_diagnostics.py tests/test_ee01_authority_derivation.py \
  tests/test_cq_collection_progress.py tools/tests/test_report_question_inventory.py -q
→ 157 passed, 2 warnings, exit 0

python reports/report_module_integration_test_v5/tools/verify_f06_provenance.py
→ catalogue 6 permanent / 7 additional, overlap []
→ release d90251ff… 11 released, by_question_provenance
  {RELEASED_QUESTION: 11, CONFIRMED_QUESTION: 0, RESEARCH_DESIGN_RECORD: 0}
→ released objective provenance {PERMANENT_OBJECTIVE: 4, …}, over O01/O04/O05/O06
→ stability {stable: true} for the release's own design; dropping one identity
  → {stable: false, code: QUESTIONNAIRE_CHANGED_AFTER_PUBLICATION, removed: [one id]}

git diff --stat backend/src/sitewise/services/report_question_inventory.py
→ (empty) — F09 function preserved untouched

SITEWISE_TEST_ISOLATION=off pytest tests/test_explanation_model_identity.py \
  tests/test_release_derived_diagnostics.py tests/test_cq_collection_progress.py -q
→ 26 passed, exit 0

SITEWISE_TEST_ISOLATION=off pytest (17 report/publication/explanation modules) -q
→ 241 passed, 2 warnings, exit 0

python -c "import sitewise.main"  (and the three model identities)
→ APP_IMPORT_OK True; identities agree: True

SITEWISE_TEST_ISOLATION=off pytest tests/test_explanation_cache.py -q
→ 5 errors, pre-existing: 'Set explicit project1_test_ disposable database names'

python -m compileall -q src/sitewise/services src/sitewise/api/v1 src/sitewise/project1
→ compile_ok

dart analyze lib   (fyp_jaspr_web)
→ No issues found!

dart analyze lib test   (fyp_jaspr_web, CP-R10)
→ No issues found!

dart test   (fyp_jaspr_web, CP-R10)
→ 54 passed (includes test/synthetic_preview_boundary_test.dart, 6 tests)

SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest \
  tests/project1/test_transition_execution.py tests/project1/test_egd_ready_set.py -q
→ 65 passed, 2 warnings, exit 0

.venv/Scripts/python.exe reports/report_module_integration_test_v5/tools/verify_adaptive_patterns.py
→ P01 PASS 3/3, P02 PASS 2/2, P03 PASS 2/2, P04 PASS 2/2, P05 PASS 2/2; overall PASS
→ adaptive_pattern_evidence.json written

SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest \
  tests/test_report_measurement_reconciliation.py -q
→ 34 passed, 2 warnings, exit 0

SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest \
  tests/test_report_measurement_reconciliation.py tests/api/test_ee01_explanation.py \
  tests/project1/test_transition_execution.py tests/project1/test_egd_ready_set.py \
  tests/test_report_inventory_provenance.py tests/test_a10_gate_taxonomy.py \
  tests/test_report_access_levels.py tests/test_release_derived_diagnostics.py -q
→ 223 passed, 2 warnings, exit 0

SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest (20-module final sweep) -q
→ 353 passed, 2 warnings, exit 0

python -c "import sitewise.main"  → APP_IMPORT_OK
python -m compileall -q src/sitewise/{services,api/v1,project1} tools/prepare_dynamic_synthetic_cohort.py
→ compile_ok

dart run jaspr_cli:jaspr build   (fyp_jaspr_web, CP-R11)
→ Built with build_runner/aot in 109s; wrote 197 outputs.
→ Completed building project to /build/jaspr.

python reports/report_module_integration_test_v5/tools/check_eligibility.py
→ view_report_available false; levels all false;
  reasons [COLLECTION_TARGET_NOT_SET, DEVELOPER_PREVIEW_EVIDENCE_NOT_REPORTABLE];
  limitations [MEASUREMENT_NOT_COMPUTED]

a10_gates.counts() / admission_readiness()
→ 24 identities; by_category {GENUINE_OWNER_POLICY_DECISION: 10,
  INCORRECT_REFERENCE: 5, EXTERNAL_INSTITUTIONAL_DEPENDENCY: 4,
  ESSENTIAL_PRODUCTION_SAFEGUARD: 3, CLAIM_SPECIFIC_RESTRICTION: 1,
  OBSOLETE_DEVELOPMENT_RESTRICTION: 1}
→ defects [G01, G03, G07, G08, G10];
  blocking_decisions [D-01, D-02, D-03, D-05..D-22]; can_admit false
```

Pre-existing failures, not caused by this session (verified: the test modules do
not import the edited services):

- `tests/api/test_expanded_property_mapping.py`, `tests/api/test_pu47_experimental_and_v3.py`,
  `tests/api/test_shap_operations.py` — collection error
  `ImportError: cannot import name '_SHAP_CACHE'`.
- `tests/test_explanation_cache.py` — 5 errors, `Set explicit project1_test_
  disposable database names before running this suite`.
- `tests/api/test_personalised_recommendations.py::test_eligibility_rejects_ineligible_properties`
- `tests/api/test_property_verification_api.py::test_decisions_are_independent_and_eligibility_requires_both`
- `tests/test_property_insights_service.py::test_unmeasured_layers_report_no_counts_rather_than_zero`

## Immediate next actions for a resuming agent

1. ~~**CP-R03 (F02 remainder)**~~ and ~~**CP-R03 (F03)**~~ and ~~**CP-R03 (F04)**~~ —
   **done this session**; see `07_…md` and `08_…md`.
2. ~~**CP-R00H**~~ — **done this session**: #15 (`real_reportable` now requires a
   valid respondent) and #16–#18 (one sealed explanation-model identity) corrected
   with tests; §3 count reconciled. Only #25 remains, under CP-R10.
3. ~~**CP-R05 (F06/F09)**~~ — **done this session**; see `10_…md`.
4. ~~**CP-R06 (F07)**~~ — **done this session**; see `09_…md`.
5. ~~**CP-R07**~~ — **done this session**: P01–P05 verified through the existing
   fixtures with persisted evidence; see `12_…md`.
6. **CP-R08** — ~~parameterise~~ **done this session** (fail-closed, dry-run
   default; see `13_…md`). **Live campaign execution is BLOCKED**: the operator
   DSN config (`var/e2e/pg18/synthetic_cohort_20261125.py`), the 60-account CSV
   and the `project1_pg18_migrated_tests@5544` cluster are all absent. No row was
   written. Unblock steps and the exact command are in `13_…md` §3.
7. **CP-R09** — ~~offline core~~ **done this session** (measurement
   reconciliation, 21 chart-refusal guards, explanation provenance; `14_…md`).
   The **live** per-question reconciliation over a fresh campaign is **BLOCKED**
   with CP-R08's environment.
8. ~~**CP-R11**~~ — **done this session**: backend 353 passed, Dart 54 passed,
   `jaspr build` completed; see `16_…md`. Owner-facing acceptance procedure in
   `15_…md`.

### Remaining work (all external to this environment)

- **Live CP-R08 / CP-R09** — restore `project1_pg18_migrated_tests@5544`, the
  operator DSN config and the 60-account CSV, then run the parameterised cohort
  tool and the per-question reconciliation.
- **Owner decisions** D-01/D-02/D-03 and D-05…D-20 — the report admission and the
  five incorrect gate references (G01/G03/G07/G08/G10).

### Blockers requiring an external decision or environment

- **CP-R08 / CP-R09 (live half):** PROJECT1 cluster on `5544`, operator DSN
  config, and the 60-account CSV must be restored before any fresh campaign can
  be prepared or executed. Not fixable from the repository alone.
- **A10 report admission:** owner decisions D-01/D-02/D-03 and D-05…D-20;
  live state is `NOT_CONFIGURED`. Claim admission remains correctly impossible.

### Constraints a resuming agent must not break

- `report_availability.*.state` (availability) and `report_render_status.statuses`
  (render status) are **different vocabularies**. Never compare one to the other;
  that unsatisfiable predicate was the F03 defect.
- `Section.reportable_with_valid_evidence` is true only for an **adopted** D-03
  render status. Availability alone must never make a section reportable.
- `A10_GATE_OPEN` is `HELD`; `A10_GATE_REFERENCE_UNDEFINED` is `REFUSED`. An
  undefined identifier must never be reported as a substantive hold.
- Every gate identity must keep a `category` from the seven-value vocabulary and a
  non-empty `rationale`.
- `ee01_report_readbacks.status` is pinned by a schema CHECK to one value; do not
  assume it can carry an authorised status without an approved migration.
- The explanation engine refuses a readback context whose `authority` is not
  `AUTHORITY_UNVERIFIED`. Do not write a verified authority there.
- `cq_release_authority_events.policy_json` is hashed into `policy_hash`; editing
  a literal in those dicts invalidates every stored event.
- `derived_report_mapping()` must never be reached for a refusal code other than
  `*_AUTHORIZATION_REQUIRED`; a revoked or expired authority must still refuse.
- The seven `cq-report-eligibility/2` requirements are additive: a new reason may
  be appended, an existing one may not be removed to make a report appear.
- A **research-design record** is never respondent evidence. Only
  `RELEASED_QUESTION` (an identity in the published release manifest) may carry a
  measurement; a permanent objective, an approved additional objective and a
  proposal reference are three different things and must never be collapsed into
  one "admitted" count.
- The reporting inventory derives from the **published release**. `O01` and `O1`
  are one objective: classify and count by canonical identity, never by raw
  spelling. Never assume one question per objective (the live release has 11
  questions over 4 permanent objectives).
- A later Stage-4 revision must not silently change an earlier published
  questionnaire. A change is reported as `QUESTIONNAIRE_CHANGED_AFTER_PUBLICATION`.

## Rollback

The session's source changes are confined to seven service/API/module files and
four test files:

```
git checkout -- backend/src/sitewise/services/cq_collection_state_service.py
git checkout -- backend/src/sitewise/services/cq_production_authority.py
git checkout -- backend/src/sitewise/services/ee01_service.py
git checkout -- backend/src/sitewise/services/ee01_measurement_metadata.py
git checkout -- backend/src/sitewise/services/report_composition.py
git checkout -- backend/src/sitewise/api/v1/customer_questionnaire.py
git checkout -- backend/src/sitewise/core/config.py
git checkout -- backend/src/sitewise/project1/a10.py
git checkout -- backend/src/sitewise/project1/a10_gates.py
rm backend/src/sitewise/project1/a10_registers.py
git checkout -- backend/tests/test_cq_collection_progress.py
rm backend/tests/test_release_derived_diagnostics.py
rm backend/tests/test_ee01_authority_derivation.py
rm backend/tests/test_report_mapping_derivation.py
rm backend/tests/test_report_access_levels.py
rm backend/tests/test_a10_adoption_loading.py
rm backend/tests/test_a10_gate_taxonomy.py
rm -r backend/reports/report_module_integration_test_v5
```

No database row was written by this session: every statement executed was a
`SELECT`, and no LLM request was dispatched. Rollback therefore has no data
component.
