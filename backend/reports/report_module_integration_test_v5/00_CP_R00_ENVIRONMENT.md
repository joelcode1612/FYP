# CP-R00 — Environment and baseline verification

**Session:** `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
**Verdict:** `PASS`
**Recorded:** 2026-12-10 05:26 (+08:00)

This checkpoint records the state the session started from. No file, database
row or provider request was modified to produce it.

## 1. Repository state

| Item | Value |
|---|---|
| Workspace | `C:\Users\Lenovo\AndroidStudioProjects\FYP` |
| Branch | `merge_jed_branch_2` |
| HEAD | `0457b935` — `test_V5` |
| Baseline SHA required by the specification | `0457b93522a49a751cca45e8b3c669b60a5c968f` — **matches HEAD** |
| Previous commit | `ca85a879` — CQ availability derivation, `cq_runtime_enabled` retirement, deferred-research gate removal |

### 1.1 Working tree at session start

Eight tracked files were already modified by a concurrent agent (QG generation
scope and retry recovery). They are **out of scope and preserved untouched**:

```
M  .gitignore
M  backend/src/sitewise/api/v1/qg_v7_generation.py
M  backend/src/sitewise/services/qg_generation_scope.py
M  backend/src/sitewise/services/qg_generation_status.py
M  backend/src/sitewise/services/qg_v7_execution.py
M  fyp_jaspr_web/lib/features/assessment/application/stage4_development_notifier.dart
M  fyp_jaspr_web/lib/features/assessment/data/qg_generation_api.dart
M  fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart
```

Untracked at session start: `backend/tests/test_dynamic_publication_development_scope.py`,
`backend/tests/test_qg_recovery_acknowledgement.py`, `tmp/cp06/`.

### 1.2 Prior-session checkpoint artefacts

No checkpoint directory existed for this session identifier. `backend/reports/`
contained only earlier, differently-named sessions. This session therefore
starts CP-R00 and CP-R01 from source, using the owner-supplied reference
identifiers rather than inherited conclusions.

## 2. Runtime and configuration

| Item | Observed value |
|---|---|
| Python | `backend/.venv` (3.11 target) |
| PostgreSQL server | 18.4 |
| Application database | `Final_Location_Analysis` on `localhost:5432` |
| Login principal | `postgres` (superuser login; per-service principals are entered with `SET LOCAL ROLE`) |
| Base tables in `public`, `project1`, `project1_ai` | 233 |
| Backend process | not running at session start |
| Flutter web | not running at session start |

Connection identity is recorded without credentials. `backend/.env` holds a
plaintext publication credential; it is gitignored and was not read into any
report, log or test fixture.

### 2.1 Service principals declared by the code

| Principal | Used by |
|---|---|
| `p1_m2_runtime` | M2 session factory |
| `p1_cq_publisher` | publication connection |
| `p1_ee01_runtime` | CQ collection state and EE-01 measurement |
| `sitewise_e2e` | routing design |
| `p1ai_runtime` | explanation result store |

Actual grants were not assumed from role names; the failure mode recorded by the
previous session (`p1_m2_runtime` receiving `permission denied for schema
project1` on `routing_design_candidates`) is treated as the expected baseline and
routing probes use a plain `DATABASE_URL` connection instead.

## 3. Schema preflight

All 49 tables named in the specification exist. Verified by
`information_schema.tables`, not by migration files:

- **Group A** `m2_assessments`, `m2_assessment_links`, `m2_business_contexts`,
  `m2_qg_v7_runs`, `m2_qg_v7_questions`, `m2_qg_v7_pool_decisions`,
  `m2_qg_authorizations`, plus the four legacy `m2_bdj_*` / `m2_qg_candidate*`
  tables — all present in `public`.
- **Group B** `routing_design_candidates`, `routing_design_rules`,
  `routing_design_events` — all present in `project1`.
- **Groups C–E** publication, respondent execution and EE-01 tables — all present
  in `public`.
- **Group F** `explanation_results`, `explanation_result_validations` — present in
  `project1_ai`.
- **Group G** the seven `cq_synthetic_*` tables — all present in `public`.

Column-level corrections discovered during preflight (the specification's table
inventory is a scope, not a schema description):

| Table | Assumption that does not hold |
|---|---|
| `m2_assessments` | has no `status` column; lifecycle is `revision` / `confirmed_revision` |
| `cq_sessions` | state column is `state`, not `status` |
| `cq_participants` | respondent column is `respondent_user_id`, not `user_id` |
| `cq_synthetic_import_runs` | primary key is `run_id`, not `id` |
| `cq_synthetic_cases` | no `campaign_id`; join through `cq_sessions` |
| `cq_manifest_releases` | no `campaign_id`; the campaign points at the release |

## 4. Concurrent-agent boundary

| Boundary | Rule applied |
|---|---|
| QG working-tree files | not edited, not stashed, not reverted |
| `tmp/cp06/` scripts | read only, not executed |
| Branch history | no commit, no rebase, no amend |
| Database writes | none in CP-R00; all statements were `SELECT` |

## 5. Findings

1. The baseline is exactly `test_V5`; no drift from the specified SHA.
2. The working tree carries a concurrent agent's QG work. It is unrelated to the
   report module and was preserved.
3. No session checkpoint existed, so nothing from F01–F10 can be reported as
   inherited work.
4. Three test modules fail at collection for a pre-existing reason unrelated to
   this session: `tests/api/test_expanded_property_mapping.py`,
   `tests/api/test_pu47_experimental_and_v3.py`, `tests/api/test_shap_operations.py`
   (`ImportError: cannot import name '_SHAP_CACHE' from
   sitewise.services.recommendation_generation_service`). They are excluded from
   targeted runs and recorded as pre-existing.

## 6. Next checkpoint

CP-R00H (hardcoding audit) and CP-R01 (report dependency inventory).
