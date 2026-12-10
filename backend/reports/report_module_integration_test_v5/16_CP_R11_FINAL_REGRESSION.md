# CP-R11 — Final regression and session close

**Date:** 2026-12-10 (+08:00)
**Verdict:** **PASS** for the automated regression. The live-data checkpoints
(CP-R08 execution, CP-R09 live reconciliation) remain **BLOCKED** by the missing
operator environment, and the report admission remains an **owner act**.
**Rows written this session:** none. **Provider requests dispatched:** none.

---

## 1. Backend regression

```
SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest \
  tests/test_a10_adoption_loading.py tests/test_a10_gate_taxonomy.py \
  tests/test_report_access_levels.py tests/test_report_mapping_derivation.py \
  tests/test_release_derived_diagnostics.py tests/test_cq_collection_progress.py \
  tests/test_dynamic_progress_composition.py tests/api/test_ee01_explanation.py \
  tests/test_ee01_authority_derivation.py tests/test_ee01_consent_version_binding.py \
  tests/test_cq_collection_closure_gate.py tests/test_dynamic_publication_development_scope.py \
  tests/test_cq_publication_metadata_contract.py tests/test_report_inventory_provenance.py \
  tests/test_explanation_model_identity.py tests/test_report_measurement_reconciliation.py \
  tests/test_restored_additional_objectives.py tests/project1/test_transition_execution.py \
  tests/project1/test_egd_ready_set.py tests/test_publication_requirements_v2.py -q
→ 353 passed, 2 warnings, exit 0
```

Additional structural checks:

```
.venv/Scripts/python.exe -c "import sitewise.main"
→ APP_IMPORT_OK

.venv/Scripts/python.exe -m compileall -q src/sitewise/services src/sitewise/api/v1 \
  src/sitewise/project1 tools/prepare_dynamic_synthetic_cohort.py
→ compile_ok
```

---

## 2. Frontend regression

```
cd fyp_jaspr_web
dart analyze lib test
→ No issues found!

dart test
→ 54 passed (includes test/synthetic_preview_boundary_test.dart)

dart run jaspr_cli:jaspr build
→ Built with build_runner/aot in 109s; wrote 197 outputs.
→ Completed building project to /build/jaspr.
```

---

## 3. Deliverable set (this session)

| # | Document | Checkpoint |
|---|---|---|
| 00 | `00_CP_R00_ENVIRONMENT.md` | environment and baseline |
| 01 | `01_CP_R00H_HARDCODING_AUDIT.md` | hardcoding audit A–J |
| 02 | `02_CP_R01_REPORT_ACCESS_INVENTORY.md` | report dependency inventory |
| 03 | `03_COHORT_VERIFICATION.md` | 60-account cohort identity/sufficiency |
| 04 | `04_CP_R02_PRODUCTION_MEASUREMENT_AUTHORITY.md` | measurement authority (F02) |
| 05 | `05_CP_R03_F01_REPORT_MAPPING.md` | report mapping (F01) |
| 06 | `06_CP_R04_SCREENING.md` | screening resolution (F05) |
| 07 | `07_CP_R03_F03_F04_ADMISSION_AND_CONTROLS.md` | admission + controls (F03/F04) |
| 08 | `08_CP_R03_F03_GATE_TAXONOMY_AND_REFUSAL_SEMANTICS.md` | gate taxonomy |
| 09 | `09_CP_R06_F07_MEASUREMENT_INVENTORY_VERIFICATION.md` | measurement inventory (F07) |
| 10 | `10_CP_R05_F06_F09_PROVENANCE_AND_RELEASED_INVENTORY.md` | provenance (F06/F09) |
| 11 | `11_CP_R10_F08_SYNTHETIC_PREVIEW_BOUNDARY.md` | synthetic preview boundary (F08) |
| 12 | `12_CP_R07_ADAPTIVE_PATTERNS.md` | adaptive patterns P01–P05 |
| 13 | `13_CP_R08_PARAMETERISATION_AND_BLOCKED_EXECUTION.md` | cohort parameterisation + blocker |
| 14 | `14_CP_R09_MEASUREMENT_CHART_EXPLANATION.md` | measurement/chart/explanation |
| 15 | `15_MANUAL_PRODUCTION_ACCEPTANCE_PROCEDURE.md` | owner acceptance procedure |
| 16 | `16_CP_R11_FINAL_REGRESSION.md` | this document |
| — | `CHECKPOINT.md` | register, matrix, rollback |
| — | `cohort_evidence.json`, `adaptive_pattern_evidence.json` | persisted evidence |
| — | `tools/verify_cohort.py`, `check_eligibility.py`, `verify_f06_provenance.py`, `verify_adaptive_patterns.py` | read-only verification tools |

