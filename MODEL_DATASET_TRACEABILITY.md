# Model and Dataset Traceability

All paths are relative to the repository root. Checksums are SHA-256. Row counts exclude the CSV header.

---

## 1. LSPM

| Dataset role | Path | Rows | Columns | SHA-256 |
|---|---|---:|---:|---|
| Location suitability training dataset | `backend/data/final_datasets/SiteWise_Location_Suitability_Dataset.csv` | 1796 | 69 | `655e086bb110711b2c9df3b1d1b58505a9cccc2e6001105d455be688d837d164` |
| Expanded training bridge | `backend/ml_reference/training_expanded_bridge_1796.csv` | 1796 | 25 | `d27caf7988f9e31c564d9a394ad7759cebd8225ec18cb9ce8d15c83d6375de26` |
| SHAP background (64-feature) | `backend/ml_reference/shap_background_64.csv` | 100 | 66 | `04013d63a8da64cb8b7b8e9f5b42cd50dc8c7cb4835641326fa5add3acb13b06` |
| SHAP background (shared PU 64) | `backend/ml_reference/glsm_shared/SHAP_Background_PU_64.csv` | 32 | 65 | `91f1d442d4921f1b80de51665128260013dfda7030af5724e8bdc714462dc519` |
| Model artifact | `backend/src/sitewise/ml/Expanded64_v2.joblib` | — | 64 features | `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4` |

Training provenance recorded in `Expanded_PU_Training_Results.json`: 1796 rows, 880 positive (P), 916 unlabelled (U), 64 selected features, 3 grouped shuffle holdouts. The `expanded_age_residential_64` variant is the current 64-feature contract.

The runtime loader pins the artifact checksum and validates the ordered feature manifest before prediction. It does not retrain or re-impute.

---

## 2. CLSM

| Dataset role | Path | Rows | Columns | SHA-256 |
|---|---|---:|---:|---|
| Category-specific training dataset | `backend/ml_reference/four_category_pu_2026_12/SiteWise_FNB_Category_61_1796.csv` | 1796 | 67 | `64292b51f5202c51d2d2f6443a468bb798195e5bffea6197354971cedc4b6f78` |
| Business type dataset | `backend/data/final_datasets/SiteWise_Business_Type_Dataset.csv` | 880 | 62 | `b57d3504f61e3bb392b6d99d18b763b393a657c3e1bcbc909d7708f1d63a38fe` |
| Data card | `backend/ml_reference/four_category_pu_2026_12/DATA_CARD.json` | — | — | `020be720cd136c2cebfc13af251e4338213477b4cc9ac9d923de675662831196` |
| Evaluation | `backend/ml_reference/four_category_pu_2026_12/FINAL_54_EVALUATION.json` | — | 54 selected features | not separately listed |
| Model package (research) | `backend/ml_reference/four_category_pu_2026_12/SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib` | — | 54 features | `6d18f8754667bf1ad950fe5f8b3969904d86efb64ced3017ad29a7155daccc6b` |
| Model package (final 54) | `backend/ml_reference/four_category_pu_2026_12/SiteWise_Four_Category_PU_FINAL_54.joblib` | — | 54 features | `3808c03489396d3fa2f6ca7688ff559b04316973d8fdb1e0861da38caf4325a4` |

Per-category artifacts:

| Category | Artifact | SHA-256 |
|---|---|---|
| Restaurant | `models/SiteWise_Restaurant_PU_RESEARCH_ONLY.joblib` | `b6f0aa88c41d73bffbc2ce23beecc911b103191e8a835d8c922778ae8049b69c` |
| Café / Coffee | `models/SiteWise_Cafe_Coffee_PU_RESEARCH_ONLY.joblib` | `e17b323fbe5462a88ff8bf7497ac42dce62727f7eeb068226e479ec7087aea50` |
| Bakery / Dessert / Beverage | `models/SiteWise_Bakery_Dessert_Beverage_PU_RESEARCH_ONLY.joblib` | `62f8f6387b1515ca4df47b0738b6c6f6496c7689b90be84cdb7b3a9d8a180cd7` |
| Fast Food / Takeaway | `models/SiteWise_Fast_Food_Takeaway_PU_RESEARCH_ONLY.joblib` | `3dea629e4b3549c4ec36220c07d97d0ade24acbf93bbbd03771b4047e2cee60d` |

`DATA_CARD.json` records 880 positives and 916 unlabelled observations, with category counts Restaurant 327, Café/Coffee 253, Bakery/Dessert/Beverage 183, Fast Food/Takeaway 117. The 54-feature manifest is the leakage-reduced contract in `FINAL_54_EVALUATION.json`; seven extra 61-feature columns are excluded.

### Manifest discrepancy

`SHA256_MANIFEST.json` lists package-level `SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib` as `6d18f875…` (matches disk) but lists the four per-category artifacts with different hashes (for example Restaurant `994089ee…` vs actual `b6f0aa88…`). The four files load and score successfully. The discrepancy is recorded as unresolved provenance, not silently corrected.

---

## 3. PPRE

| Role | Path | Status |
|---|---|---|
| Calibration artifact | `backend/src/sitewise/ml/recommender_v3.joblib` | Present; SHA-256 `74fe71c37acbeeb4afcab6d0b42387c973487775cd0166ea3d1206eeed70dc43` |
| Original 955-property calibration dataset | Not found as a standalone CSV in the repository | **Not recovered** |
| Calibration metadata | `population_count = 955`, `catalogue_fingerprint = e5b1c7d2926c47e0a7b688920580b1f9858c0d14e1d1582d4397f118522b3e3b` | Preserved in the artifact and domain constants |

The 955-row dataset is not fabricated or reconstructed. The artifact's own fingerprint and population count are the only verified provenance available. The calibration artifact is loaded and verified against the domain constants; it is never asked to predict.

---

## 4. Dataset access status

All paths above are readable in the working tree. No dataset or artifact was deleted, moved or rewritten during this naming refactor.
