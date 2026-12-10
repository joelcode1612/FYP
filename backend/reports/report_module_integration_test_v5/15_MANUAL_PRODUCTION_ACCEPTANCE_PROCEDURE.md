# Manual entrepreneur-side production acceptance procedure

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Prepared:** 2026-12-10 (+08:00)
**Applies to:** the Report Module integration on branch `merge_jed_branch_2`
**Purpose:** the exact, ordered steps a human owner/operator performs to accept the
report module in production. Nothing here is executed by the automated session;
every step that writes data or adopts a policy is an explicit human act.

> The automated session delivered the **code and evidence**; it did **not**
> manufacture an admission, an adoption or a measurement. This procedure is the
> boundary between "the code is correct" and "the owner has accepted it".

---

## 0. Preconditions

| # | Precondition | How to confirm |
|---|---|---|
| P1 | Branch `merge_jed_branch_2` at or after baseline `0457b935` (`test_V5`) | `git log -1 --oneline` |
| P2 | The PROJECT1 cluster is up: `project1_pg18_migrated_tests` on `127.0.0.1:5544` | `pg_isready -p 5544` (or a `SELECT current_database(),inet_server_port()`) |
| P3 | Operator DSN config present (`var/e2e/pg18/synthetic_cohort_20261125.py`, `OPERATOR_DSN`) | file exists, never logged |
| P4 | The 60-account cohort CSV is present | cohort `SELECTED_ACCOUNTS.csv` |
| P5 | Backend suite green | §1 below |
| P6 | Frontend green | §2 below |

Steps P2–P4 are **currently unmet** in this environment (see
`13_CP_R08_PARAMETERISATION_AND_BLOCKED_EXECUTION.md` §3); they must be restored
before any live acceptance step can run.

---

## 1. Backend acceptance (automated, no data written)

```bash
cd backend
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
```

**Expected:** `353 passed` (recorded this session). Any failure blocks acceptance.

Read-only live verification (also no writes):

```bash
.venv/Scripts/python.exe reports/report_module_integration_test_v5/tools/verify_cohort.py
.venv/Scripts/python.exe reports/report_module_integration_test_v5/tools/verify_f06_provenance.py
.venv/Scripts/python.exe reports/report_module_integration_test_v5/tools/verify_adaptive_patterns.py
.venv/Scripts/python.exe reports/report_module_integration_test_v5/tools/check_eligibility.py
```

---

## 2. Frontend acceptance (automated, no data written)

```bash
cd fyp_jaspr_web
dart analyze lib test      # expected: No issues found!
dart test                  # expected: 54 passed
dart run jaspr_cli:jaspr build   # expected: Completed building project to /build/jaspr
```

---

## 3. Fresh cohort preparation and execution (requires P2–P4)

```bash
cd backend
# 3a. Dry run first — prints the resolved plan and writes nothing.
python tools/prepare_dynamic_synthetic_cohort.py \
  --owner <owner-uuid> --assessment <assessment-uuid> \
  --source-release <adopted-release-uuid> \
  --run-seed sitewise:<day>:<label> \
  --out var/report_module_v1_cohort \
  --receipt "REPORT-MODULE-PRODUCTION-INTEGRATION-V1 fresh cohort"
# 3b. Re-run with --commit once the plan is approved.
# 3c. Execute the 60 sessions through the CQ API / SyntheticExecutionService.
# 3d. Reconcile the campaign chain read-only:
python reports/report_module_integration_test_v5/tools/verify_cohort.py
```

**Acceptance facts to record:** new campaign id (≠ `a8cf9ac8…`), new release id,
run id, 60 sessions, per-question Q/S/A/V, and the report reachability.

**Do not** reuse campaign `a8cf9ac8…` or modify its rows; the parameterised tool
refuses the retired seed that owns it.

---

## 4. Owner policy decisions (the human admissions)

The report cannot admit a claim until the owner adopts the governing decisions.
Live state is currently `NOT_CONFIGURED` for D-01/D-02/D-03. For each decision,
the owner reviews the referenced artefact and adopts it explicitly:

| Decision | Subject | Where the owner acts |
|---|---|---|
| D-01 | Claim register (which claims may ever be asserted) | the A10 claim register artefact; adopted via the pinned path + SHA-256 |
| D-02 | Suppression policy (privacy controls) | the A10 suppression-policy artefact |
| D-03 | Reportable sections (which sections may become `REPORTABLE_WITH_VALID_EVIDENCE`) | `project1_a10_reportable_sections_path` + pin |
| D-05 … D-20 | The remaining gate identities (contract-intent decisions) | `a10_gates.counts()` names them; five have no `approval_gate_matrix` row |

Five gate identities (G01/G03/G07/G08/G10) are **incorrect references** — the
contract never defines them. They cannot be "adopted" into existence; the owner
must either correct the reference or record them as obsolete.

> Do **not** simply change `AUTHORITY_UNVERIFIED` to `AUTHORITY_VERIFIED`, and do
> **not** adopt a decision to make a report appear. An adoption is an owner act
> with a rationale, recorded and pinned.

---

## 5. Report acceptance checks (after §3–§4)

| Check | Expected |
|---|---|
| Report opens for the assessment | reachable when measurement authority + admission are satisfied |
| `report_availability` states | read from the **availability** vocabulary only |
| `report_render_status` | a section is `REPORTABLE_WITH_VALID_EVIDENCE` only when an adopted D-03 status says so |
| Chart lines | `HELD` until an admission decision authorises the slot; never `RENDERABLE` without it |
| Explanation | candidate only; `authority = CANDIDATE_UNVERIFIED`; `report_release_authorized = False` |
| Provenance | permanent objectives, admitted additional objectives, proposal references and research-design records are counted **apart**, never collapsed |

---

## 6. Sign-off

The owner records: date, decision ids adopted (with pins), the campaign/release
ids used, the acceptance-check results, and any accepted limitation. The
automated session's verdicts (see `CHECKPOINT.md`) are inputs to this act, not a
substitute for it.
