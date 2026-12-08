# MODEL_RELIABILITY_RECOMMENDATIONS

**Model:** LSPM / `Expanded64_v2` (`Expanded64_v2_candidate`), SHA-256 `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4`
**Scope:** evidence-based recommendations arising from the Yihetang (property 11992) reliability audit
**Constraint honoured:** nothing below was implemented. No code, coefficient, artifact, dataset, cache or database record was changed.

Every recommendation is tagged with the audit finding that justifies it (H-numbers refer to the hypothesis table in `LSPM_YIHETANG_ROOT_CAUSE_REPORT.md` §8).

---

## A. Critical defects — correct before submission

### A1. The declared training dataset does not exist in the repository (H13)

- **Finding.** The artifact's `model_info.source_csv` names `Expanded64_v2_training.csv`. That file is absent. The closest committed dataset (`SiteWise_PU_1796_Expanded_Observed.csv`) matches sample counts and feature order but **fails** the provenance test: its recomputed medians differ from the artifact's stored `SimpleImputer.statistics_` by up to **16.6 units**, and its scaler moments differ by up to **12.8**. It also has **0** missing walkway values where the artifact was fitted on **45**.
- **Why it is critical.** Nobody can currently re-derive the deployed model from committed inputs. A viva examiner asking "show me the data this model was trained on" cannot be answered from the repository.
- **Action.** Locate the original matrix (or regenerate it with the exact v1 definitions), commit it under `backend/ml_reference/expanded_pu_64_2026_11_15/`, and record its SHA-256 in `MODEL_REGISTRY.json` alongside the artifact hash. Add a CI assertion that the recomputed imputer medians match the artifact's within 1e-9 — that single check would have caught this.
- **Do not** silently relabel the current CSV as the training source.

### A2. SHAP attributions are not reproducible run to run (H5, H10)

- **Finding.** `ShapExplainer._explainer` constructs `shap.Explainer(..., algorithm="permutation")` without a seed. Re-running with seeds 0–4 against the same 32-row background gives correlations with the stored explanation of **0.871–0.989**, a maximum single-feature deviation of **0.142** (14.2 score points), and a **different top-5 feature set** across seeds. Substituting 8-row background slices moves the baseline from **0.334 to 0.555**.
- **Why it is critical.** The explanation is a user-facing product. Two identical requests can show different "biggest factors". Additivity always holds, so the explanation is never *arithmetically* wrong — but it is not *stable*.
- **Action.** (1) Pass an explicit `seed` to the explainer and persist it in the explanation payload next to `background_size`. (2) Persist the background digest used (the cache already stores `background_sha256` — surface it). (3) In the UI, lead with grouped category contributions, which are far more stable than per-feature values, and avoid ranking individual features to the last digit.

### A3. Two different population estimators for the same physical quantity (H9)

- **Finding.** `pop_500m`…`pop_3000m` count a whole 100 m pixel when its **centroid** falls inside the radius; `pop_age_*` use **exact partial-pixel intersection-area weighting** over a 256-azimuth geodesic buffer. Totals come from a single-band constrained raster; age bands come from a 42-tile sex × band product. The code documents a 1–4 % divergence; measured band-sum ÷ total ratios are 1.005–1.008 with a worst case of 17.4 % at 500 m.
- **Why it is critical.** The model's largest explanation group is the age block. If age counts and total population are not the same estimator, the "age composition" signal is partly a measurement-method artefact.
- **Action.** Pick one inclusion rule and apply it to both families; re-derive the affected columns; record the definition version. Until then, keep the `definition_version` stamp on every value (already done) and state the divergence in the model card.

---

## B. Non-critical model limitations — document, do not "fix"

### B1. The population response is inverted relative to F&B domain expectation (H6, H12)

- **Finding.** Across 778 scored properties, Spearman ρ(score, `pop_500m`) = **−0.295** (p ≈ 4 × 10⁻¹⁷) and ρ(score, `pop_age_35_49_500m`) = **−0.304**. Top-decile `pop_1000m` properties average **21.2/100** with **41 %** at or below 10; bottom-decile properties average **43.9/100** with **2.6 %** at or below 10. Net 500 m population coefficient sum = **−0.658**. Scaling all population × 0.5 raises Yihetang from 8.74 to **44.59**.
- **Why it is not a defect to "fix".** It is a genuinely learned, bag-consistent, catalogue-wide association. It is exactly what a P-vs-U contrast on this sample produces. Editing it out would be fabricating a result.
- **Action.** State it explicitly in the model card, the report and the demonstration script: *the index rewards low-density, car-oriented catchments because that is what the positive sample looks like; it is an association index, not a suitability verdict.* This is a stronger FYP narrative than a model that appears to "work".

### B2. The age block carries most of the explanation but almost none of the discrimination (H6)

- **Finding.** The 12 age features contribute **−25.5 points** to Yihetang yet have **no measurable class-discriminative power**: Cohen's d between P and U is between **0.015 and 0.138** on all twelve bands. Historically, adding the age block to `baseline_plus_residential_52` moved mean spatial-holdout AUC from **0.6983 to 0.6998** (+0.0015), well inside the fold-to-fold standard deviation (0.039–0.082).
- **Action.** Document as a known interpretability weakness. Do not remove the features now (that is a retrain).

### B3. Training sample is spatially clustered and class-asymmetric (H8)

