# SiteWise — Four Category-Specific PU Research Models

**This package is not approved for production use.**

## FINAL ACTIVE CLSM CONFIGURATION (2026-12-03)

The runtime now uses **four independent 54-feature P-versus-U models**; the
superseded 61-feature selections and the four-class multiclass model are
retired. One ordered 54-feature manifest is shared by all four models: it is
the first 54 columns of `DATA_CARD.json` / `SiteWise_FNB_Category_61_1796.csv`
and excludes all seven undocumented additions. The authoritative dataset is
`SiteWise_FNB_Category_61_1796.csv` (SHA-256 `64292b51…f78`, 1,796 subjects:
880 P / 916 U; category P counts 327 / 253 / 183 / 117).

| Category | Final algorithm | Features | P / U | Reproduced grid P-vs-U proxy ROC-AUC | Leave-one-state-out ROC-AUC |
|---|---|---:|---:|---:|---:|
| Restaurant | ExtraTrees_54 | 54 | 327 / 916 | 0.7574297444 | 0.7079999262 |
| Cafe / Coffee | Logistic_54 | 54 | 253 / 916 | 0.6894466324 | 0.6324951714 |
| Bakery / Dessert / Beverage | HistGB_54 | 54 | 183 / 916 | 0.6931249901 | 0.6482805005 |
| Fast Food / Takeaway | HistGB_54 | 54 | 117 / 916 | 0.7213319204 | 0.7286862062 |

Arithmetic mean grid proxy ROC-AUC: **0.7153333218**. All four grid values
reproduce the archived 54-feature results bit-for-bit; the Bakery artifact was
verified equivalent (max prediction difference 0.0) and retained. Full fold
and state-holdout results: `FINAL_54_EVALUATION.json`. The training script
`backend/scripts/train_final_clsm_54.py` imports the original
`train_four_pu.py` functions unchanged (seed 42, original hyperparameters,
median imputer, class weights, spatial grouping and label selection).

Prediction verification fixtures (MD-00510, from the training data, 0–1):
Restaurant 0.2015236887, Café 0.3313800134, Bakery 0.0223969701,
Fast Food 0.0250011238. These are **not** the old 61-feature fixture values
and differ from live property scores, which use current measurements.

Runtime files: `src/sitewise/ml/category_clsm.py` (inference + SHAP,
`MODEL_VERSION=2026_12_clsm_54_v1`, LinearExplainer / tree_path_dependent
TreeExplainer, additivity checked), `src/sitewise/ml/fnb_category.py`
(selected-category-only orchestration, no multiclass load or call),
`src/sitewise/services/business_concept_service.py` (`category_research`),
and the two `business_concept_panel.dart` consumers (Web + Mobile). The
explanation cache key includes model version and artifact SHA-256, so stale
61-feature / multiclass entries cannot be reused. The GLSM's required
`SHAP_Background_PU_64.csv` was retained once at `ml_reference/glsm_shared/`
(SHA-256 `91f1d442…dc519`); GLSM artifact SHA and 64-feature contract are
unchanged.

Removed after external backup (`WorkBuddy AI/spaces/2026_11_29_18-48-30/
sitewise_clsm_backup_20261203`): `category_aware_retrain_2026_11_15/`,
`fnb_category_pu_2026_11_15/`, `src/sitewise/ml/category_aware.py`,
`src/sitewise/ml/sitewise_fnb_category_v2.joblib`,
`scripts/ml/retrain_fnb_category.py`; three 61-feature category artifacts were
replaced by verified 54-feature exports. Storage: `ml_reference` 15 MB → 12 MB;
`src/sitewise/ml` 997 KB → 733 KB.

Verification: 5/5 focused CLSM tests pass (`--noconftest`), backend app import
OK, GLSM SHA/64 features/SHAP background verified, `BusinessConceptService.assess`
returns the correct selected-category association for all four categories,
Web/Mobile panel analysis clean. No production validation: P-vs-U proxy ROC-AUC
is **not** business-category classification accuracy and **not** business-success
probability. The original archived experiment tables below remain research
evidence and show the superseded 61-feature selections.

## Files

- `SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib`: all four saved models, exact feature contracts, category names and warnings.
- `models/*.joblib`: standalone individual category research models.
- `SiteWise_Four_Category_PU_Evaluation.xlsx`: selected metrics, 24 candidate configurations, geographic folds, ranking diagnostics and definitions.
- `Grid_Model_Comparison.csv`, `Fold_Metrics.csv`, `Selected_Models.csv`: experiment results.
- `Category_Ranking_Diagnostic_Folds.csv`, `Category_Ranking_Diagnostic_PerClass.csv`, `Category_Ranking_Heldout_P.csv`: whether four models identify the actual category of known outlets.
- `U_916_Category_PU_Research_Scores.csv`: raw P-vs-U model outputs for each of the 916 U records. **Not suitability probabilities.**
- `SiteWise_FNB_Category_61_1796.csv`: original aligned model matrix; use only under source licence.
- `train_four_pu.py`, `check_category_ranking.py`: full reproduction.
- `predict_research.py`: guarded offline inference; `Example_Prediction_MD-00510.json`: example only.
- `MODEL_CARD.md`: methods, evaluation, limitations and deployment decision.

## Reproduce (Python 3.11+, scikit-learn, numpy, joblib)

```bash
python train_four_pu.py --input SiteWise_FNB_Category_61_1796.csv --out .
python check_category_ranking.py .
python predict_research.py --model SiteWise_Four_Category_PU_RESEARCH_ONLY.joblib --csv SiteWise_FNB_Category_61_1796.csv --subject-id MD-00510 --acknowledge-research-only
```

## Metric caution

Your earlier 0.309 score is **4-category macro-F1**. Here the P-versus-U ROC-AUC can be 0.69–0.76 even when the models are poor at distinguishing the four business categories. **Do not present PU AUC as four-class accuracy or site success probability.**

No FastAPI backend, SHAP code, database, or live SiteWise recommendation ranking was modified.