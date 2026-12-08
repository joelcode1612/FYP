# Backward Compatibility Report

Task: descriptive model naming standardisation only.
Branch: `merge_jed_branch_2`
Commit inspected: `0baec68d4d57dd144553a492ddf5338172518c24`

---

## 1. Preserved without change

| Contract | Preserved value / decision |
|---|---|
| LSPM artifact filename | `Expanded64_v2.joblib` |
| LSPM artifact bytes / checksum | `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4` |
| LSPM feature order and count | 64, unchanged |
| LSPM preprocessing / imputation | Unchanged; loader still reads the artifact's own fitted imputer |
| LSPM prediction behaviour | Verified equivalent on fixed inputs |
| CLSM artifact filenames | Four `SiteWise_*_PU_RESEARCH_ONLY.joblib` files unchanged |
| CLSM feature count / order | 54, unchanged |
| CLSM research-only restriction | Unchanged; not added to PPRE |
| PPRE calibration artifact | `recommender_v3.joblib`, checksum `74fe71c37acbeeb4afcab6d0b42387c973487775cd0166ea3d1206eeed70dc43` |
| PPRE version string | `sitewise_rule_based_5q_dosm_v3_2026_11_11` |
| PPRE formula | `0.70 × location + 0.30 × preference`, unchanged |
| PPRE component weights | Q4 dynamic weights and baseline weights unchanged |
| Preference compatibility | v1/v2/v3 mapping unchanged |
| Missing-data policy | `exclude_and_renormalise`, unchanged |
| Database tables/columns | No migration or DDL executed |
| `expanded64_measurements` JSON storage | Unchanged |
| `expanded64_*` queue categories | Unchanged |
| Calculation version identifiers | Unchanged |
| API request/response fields | No field removed or renamed |
| Persisted predictions | Not rewritten |
| Cached SHAP explanations | Not invalidated or rewritten |
| Recommendation batches | Not regenerated |
| Historical datasets/artifacts | Not deleted or moved |
| Authorization / verification controls | Not touched |

---

## 2. Additive changes only

| File | Change | Compatibility effect |
|---|---|---|
| `backend/src/sitewise/ml/model_naming.py` | New constants and aliases | No runtime behaviour; import-only |
| `backend/src/sitewise/ml/model_loader.py` | `GENERAL_MODEL_DESCRIPTIVE_NAME` now built from `LSPM` | String value remains `Location Suitability Prediction Model (LSPM)` |
| `backend/src/sitewise/ml/fnb_category.py` | `CATEGORY_MODEL_DESCRIPTIVE_NAME` now built from `CLSM` | String value remains `Category-Specific Location Suitability Models (CLSM)` |
| `backend/src/sitewise/ml/sitewise_recommender_v3.py` | `describe()` adds `descriptive_name`, `abbreviation`, `engine_kind` | Existing `engine`, `version`, weights and calibration fields unchanged |
| `backend/src/sitewise/domain/recommendation_scoring.py` | `as_dict()` adds `engine_descriptive_name`, `engine_abbreviation`, `final_score_formula_descriptive` | Existing `engine`, `final_score_formula` and all numeric fields unchanged |
| `backend/scripts/verify_model_naming_refactor.py` | New reproducible probe | Read-only; no DB or artifact writes |
| `fyp_jaspr_web/.../report_page.dart` | Label `Suitability score` → `Location Suitability Score` | Presentation text only |
| `fyp_mobile_app/.../provider_property_detail_mobile_page.dart` | Card title `Location suitability` → `Location Suitability Score` | Presentation text only |

No serialized class or module path was renamed. No `.joblib` file was rewritten.

---

## 3. Compatibility decisions

1. **Internal module renames deferred.** `expanded64_enrichment.py`, `expanded64_worker.py`, `expanded64_network.py`, `expanded64_feature_definitions.py` and `expanded64_display.py` keep their names. Queue categories, migrations and imports still reference them; renaming without adapters would risk deployed workers and persisted records.
2. **`Expanded64CoordinateExtractor` kept.** The class is referenced by the feature pipeline; a descriptive alias is documented instead of a class rename.
3. **`source: "expanded64_v2"` kept.** It is an API/persistence value. The descriptive name is documentation-only there.
4. **`Five-Question Recommender V3` kept as an alias.** Persisted batches and clients may display or store the legacy version label.
5. **No manifest edit.** The per-category artifact hash discrepancy is recorded, not “fixed” by rewriting the manifest.

---

## 4. Residual compatibility risks

| Risk | Severity | Mitigation |
|---|---|---|
| A future developer renames `expanded64_*` modules without adapters | High | This report and `MODEL_NAMING_STANDARD.md` explicitly forbid it without migration |
| Per-category artifact hashes differ from `SHA256_MANIFEST.json` | Medium | Recorded as unresolved provenance; actual artifacts load and are checksummed in `MODEL_REGISTRY.json` |
| PPRE descriptive fields increase response size | Low | Additive fields only; no existing key changed |
| Domain layer imports `sitewise.ml.model_naming` | Low | Module is dependency-free; no runtime cycle observed |
| 955-row calibration dataset not recovered | Medium | Recorded as missing; not fabricated |