---

## 4. F01–F10 final matrix

| Ref | Status |
|---|---|
| F01 report mapping | PARTIALLY_VERIFIED (implemented) — derived mapping, 13 tests |
| F02 measurement authority | PARTIALLY_VERIFIED (core implemented) — derived authority, 9 + 9 tests |
| F03 A10 report admission | PARTIALLY_VERIFIED (code gap closed) — taxonomy + D-03 reachable; live `NOT_CONFIGURED`, owner acts outstanding |
| F04 controls mounting | PASS |
| F05 screening | PASS |
| F06 provenance | PASS |
| F07 measurement inventory | PASS |
| F08 synthetic preview boundary | PASS |
| F09 dynamic question inventory | PASS (preserved + regression) |
| F10 EE-01 adaptive routing replay | PARTIALLY_VERIFIED — P01–P05 verified (fixtures); live replay blocked with CP-R08 |

---

## 5. Checkpoint verdicts

| Checkpoint | Verdict |
|---|---|
| CP-R00 environment | PASS |
| CP-R00H hardcoding audit | PASS (all corrections; #25 → CP-R10) |
| CP-R01 dependency inventory | PARTIALLY_VERIFIED |
| CP-R08 cohort identity | PASS (identities) / FAIL (sufficiency) |
| CP-R02 measurement authority | PARTIALLY_VERIFIED |
| CP-R03 A10 admission + F01/F04 | PARTIALLY_VERIFIED |
| CP-R04 screening | PASS |
| CP-R06 measurement inventory | PASS |
| CP-R05 provenance | PASS |
| CP-R10 synthetic preview boundary | PASS |
| CP-R07 adaptive patterns | PASS |
| CP-R08 parameterisation / fresh cohort | parameterisation PASS · execution BLOCKED |
| CP-R09 measurement/chart/explanation | PASS (offline core) · live BLOCKED |
| CP-R11 final regression | PASS |

---

## 6. What remains genuinely open

1. **Live CP-R08/CP-R09** — restore the PROJECT1 cluster (`5544`), the operator
   DSN config and the 60-account CSV, then run the parameterised cohort tool and
   the reconciliation. The code is ready; the environment is not.
2. **Owner decisions** D-01/D-02/D-03 and D-05…D-20 — the report admission and the
   five incorrect gate references. These are owner acts by design; the code makes
   them reachable but never fabricates them.
3. **No claim is made** that the report currently admits a finding, that a fresh
   campaign was executed, or that any synthetic figure is a fielded measurement.

---

## 7. Change surface and rollback

Source changes are confined to the files listed in `CHECKPOINT.md` "Files changed
in this session" and its rollback block. Two tracked files outside this session's
surface appear modified and are **not** touched here:

- `backend/var/llm_campaign/budget_state.json` — the concurrent QG agent's AR-LT
  budget ledger (entries stamped 2026-12-09/10).
- the concurrent QG agent's eight files (`confirmed_routing_policy.py`,
  `legacy_qg_generation.py`, `qg_v7_execution.py`, the two `fyp_mobile_app` files,
  and others) — preserved untouched.

No database row was written and no provider request was dispatched by this
session: every statement executed was a `SELECT`, every test ran against
in-memory fixtures, and the frontend build is a local artefact.
