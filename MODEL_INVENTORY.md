# SiteWise Model Inventory

All values below were read from the repository artifacts and verified by loading them with `backend/.venv` on 2026-12-06. No value is inferred from a filename alone.

---

## 1. Runtime models

| Canonical name | Abbrev. | Internal identifier | Artifact | SHA-256 | Features | Version | Status |
|---|---|---|---|---:|---:|---|---|
| Location Suitability Prediction Model | LSPM | `Expanded64_v2` | `backend/src/sitewise/ml/Expanded64_v2.joblib` | `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4` | 64 | `Expanded64_v2_candidate` | Active runtime model |
| Personalised Property Recommendation Engine | PPRE | `recommender_v3` | `backend/src/sitewise/ml/recommender_v3.joblib` | `74fe71c37acbeeb4afcab6d0b42387c973487775cd0166ea3d1206eeed70dc43` | n/a (calibration snapshot) | `sitewise_rule_based_5q_dosm_v3_2026_11_11` | Active deterministic rule engine; no trained recommender |

LSPM artifact type: `bagged_dict_2026_11_15`; final estimator family reported by the loader: `Bagged LogisticRegression`. PPRE is explicitly `trained_recommender: false`; the `.joblib` is a calibration snapshot, not a predictor.

---

## 2. CLSM research models

| Business category | Descriptive model name | Artifact | SHA-256 | Features | Algorithm | Training P/U |
|---|---|---|---:|---:|---|---|
| Restaurant | Restaurant Location Suitability Model | `SiteWise_Restaurant_PU_RESEARCH_ONLY.joblib` | `b6f0aa88c41d73bffbc2ce23beecc911b103191e8a835d8c922778ae8049b69c` | 54 | ExtraTreesClassifier | 327 / 916 |
| Café / Coffee | Café Location Suitability Model | `SiteWise_Cafe_Coffee_PU_RESEARCH_ONLY.joblib` | `e17b323fbe5462a88ff8bf7497ac42dce62727f7eeb068226e479ec7087aea50` | 54 | LogisticRegression | 253 / 916 |
| Bakery / Dessert / Beverage | Bakery, Dessert and Beverage Location Suitability Model | `SiteWise_Bakery_Dessert_Beverage_PU_RESEARCH_ONLY.joblib` | `62f8f6387b1515ca4df47b0738b6c6f6496c7689b90be84cdb7b3a9d8a180cd7` | 54 | HistGradientBoostingClassifier | 183 / 916 |
| Fast Food / Takeaway | Fast Food and Takeaway Location Suitability Model | `SiteWise_Fast_Food_Takeaway_PU_RESEARCH_ONLY.joblib` | `3dea629e4b3549c4ec36220c07d97d0ade24acbf93bbbd03771b4047e2cee60d` | 54 | HistGradientBoostingClassifier | 117 / 916 |

All four carry the artifact warning: *"U is unlabelled, NOT a negative outcome. P-vs-U proxy scores do NOT predict commercial success. NOT APPROVED FOR PRODUCTION."* They are not inputs to PPRE.

Development evaluation (`FINAL_54_EVALUATION.json`), P-vs-U proxy ROC-AUC:

| Category | Grid proxy AUC | LOSO proxy AUC |
|---|---:|---:|
| Restaurant | 0.7574 | 0.7080 |
| Café / Coffee | 0.6894 | 0.6325 |
| Bakery / Dessert / Beverage | 0.6931 | 0.6483 |
| Fast Food / Takeaway | 0.7213 | 0.7287 |
| Mean grid | 0.7153 | — |

These are development proxy metrics, not business-category accuracy or business-success validation.

---

## 3. LSPM development evaluation

From `Expanded_PU_Training_Results.json`, variant `expanded_age_residential_64`:

| Algorithm | Mean AUC (P vs U) | Std AUC | Mean average precision | Mean balanced accuracy |
|---|---:|---:|---:|---:|
| Logistic | 0.699824 | 0.039046 | 0.6784 | 0.662609 |
| HistogramGradientBoosting | 0.685416 | 0.067147 | 0.644539 | 0.638876 |

---

## 4. Geospatial services

| Canonical name | Abbrev. | Current implementation identifier | Status |
|---|---|---|---|
| Location Feature Enrichment Service | LFES | `backend/src/sitewise/services/expanded64_enrichment.py` | Active; module name preserved |
| Location Feature Enrichment Worker | LFEW | `backend/src/sitewise/services/expanded64_worker.py` | Active worker; module name preserved |
| Geospatial Feature Extractor | GFE | `Expanded64CoordinateExtractor` in `backend/src/sitewise/ml/coordinate_features.py` | Active; class name preserved |
| Geospatial Network Features | — | `backend/src/sitewise/ml/expanded64_network.py` | Active; module name preserved |
| Location Feature Definitions | — | `backend/src/sitewise/ml/expanded64_feature_definitions.py` | Active; module name preserved |
| Location Feature Display | — | `backend/src/sitewise/ml/expanded64_display.py` | Active; module name preserved |

---

## 5. Artifact-manifest discrepancy

`backend/ml_reference/four_category_pu_2026_12/SHA256_MANIFEST.json` records different hashes for the four per-category `.joblib` files than the files currently on disk. Example: manifest Restaurant `994089ee…`, actual `b6f0aa88…`.

The package-level `SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib` hash matches its manifest entry (`6d18f875…`), and `SiteWise_Four_Category_PU_FINAL_54.joblib` is `3808c034…` (not listed in that manifest). This is a provenance inconsistency in the research package, not a naming-refactor regression. The actual files load and score successfully. See `MODEL_DATASET_TRACEABILITY.md`.

---

## 6. Verification basis

- Loaded LSPM with `ModelLoader().load("Expanded64_v2")`: 64 features, checksum matched the runtime pin.
- Loaded all four CLSM bundles through `category_clsm.load(...)`: 54 features each.
- Loaded PPRE through `sitewise_recommender_v3.load_snapshot()`: calibration verified against the domain constants; 955-property calibration fingerprint present.
- Scores on fixed zero vectors and a fixed recommendation fixture are recorded in `NAMING_REFACTOR_VERIFICATION.md`.
