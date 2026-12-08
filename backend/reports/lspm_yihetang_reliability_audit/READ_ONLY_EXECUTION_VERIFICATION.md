# READ_ONLY_EXECUTION_VERIFICATION

**Audit:** LSPM Yihetang reliability investigation (property 11992)
**Date:** 2026-12-07
**Status:** `READ_ONLY_AUDIT_COMPLETED_AWAITING_OWNER_REVIEW`

This file records the proof that the investigation changed nothing outside its own audit directory.

---

## 1. Repository state

### 1.1 Before and after

| Item | At audit start | At audit end | Match |
|---|---|---|---|
| Branch | `merge_jed_branch_2` | `merge_jed_branch_2` | ✅ |
| HEAD commit | `0baec68d4d57dd144553a492ddf5338172518c24` | `0baec68d4d57dd144553a492ddf5338172518c24` | ✅ |
| `git status --porcelain` lines | 399 | 399 | ✅ |
| `git status --porcelain` content | — | byte-identical to the start snapshot | ✅ |
| `git diff --stat` | 236 files, 6,987 insertions, 2,490 deletions | identical | ✅ |
| Git index | untouched | untouched | ✅ |
| Stash list | untouched | untouched | ✅ |

`diff` of the start snapshot against the end snapshot returned exit code **0** with no output. The pre-existing dirty working tree (236 modified files, ~110 untracked entries) was present before the audit and is unchanged.

Snapshots:
- `evidence/git_status_initial.txt` (399 lines, captured before any analysis)
- `evidence/git_head_initial.txt`

The only new path in the working tree is the audit directory itself:

```
?? backend/reports/lspm_yihetang_reliability_audit/
```

### 1.2 No source file was edited

Every analysis was performed by new scripts under `backend/reports/lspm_yihetang_reliability_audit/evidence/`, executed with `backend/.venv/Scripts/python.exe`. No file under `backend/src/`, `backend/tests/`, `backend/tools/`, `backend/scripts/`, `backend/migrations/`, `fyp_jaspr_web/`, `fyp_mobile_app/` or `shared_logic/` was written, moved or deleted.

No `git add`, `git commit`, `git checkout`, `git switch`, `git reset`, `git stash` or `git push` was executed.

---

## 2. Model artifacts

Re-hashed after all analysis completed:

| File | SHA-256 (before = after) |
|---|---|
| `backend/src/sitewise/ml/Expanded64_v2.joblib` | `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4` |
| `backend/var/configuration_consolidation/reference/backend/src/sitewise/ml/Expanded64_v2.joblib` | `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4` |
| `backend/ml_reference/glsm_shared/SHAP_Background_PU_64.csv` | `91f1d442d4921f1b80de51665128260013dfda7030af5724e8bdc714462dc519` |
| `backend/src/sitewise/ml/frozen_pu_shap_background.json` | `491df92d985a2f8d4e5749bdfc42767941f349ec039421eac3bfc000912c7e73` |

The deployed artifact hash equals `GENERAL_MODEL_SHA256` in `model_loader.py` and `artifact_sha256` in `MODEL_REGISTRY.json`. The SHAP background hash equals the `background_sha256` recorded in `fyp.ml_explanation_cache` for every cached explanation.

**No artifact was re-saved, replaced, recompressed or re-fitted.** All inference used `joblib.load` into memory.

---

## 3. Datasets

| File | SHA-256 (before = after) |
|---|---|
| `backend/ml_reference/expanded_pu_64_2026_11_15/SiteWise_PU_1796_Expanded_Observed.csv` | `556a9808bd658a2ee974ae4dc224f391723fec614830e366fb152829c856d083` |
| `backend/data/final_datasets/SiteWise_Location_Suitability_Dataset.csv` | `655e086bb110711b2c9df3b1d1b58505a9cccc2e6001105d455be688d837d164` |

Both were opened read-only with pandas. No file in `backend/data/` or `backend/ml_reference/` was written.

**No model was trained or retrained.** The audit deliberately avoided fitting a classifier even for verification: dataset-to-artifact provenance was tested by recomputing the artifact's own stored `SimpleImputer.statistics_` and `StandardScaler.mean_/scale_` from the CSV, which is a statistic, not a fit.

---

## 4. Database

All sessions used:

```python
conn.set_session(readonly=True, autocommit=True)
```

PostgreSQL then rejects any write at the server, not merely at the client. Verified with `SHOW transaction_read_only` → `on`.

Server: PostgreSQL 18.4, database `Final_Location_Analysis`, `localhost:5432`.

### 4.1 State after the audit

