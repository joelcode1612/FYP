# SiteWise — Four category-specific P-vs-U research experiment

**Status:** Research only. No model in this package is suitable for live business-success or suitability claims.

## Method

- Dataset: **1,796 observations** from the SiteWise 61-feature aligned CSV: **880 labelled established F&B outlets (P)** and **916 unlabelled commercial properties (U)**.
- Four *independent* binary discriminators: each uses only that category’s P records and the same 916 U properties. Other P categories are not treated as negative outcome examples.
- Compared **Logistic Regression, Extra Trees, and Histogram Gradient Boosting**, with **54 and 61 features** (24 experiments = four categories × three algorithms × two feature sets).
- Splits: 4 repeated grouped holdouts based on ~0.12-degree cells; additional four leave-one-state-out holdouts for selected models.
- Models selected using mean grouped-fold **P-vs-U proxy ROC-AUC**, with average precision as tiebreak.
- Training is a **biased P-vs-U classifier**, not a class-prior-corrected or calibrated PU learning estimator. U is treated as 0 solely for optimization and proxy metrics, NOT as a known negative ground truth.

## Selected model metrics

| Category | P | U | Selected model | Features | Grid ROC-AUC | Grid AP | State-holdout ROC-AUC |
|---|---:|---:|---|---:|---:|---:|---:|
| Restaurant | 327 | 916 | Logistic_61 | 61 | 0.760 | 0.573 | 0.673 |
| Cafe / Coffee | 253 | 916 | ExtraTrees_61 | 61 | 0.716 | 0.440 | 0.668 |
| Bakery / Dessert / Beverage | 183 | 916 | HistGB_54 | 54 | 0.693 | 0.391 | 0.648 |
| Fast Food / Takeaway | 117 | 916 | HistGB_61 | 61 | 0.735 | 0.323 | 0.751 |

## Do the four PU models correctly identify business categories?

The four P-vs-U models were also scored on *all* geographically held-out known P outlets. A preliminary ranking by each model’s raw proxy output resulted in:

| Ranking diagnostic | Geographic grid | Leave-one-state-out |
|---|---:|---:|
| 4-category macro-F1 | 0.261 | 0.180 |
| Top-1 category accuracy | 0.345 | 0.341 |
| Top-2 category hit rate | 0.582 | 0.559 |

**Key finding:** The separate PU models do not outperform the earlier four-class category classifier (geographic macro-F1 ≈ 0.309). Their proxy ROC-AUC results cannot be compared numerically with macro-F1. Raw scores from independent models are also **not calibrated against one another**.

## Interpretation / limitations

1. P-vs-U ROC-AUC measures discrimination between two **data-source groups**, not suitability, new-business viability, or business survival. The 916 U properties may include suitable sites for every category.
2. Both P and U have source and regional sampling differences. A model can achieve high proxy AUC by learning source-specific patterns unrelated to suitability.
3. Earlier SiteWise audits flagged limited independent verification of many P observations and unresolved subject self-counting for some competition variables. The competition variables are not included in these 54/61 features.
4. The four published DOSM variables in the 61-feature version are state-level, not district-level. Pedestrian activity is an engineered proxy, **not measured pedestrian counts**.
5. Grid holdouts were used for both model selection and reported grid AUC; this is **development performance**, not unbiased external validation. State holdouts are secondary stress tests, not an untouched prospective external dataset.
6. Scores of separate binary models should not be interpreted as calibrated probabilities or directly compared to decide what business to open. The category-ranking diagnostic shows they are not yet trustworthy for this purpose.
7. Joblib models should only be loaded from trusted local artifacts. No production integration, SHAP, or calibrated suitability scale is supplied.

## Deployment recommendation

**Do not replace** the operational 64-feature general SiteWise PU model. Keep these four binary models in research only. Future work: collect verified category-specific suitability/outcome labels, audit P label quality, assess source differences, calibrate against independent outcome data, and conduct prospective geographic validation.

## Source and reproducibility

`train_four_pu.py` creates four P-vs-U models and all grid/LOSO metrics. `check_category_ranking.py` evaluates held-out P classification from the selected models. `predict_research.py` returns research-only scores for a subject ID. Training seed 42. See `DATA_CARD.json` for the dataset SHA-256, columns and state counts.