- **Finding.** Positive observations have a median nearest-neighbour distance of **68 m** (mean 171 m) versus **362 m** (mean 573 m) for unlabelled — i.e. P points are near-duplicates of each other. 20 coordinate pairs are duplicated (48 rows). Age-raster quality is class-dependent: P 62.4 % COMPLETED / 27.4 % PARTIAL / 10.2 % LOW versus U 56.6 % / 38.1 % / 5.3 %. State mix differs: Johor 60 % P, Selangor 40 % P.
- **Action.** Document. Add to the "proposed future experiments" list (see D1).

### B4. Twenty of 64 features have unresolved training-serving parity (H9)

- **Finding.** 4 `PARITY_VERIFIED`, 40 `PARITY_DIFFERENCE_ACCEPTED`, **20 `PARITY_MISMATCH_CONFIRMED`**. Beyond the 18 already flagged in `V2_TRAINING_PARITY_UNRESOLVED`, this audit adds `road_length_density_500m_km_km2` (committed CSV median 16.745 vs artifact 30.046 vs runtime 29.089 — the CSV is the outlier) and `osm_walkway_length_density_500m_km_km2` (0 vs 45 missing values).
- **Materiality for this case: low.** The 18 declared-unresolved features contribute **+6.57 points net** to Yihetang and sit within ±0.59 σ of the training moments.
- **Action.** Keep the existing `training_parity_unresolved` flag in every payload (already implemented). Add the two new items to the register with the measured evidence in `TRAINING_SERVING_PARITY_MATRIX.csv`.

### B5. Artifact metadata records an AUC that no committed evaluation reproduces (H3)

- **Finding.** `model_info.mean_cv_auc_P_vs_U = 0.7005254910501213`. The committed `Expanded_PU_Training_Results.json` gives **0.699824** for the same variant, and `MODEL_REGISTRY.json` correctly records 0.699824. Δ = 0.0007.
- **Action.** Correct the artifact's metadata on the next artifact build, or note the discrepancy. Cosmetic, but it is a provenance inconsistency in an audit-sensitive field.

### B6. Score presentation: integer 9 vs float 8.74

- **Finding.** The API returns `round(raw × 100)` = **9**; the catalogue stores the float **8.741093050482531**; this audit's brief quotes **8.74**. All three are the same number at different precision. The band sentence is chosen from the integer.
- **Action.** None required for correctness. If exactness matters to the narrative, quote the raw float and its 2-dp rendering together and state that the badge shows the rounded integer.

---

## C. Optional improvements that can be deferred

| # | Improvement | Benefit | Cost |
|---|---|---|---|
| C1 | Stratified SHAP background (by state or density decile) with a fixed seed | Stable, more representative attributions | Medium |
| C2 | Cache and expose per-feature attribution confidence (spread over seeds) | Honest presentation of unstable factors | Low–Medium |
| C3 | Duplicate-location handling in the catalogue (11991/11992 plus one other pair) | Cleaner counts, no double-counted locations | Low |
| C4 | Replace the 32-row background with a documented, seeded 100-row sample | Better baseline stability | Low |
| C5 | Report grouped contributions only, hide per-feature ranking by default | Removes the most misleading surface | Low |
| C6 | Add a regression test asserting `imputer.statistics_` and `scaler.mean_` against the committed dataset | Catches provenance drift automatically | Low |

---

## D. Proposed future experiments — require separate owner approval, not part of this audit

These are **not** recommendations to retrain now. They are documented so the evidence is not lost.

**D1. Rebuild the population block.** Replace 4 totals + 12 age counts with a population level plus age *shares*, or drop the age block. Evidence: the 52-feature variant scores 0.6983 mean spatial-holdout AUC versus 0.6998 for 64, and it removes the block that produces 74 % of Yihetang's negative attribution.

**D2. Re-derive the P/U contrast.** Unlabelled commercial properties are not confirmed negatives. A case-control design (established F&B vs *failed/closed* F&B, or vs matched non-F&B retail) would test whether the negative population response survives. Prediction: it would not.

**D3. Finer spatial cross-validation plus a held-out city.** Current folds use 0.07° grid cells (≈ 7.8 km) with 20 held-out cells per fold; within-corridor generalisation is measured, cross-state generalisation is not.

**D4. Calibration.** If the score is ever presented as a probability rather than a rank, Platt or isotonic calibration on a held-out spatial fold is required.

**D5. Sensitivity of the score to the six standardised inputs** once the two estimator mismatches (A3) are unified.

---

## E. Issues for which no change is justified

| Item | Why no change |
|---|---|
| The 8.74 value itself | Exact, reproducible to 0.0 absolute error; it is the model's true output. Adjusting it would be fabrication. |
| The model artifact | Checksum matches the registry and the reference copy; feature order, preprocessing, aggregation and score conversion all verified correct. |
| The 64-feature vector for 11992 | Complete, internally consistent, inside the training range (max 1.72 σ), digest-verified. |
| The SHAP additivity check | Error 8.3 × 10⁻¹⁷ — the arithmetic is correct; the instability is a sampling/seed property, not an arithmetic one. |
| Manual score adjustment for Yihetang | Explicitly out of scope and unsupported by evidence: 107 other catalogue properties score ≤ 10 for the same structural reason. |
| Retraining because one property looks counter-intuitive | One property is not evidence. The evidence here is catalogue-wide (ρ = −0.30 across 778 properties), and it argues for a *design* change, not a *retrain to move one number*. |

---

## F. Suggested order of work

1. **A1** (training-data provenance) — unblocks every future audit.
2. **A2** (SHAP seed) — smallest change with the largest honesty gain.
3. **B1/B2** (document the inverted population response) — pure documentation, protects the viva.
4. **A3** (unify the population estimator) — medium effort, removes an ambiguity in the dominant feature group.
5. **D1/D2** — only after submission, and only with owner approval.