| Object | Value |
|---|---|
| `fyp.property_geospatial_features` rows | 815 |
| `fyp.property_geospatial_features` property-id md5 | `3b34bef866121c43329205b21100eb42` |
| `fyp.rental_properties` rows | 824 |
| `fyp.catalogue_properties` rows | 814 |
| `fyp.property_enrichment_category` rows | 8,146 |
| `fyp.ml_explanation_cache` rows | 10 |
| Property 11992 stored score | `0.08741093050482532` (unchanged) |
| Property 11992 `pu_inference_snapshot` md5 | `41c147716c7934df324a33a6b5590cd6` |
| Property 11992 `expanded64_measurements` md5 | `13169a497850f40bf4f150e321661ca9` |

### 4.2 Operations performed

Only `SELECT` statements. Specifically **not** executed:

- no `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `MERGE`
- no `CREATE`/`ALTER`/`DROP` of tables, views, indexes or schemas
- no migration, no `alembic upgrade`
- no `ANALYZE`/`VACUUM`
- no property enrichment trigger
- no prediction persistence
- no cache invalidation
- no recommendation regeneration
- no call to `_save_expanded_prediction`, `expanded_scores_many` persistence paths, `explain_prediction` persistence paths, or `store_ready`

---

## 5. External calls

- No paid API request was made.
- No cloud LLM request was made.
- No package was installed or upgraded (`pip`, `uv`, `npm`, `dart pub` were never invoked).
- No network fetch of model or data resources occurred.

The only imports beyond the pre-existing environment were from the repository itself (`sitewise.*`) and the already-installed `joblib`, `numpy`, `pandas`, `psycopg2`, `shap`, `scipy`, `sklearn`.

---

## 6. What was created

Everything new lives under `backend/reports/lspm_yihetang_reliability_audit/`:

**Deliverables**

| File |
|---|
| `LSPM_YIHETANG_ROOT_CAUSE_REPORT.md` |
| `MODEL_ARTIFACT_AND_PREDICTION_VERIFICATION.json` |
| `YIHETANG_64_FEATURE_SHAP_ANALYSIS.csv` |
| `TRAINING_DISTRIBUTION_COMPARISON.csv` |
| `FEATURE_CORRELATION_MATRIX.csv` |
| `FEATURE_CORRELATION_SPEARMAN_MATRIX.csv` |
| `FEATURE_CORRELATION_TOP_PAIRS.csv` |
| `FEATURE_VIF.csv` |
| `FEATURE_REDUNDANCY_FINDINGS.md` |
| `MODEL_COEFFICIENT_ANALYSIS.csv` |
| `TRAINING_SERVING_PARITY_MATRIX.csv` |
| `COMPARABLE_PROPERTY_ANALYSIS.csv` |
| `PREDICTION_SENSITIVITY_RESULTS.json` |
| `MODEL_RELIABILITY_RECOMMENDATIONS.md` |
| `READ_ONLY_EXECUTION_VERIFICATION.md` (this file) |

**Supporting evidence** (`evidence/`)

| File | Purpose |
|---|---|
| `git_status_initial.txt`, `git_head_initial.txt` | pre-audit repository snapshot |
| `phase_a_verify.py`, `phase_a_output.json` | artifact identity + independent inference |
| `phase_ce_provenance.py`, `phase_ce_output.json` | dataset-to-artifact provenance |
| `phase_bde_analysis.py`, `phase_bde_summary.json` | feature/SHAP, correlation, coefficient tables |
| `phase_d_multicollinearity.py`, `phase_d_multicollinearity.json` | VIF, rank, conditioning |
| `phase_f_parity.py` | training-serving drift |
| `phase_gi_sensitivity.py`, `phase_g_shap_reliability.json` | SHAP stability + 25 sensitivity tests |
| `phase_h_comparables.py`, `phase_h_comparables.json` | comparable-property investigation |

Every script is reproducible: run it with `backend/.venv/Scripts/python.exe` from `backend/` and it regenerates the corresponding output deterministically (the SHAP stability runs are seed-pinned).

---

## 7. Limitations recorded

| Limitation | Reason |
|---|---|
| The artifact's exact training matrix could not be inspected | `Expanded64_v2_training.csv` is absent from the repository; the nearest committed dataset fails the imputer-median provenance test (documented in the root-cause report §4.4). No dataset was fabricated to fill the gap. |
| The stored explanation could not be reproduced bit-for-bit | `PermutationExplainer` runs without a persisted seed; five seeded re-runs are reported instead of a single "correct" answer. |
| No new model was trained | Prohibited by the task. Historical ablation results were read from `Expanded_PU_Training_Results.json` rather than recomputed. |
| Feature-space comparability is descriptive | Comparable properties were selected by explicit geographic and standardised-feature distance, not by score; no significance test is claimed for the cohort comparisons. |

---

## 8. Confirmation

> **No existing source code, database record, schema, view, migration, model artifact, training dataset, SHAP background dataset, cache entry or Git state was changed.**
>
> The only writes were new files inside `backend/reports/lspm_yihetang_reliability_audit/`.
>
> Final status: **`READ_ONLY_AUDIT_COMPLETED_AWAITING_OWNER_REVIEW`**
