# LSPM Yihetang Reliability Audit — Root Cause Report

**Subject:** property 11992 — *Taman Bunga Raya Ground Floor F&B Shoplot – Yihetang*, No. 9 Jalan Malinja 2, Off Jalan Genting Kelang, Taman Bunga Raya, Kuala Lumpur (3.2127569, 101.7279309)
**Model:** Location Suitability Prediction Model (LSPM) / `Expanded64_v2`, version `Expanded64_v2_candidate`
**Artifact SHA-256:** `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4` (verified)
**Raw prediction:** `0.08741093050482532` → **8.74 / 100**
**Audit date:** 2026-12-07 · **Branch:** `merge_jed_branch_2` · **Commit:** `0baec68d4d57dd144553a492ddf5338172518c24`
**Mode:** read-only. No source, schema, dataset, artifact, cache or Git state was changed.
**Final status:** `READ_ONLY_AUDIT_COMPLETED_AWAITING_OWNER_REVIEW`

---

## 0. Answer in one paragraph

Yihetang's 8.74 is **not a bug**. The number is exactly reproducible from the deployed artifact, from a complete and internally consistent 64-feature vector, with a SHAP explanation that reconstructs the score to 8 × 10⁻¹⁷. What produced it is a **systemic property of the model, not an accident of this property**: LSPM has learned a net *negative* association between residential population density around a site and membership of the positive (established F&B) class. Yihetang sits in the top decile of the training population distribution (z ≈ +1.3 to +1.7 on every population feature), so it collects a large penalty from a collinear population/age block whose coefficients are individually arbitrary. Across all 778 scored catalogue properties the correlation between population and score is **−0.30** (Spearman, p ≈ 4 × 10⁻¹⁷), and 41 % of the densest decile scores ≤ 10/100. The model is internally coherent and honest about its own limitations (it is flagged `research_only`, `production_ready = false` in its own metadata), but its population response is **substantively implausible for an F&B suitability index**, and the feature that carries most of the explanation — the age block — has **no measurable class-discriminative power** in the training data.

---

## 1. What was verified, and how

| Phase | Verification | Result |
|---|---|---|
| A | Artifact checksum vs `GENERAL_MODEL_SHA256` and `MODEL_REGISTRY.json` | **PASS** — identical, including the `var/configuration_consolidation` reference copy |
| A | 64-feature ordered manifest vs training-script derivation | **PASS** — exact order match |
| A | Preprocessing pipeline (imputer → scaler → logistic) per member | **PASS** — 5 members, `SimpleImputer(median, add_indicator=True)`, `StandardScaler`, `LogisticRegression(C=0.5, class_weight='balanced', lbfgs)` |
| A | Ensemble aggregation | **PASS** — `clip(mean(predict_proba[:, 1]), 0, 1)` over 5 bags |
| A | Score conversion `raw × 100` | **PASS** — 8.7411; API integer 9, catalogue float 8.741093050482531 |
| A | Feature digest identity | **PASS** — `2b19a6bb…06e3` recomputed exactly |
| A | Independent in-memory inference | **PASS** — reproduced `0.08741093050482532`, absolute difference **0.0** (tolerance 1e-9) |
| B | SHAP additivity | **PASS** — error 8.33 × 10⁻¹⁷ |
| B | Grouped reconstruction (7 groups, 64 features) | **PASS** — sums to −0.342160718276, no double counting, 0 unclassified |
| C | Dataset → artifact provenance | **FAIL (partial)** — see §6 |
| D | Multicollinearity | **SEVERE** — 41 features VIF > 10, condition number 34,258 |
| E | Coefficient stability | **MIXED** — 26 all-negative, 25 all-positive, **13 sign-flipping** |
| F | Training-serving parity | 4 verified / 40 accepted / **20 mismatch confirmed** |
| G | SHAP stability | **UNSTABLE** — see §7 |
| H | Comparability | **SYSTEMIC**, not isolated |
| I | Controlled sensitivity | Population is the dominant lever |
| J | Historical evaluation | Verified; age block adds ≈ 0.0015 AUC |

Evidence files are listed in §13.

---

## 2. Why does Yihetang receive 8.74/100?

The score decomposes exactly as:

```
baseline association            0.4295716487805584   (42.96 points)
+ total SHAP contribution      -0.3421607182757331   (-34.22 points)
= reproduced prediction         0.0874109305048253   ( 8.74 points)
```

### 2.1 Contribution by group

| Group | Features | Points | Reading |
|---|---|---|---|
| Population age distribution | 12 | **−25.48** | largest single penalty |
| Population and reachable population | 5 | **−25.14** | second largest penalty |
| Residential characteristics | 8 | −5.55 | moderate penalty |
| F&B competition | 10 | −0.89 | effectively neutral |
| Demand generators | 14 | +4.80 | mild help |
| Parking | 3 | +6.94 | help |
| Road and public transport accessibility | 12 | +11.09 | strongest help |
| **Total** | **64** | **−34.22** | |

The seven groups sum to the stored total with **zero residual**; every one of the 64 features is assigned exactly once.

### 2.2 The ten largest negative contributions

| Feature | Value | Points |
|---|---|---|
| `pop_age_35_49_500m` | 2,831 people | **−23.12** |
| `pop_age_25_34_500m` | 1,602 people | **−22.06** |
| `worldpop_walk_reachable_10min` | 5,293 people | **−15.39** |
| `pop_age_25_34_1km` | 6,285 people | **−11.34** |
| `pop_age_50_64_1km` | 4,269 people | **−9.86** |
| `pop_age_50_64_500m` | 1,088 people | **−6.50** |
| `pop_age_35_49_1km` | 11,104 people | **−5.40** |
| `residential_building_density_500m_km2` | 956.7 bldg/km² | −4.83 |
| `pop_1000m` | 34,164 people | −4.59 |
| `residential_building_count_500m` | 750 buildings | −4.36 |

### 2.3 The ten largest positive contributions

| Feature | Value | Points |
|---|---|---|
| `pop_age_0_14_1km` | 5,929 people | **+20.42** |
| `pop_age_0_14_500m` | 1,511 people | **+19.74** |
| `pop_age_65_plus_1km` | 2,473 people | +9.66 |
| `road_length_density_500m_km_km2` | 29.88 km/km² | +7.85 |
| `parking_facilities_1km` | 24 | +7.36 |
| `pop_age_65_plus_500m` | 630 people | +6.09 |
| `residential_footprint_coverage_500m_pct` | 12.12 % | +4.07 |
| `schools_count_1000m` | 8 | +3.83 |
| `retail_pois_1000m` | 17 | +2.82 |
| `road_length_density_1km_km_km2` | 34.68 km/km² | +2.40 |

### 2.4 The mechanism

Two facts combine:

1. **The population block has a net negative response at 500 m.** Summing the mean coefficients of `pop_500m` plus the six 500 m age bands gives **−0.658**. The same sum at 1 km is +0.022. The model therefore treats *more* people within 500 m as *less* likely to resemble an established F&B site.
2. **Yihetang is far up that distribution.** `pop_500m` = 8,852 (93rd percentile), `pop_1000m` = 34,164 (94th), `pop_age_35_49_500m` = 2,831 (95th, z = +1.72), `pop_age_25_34_500m` = 1,602 (92nd, z = +1.39).

Being high in a variable with a negative coefficient produces a large negative contribution. The children bands partially offset it (they carry *positive* coefficients of +1.05 and +0.81), which is why the net is −50.6 rather than −75.

**Yihetang is not an outlier.** Every one of its 64 values lies inside the training range; the largest standardised distance is 1.72 σ. There is no out-of-distribution extrapolation here.

---

## 3. Is the prediction mathematically reproducible?

**Yes, exactly.**

| Check | Value |
|---|---|
| Persisted raw prediction | `0.08741093050482532` |
| Independently reproduced | `0.08741093050482532` |
| Absolute difference | **0.0** |
| Tolerance | 1 × 10⁻⁹ |
| Per-member probabilities | 0.08870, 0.06370, 0.09838, 0.09451, 0.09176 |
| Member spread | σ = 0.0123, range 0.0637–0.0984 |
| SHAP additivity error | 8.33 × 10⁻¹⁷ |
| Feature digest recomputed | matches `2b19a6bb…06e3` |

The five bags agree within 3.5 points on a 0–100 scale. The persisted vector is the vector that was scored: the feature digest is a SHA-256 of the exact persisted values, and it matches.

**No defect was found in artifact identity, feature order, preprocessing, aggregation, score conversion, or explanation arithmetic.** If the number were wrong, it would be wrong in the *model*, not in the *plumbing*.

---

## 4. Are the underlying measurements trustworthy?

**Mostly yes — with three qualifications.**

### 4.1 What is sound

- All 64 features for 11992 carry status `current` and appear in their group's `validated` list; the snapshot records `definition_version = expanded64-feature-definitions-v1` and `calculation_version = expanded64-coordinate-v2-persisted-2`.
- The six standardised inputs (road/walkway density, `pop_2000m`, `pop_3000m`, walk isochrone area, walk-reachable population) have explicit versioned definitions with SQL, units, inclusion rules and raster version pinned.
- Every measurement carries a per-feature `method` and `source` string, persisted with the value.
- Yihetang's values are internally consistent: the six 500 m age bands sum to 8,788 versus `pop_500m` = 8,852 (0.7 % apart), and the 1 km bands sum to 34,478 versus `pop_1000m` = 34,164 (0.9 % apart).

### 4.2 Qualification 1 — two different raster aggregation methods for the same population

| Feature family | Method | Consequence |
|---|---|---|
| `pop_500m` … `pop_3000m` | whole 100 m pixel counted when its **centroid** falls inside the haversine radius; NoData −99999 excluded | coarse, ±1 pixel quantisation |
| `pop_age_*_500m`, `pop_age_*_1km` | **exact partial-pixel intersection-area weighting** in a local AEQD frame over a 256-azimuth geodesic buffer | sub-pixel precision |

These are not the same estimator applied to the same raster. The code documents the difference as landing "1–4 %" apart, and the measured band-sum ratios (1.005–1.008, worst case 17.4 % at 500 m) confirm they do not reconcile exactly. Additionally, totals come from a single-band constrained raster while the age bands come from a 42-tile sex × band set (`mys_T_F`, `mys_T_M`, `mys_{sex}_{band}`), so even the underlying product is not literally identical.

### 4.3 Qualification 2 — training-serving parity is not resolved for 20 of 64 features

| Status | Count |
|---|---|
| `PARITY_VERIFIED` | 4 |
| `PARITY_DIFFERENCE_ACCEPTED` | 40 |
| `PARITY_MISMATCH_CONFIRMED` | **20** |
| `INSUFFICIENT_EVIDENCE` | 0 |

The 18 features the repository already flags in `V2_TRAINING_PARITY_UNRESOLVED` are all here (network, transit, parking, competition). Two more were added by direct measurement in this audit:

- **`road_length_density_500m_km_km2`** — committed CSV median **16.745**, artifact's own fitted imputer median **30.046**, runtime median **29.089**. The artifact and the runtime agree; the *committed dataset column* is on a different definition.
- **`osm_walkway_length_density_500m_km_km2`** — committed CSV has **0** missing values, but the artifact's `SimpleImputer` carries a missingness indicator for this column and the model metadata records **45 missing walkway values at fit time**. The committed CSV was back-filled relative to the matrix the artifact was fitted on.

**Materiality for Yihetang: low, and in the wrong direction.** The 18 declared-unresolved features contribute **+6.57 points net** to Yihetang (they *raise* the score) and account for 21.7 points of absolute attribution (9.2 % of all attribution mass). Their standardised deviations from the artifact's training moments are all between −0.59 and −0.20 σ, i.e. near the centre. Parity gaps exist, but they are not what produced 8.74.

### 4.4 Qualification 3 — the committed dataset is not the artifact's training snapshot

The artifact's `model_info` declares `source_csv = Expanded64_v2_training.csv`. **That file does not exist in the repository.** The nearest available 1,796-row dataset (`ml_reference/expanded_pu_64_2026_11_15/SiteWise_PU_1796_Expanded_Observed.csv`) reproduces the sample counts (880 P / 916 U), the 64-feature order and 57 of 64 column distributions — but **not the artifact's fitted preprocessing statistics**:

| Check | Result |
|---|---|
| Imputer median, max abs deviation from recomputed | **13.2 – 16.6** |
| Scaler mean, max abs deviation | **12.7 – 12.8** |
| Scaler scale, max abs deviation | **2.19 – 2.33** |
| Walkway missingness | artifact: 45 missing; CSV: 0 missing |

The seven divergent columns are `road_length_density_500m_km_km2`, `cafe_count_500m`, `cafe_count_1000m`, `parking_facilities_500m`, `fnb_competitors_500m`, `fnb_competitors_1000m`, `restaurant_count_500m` — i.e. exactly the parity-sensitive set. **Conclusion: the artifact can be verified, but its exact training matrix cannot be reconstructed from the repository.** This is a documentation/provenance defect, not a scoring defect, but it is the single most important thing to fix before anyone re-derives these numbers.

---

## 5. Is multicollinearity actually contributing?

**Yes — decisively. It is the mechanism, not a side note.**

Full analysis: `FEATURE_REDUNDANCY_FINDINGS.md`.

- **41 of 64 features have VIF > 10**; maximum 13,886,724 (a deterministic identity: density = count ÷ fixed area).
- **Design-matrix condition number 34,258** (smallest singular value 0.0062).
- **40 feature pairs exceed |r| = 0.95**; 95 exceed 0.90.
- **13 of 64 features flip coefficient sign across the five bags.**
- The four total-population coefficients are **−0.091, −0.159, −0.085, −0.115** — all small — while the twelve age-band coefficients are **+1.05, +0.81, +0.48, +0.36, −0.05, −0.09, −0.16, −0.41, −0.41, −0.44, −0.74, −0.77**.

That pattern — near-zero coefficients on the aggregate, large offsetting coefficients on its components — is the textbook signature of an unidentified decomposition. The model has split one population factor into a "children positive / working-age negative" contrast. The contrast is *consistent across bags* (so it is not noise), but it is **not supported by the data**: the P and U samples have statistically indistinguishable age composition (Cohen's d between 0.015 and 0.138 on all twelve bands).

The controlled tests make the consequence concrete:

| Test (analytical, in-memory only) | Score | Δ |
|---|---|---|
| Actual | 8.74 | — |
| Reset all 12 age features to training median | 29.08 | **+20.3** |
| Reset `pop_age_35_49_500m` alone to training median | 29.13 | **+20.4** |
| Reset all residential features to training median | 18.76 | +10.0 |
| Scale every population count × 0.5 | 44.59 | **+35.8** |
| Scale every population count × 2.0 | 0.14 | −8.6 |
| Reset competition block to training median | 8.66 | −0.1 |
| Reset accessibility block to training median | 3.76 | −5.0 |

Competition — the thing an F&B suitability model is nominally about — moves the score by **0.1 points**. Population moves it by 36.

---

## 6. Is the problem isolated or systemic?

**Systemic.** Measured across all 778 catalogue properties with a complete 64-feature vector:

| Statistic | Value |
|---|---|
| Score range | 0.006 – 0.9999 |
| 5th / 25th / 50th / 75th / 95th percentile | 3.9 / 16.5 / 35.5 / 60.2 / 93.9 |
| Yihetang's rank (ascending) | **90 of 778** (11.6th percentile) |
| Properties scoring ≤ 10 | **107** |
| Properties scoring ≤ 15 | **172** |

Spearman correlation between score and each driver:

| Feature | ρ | p |
|---|---|---|
| `pop_age_35_49_500m` | **−0.304** | 4 × 10⁻¹⁸ |
| `pop_500m` | **−0.295** | 4 × 10⁻¹⁷ |
| `pop_1000m` | **−0.228** | 1 × 10⁻¹⁰ |
| `residential_building_count_500m` | −0.214 | 2 × 10⁻⁹ |
| `fnb_competitors_500m` | +0.266 | 4 × 10⁻¹⁴ |
| `parking_facilities_1km` | +0.249 | 2 × 10⁻¹² |

Cohort split on `pop_1000m`:

| Cohort | n | Mean score | Median | Share ≤ 10 |
|---|---|---|---|---|
| Top decile (≥ 34,007 people) | 78 | **21.2** | 12.9 | **41.0 %** |
| Bottom decile | 78 | **43.9** | 40.7 | 2.6 % |

Dense, urban, high-footfall locations score **half** as well as sparse ones. For an F&B location index this is inverted relative to domain expectation.

### 6.1 Geographic clustering confirms the same thing

All ten catalogue properties within 1.5 km of Yihetang:

| ID | Distance | Score | Note |
|---|---|---|---|
| 11991 | 0.00 km | 8.74 | **identical coordinates and identical 64-feature vector** — Tarcian Kitchen, same building |
| 925 | 0.38 km | 6.47 | |
| 909 | 0.45 km | 7.53 | |
| 602 | 0.67 km | 17.52 | |
| 1190 | 0.93 km | 19.30 | |
| 873 | 1.14 km | 63.06 | the one exception |
| 1168 | 1.17 km | 4.22 | |
| 551 | 1.18 km | 29.93 | |
| 552 | 1.20 km | 4.19 | |
| 1170 | 1.36 km | 31.85 | |

Mean 19.3, median 13.1. The Taman Bunga Raya / Setapak corridor is a **consistently low-scoring area**, not a single bad record.

### 6.2 Property 316 comparison

Property 316 (Impian Prisma 2, Alam Impian, Shah Alam) scores **64.57**. Its `pop_500m` is **1,072** versus Yihetang's **8,852** — an eight-fold difference. Its group profile is nearly a mirror image:

| Group | 316 | Yihetang |
|---|---|---|
| Population reach | **+13.05** | −25.14 |
| Age distribution | **+5.92** | −25.48 |
| Residential | +3.54 | −5.55 |
| Competition | +2.24 | −0.89 |
| Demand generators | −1.28 | +4.80 |
| Accessibility | **−11.85** | +11.09 |
| Parking | +10.01 | +6.94 |

Property 316 is a low-density suburban shoplot with poor transit access that scores well; Yihetang is a dense urban shoplot with excellent transit access that scores badly. The model's preference is for **low-density, car-dependent locations** — which is what the training sample's positive class happens to look like, not what an F&B suitability judgement should encode.

### 6.3 Duplicate observation

Properties 11991 and 11992 share identical coordinates and an identical 64-value feature vector, and therefore an identical score. The catalogue contains 2 duplicate coordinate pairs. This does not affect the score's correctness but it is a data-quality item (two listings at one geocode) and it means the "one property" framing is really "one location measured once".

---

## 7. SHAP reliability — stable prediction, unstable explanation

The stored explanation is arithmetically valid but **not reproducible as an attribution ranking**. Re-running `PermutationExplainer` with the same 32-row background and different seeds:

| Seed | Baseline | Correlation with stored | Max single-feature deviation |
|---|---|---|---|
| 0 | 0.429572 | 0.970 | 0.091 |
| 1 | 0.429572 | **0.871** | **0.142** |
| 2 | 0.429572 | 0.981 | 0.092 |
| 3 | 0.429572 | 0.971 | 0.087 |
| 4 | 0.429572 | 0.989 | 0.044 |

Additivity holds in every run (≤ 2.8 × 10⁻¹⁷). The **prediction is invariant**; the **attributions are not**. The top-5 feature set is **not identical across seeds**, and one feature's contribution moves by up to **14.2 score points** between seeds.

Changing the background slice is worse: with 8-row subsets of the same verified background, the baseline ranges **0.334 – 0.555** and correlation with the stored explanation falls to **0.88**.

This is the **"stable prediction with unstable explanation"** case. It follows directly from the collinearity in §5: permutation SHAP splits credit among correlated features by a random ordering, so when 13 features are near-duplicates of each other, the split is arbitrary.

**Consequence for the product:** the score can be trusted as the model's actual output; the *individual factor ranking* shown to a user should be presented as indicative, and grouped/category totals are more stable than per-feature numbers. The stored explanation for 11992 is one valid draw, not the unique answer.

---

## 8. Root-cause classification

| # | Hypothesis | Status | Evidence | Severity | Confidence |
|---|---|---|---|---|---|
| H1 | Missing or incorrect geographical measurements | **NOT_SUPPORTED** | All 64 values present, in `validated` lists, status `current`; age bands reconstruct totals within 0.7–0.9 % | — | High |
| H2 | Incorrect property identity or coordinates | **NOT_SUPPORTED** | Name, address, city and 3.2127569/101.7279309 match `rental_properties`, `v_property_analysis` and the snapshot's `coordinate_hash`; features recompute from those coordinates | — | High |
| H3 | Incorrect model artifact or feature ordering | **NOT_SUPPORTED** | SHA-256 matches `GENERAL_MODEL_SHA256`, registry and reference copy; 64-name order identical to the training derivation; digest matches | — | High |
| H4 | Incorrect score conversion | **NOT_SUPPORTED** | `round(0.0874109 × 100) = 9`; catalogue float 8.7411; report's 8.74 is the same number at 2 dp | — | High |
| H5 | Inconsistent SHAP explanation | **CONFIRMED_CONTRIBUTING_FACTOR** | Additivity 8.3e-17 (valid), but seed-to-seed correlation 0.87–0.99, max feature swing 0.142, top-5 unstable, background-slice baseline range 0.334–0.555 | Medium | High |
| H6 | Highly correlated population features | **CONFIRMED_ROOT_CAUSE** | 41 VIF > 10; condition number 34,258; age block carries ±1.0 coefficients while P/U age difference is d ≤ 0.14; net 500 m population coefficient −0.658 | **High** | High |
| H7 | Unstable learned model coefficients | **CONFIRMED_CONTRIBUTING_FACTOR** | 13/64 features flip sign across bags; total-population coefficients near zero while components are large | Medium | High |
| H8 | Training dataset selection bias | **CONFIRMED_CONTRIBUTING_FACTOR** | P nearest-neighbour median 68 m vs U 362 m; P/U state mix differs (Johor 60 % P, Selangor 40 %); age coverage class-dependent (P 62.4 % COMPLETED vs U 56.6 %, U 38.1 % PARTIAL); 20 duplicate coordinate pairs (48 rows) | **High** | Medium-High |
| H9 | Training-serving feature mismatch | **CONFIRMED_CONTRIBUTING_FACTOR (low materiality)** | 20/64 mismatch confirmed; but the 18 declared-unresolved features *add* +6.57 points and sit within ±0.6 σ | Low for this score | High |
| H10 | SHAP background sensitivity | **CONFIRMED_CONTRIBUTING_FACTOR** | 32-row background; baseline varies 0.334–0.555 across 8-row slices; no seed pinned in the production explainer | Medium | High |
| H11 | Out-of-distribution prediction | **NOT_SUPPORTED** | Largest standardised distance 1.72 σ; all 64 values inside the training range | — | High |
| H12 | Legitimate learned geographical association | **CONFIRMED_CONTRIBUTING_FACTOR** | The negative population response is consistent across 5 bags and across 778 properties (ρ = −0.30, p = 4e-17); it is genuinely learned, and genuinely reproducible | **High** | High |
| H13 | Training-data provenance cannot be reconstructed | **CONFIRMED_CONTRIBUTING_FACTOR** | Declared `Expanded64_v2_training.csv` absent; nearest CSV fails the imputer-median test by up to 16.6 units and has 0 vs 45 walkway missings | Medium | High |

### 8.1 The causal chain, stated precisely

```
P/U label construction
  → positive class = established F&B outlets, which are spatially clustered
    (median nearest-neighbour distance 68 m) and disproportionately located in
    lower-density / suburban catchments
  → unlabelled class = commercial properties, more urban and more dispersed
        ↓
logistic regression on 64 near-collinear columns
  → the population block is split into large offsetting per-age-band
    coefficients (net −0.658 at 500 m)
        ↓
high-population locations receive large negative attribution
        ↓
Yihetang (93rd–95th percentile population) scores 8.74
        ↓
and so do 107 other catalogue properties (≤ 10/100)
```

H12 and H6 are not competing explanations; H12 is *what* was learned and H6 is *why it is expressed so violently*. H8 is why it was learnable at all.

---

## 9. Does the current model require correction?

**Not for correctness — for honesty and for the demonstration narrative.**

- Nothing in the scoring path is broken. A correction would be a *modelling* decision, not a defect fix, and it must not be made by editing a coefficient or nudging a score.
- The model already declares itself: `production_ready = false`, `research_only = true`, `prediction_semantics = "Association with P versus U; not success probability. U not confirmed negatives."`, with activation blockers `["18 retained features flagged unresolved", "45 missing walkway values", "no live backend acceptance or SHAP wire validation"]`. The UI already labels the score *"Location Fit"* / *"Location similarity to operating F&B sites"* and states it is not a probability of business success.
- The defensible position is therefore: **the number is a faithful output of a research association index; the index's population response is inverted relative to domain expectation, and this must be stated rather than hidden.**

---

## 10. Can the model remain suitable for the FYP demonstration?

**Yes — conditionally.** The audit supports continued use provided that:

1. The score is presented as a **research association index**, never as a suitability verdict or success probability — which the current wording already does.
2. The Yihetang case is presented as **evidence of a documented limitation**, not as a model success. It is an excellent demonstration artefact precisely because the audit can explain it end to end: reproducible score, valid SHAP, identified collinearity, quantified sensitivity.
3. No property's score is manually adjusted. Any narrative that "Yihetang should be higher" is not supported — the model's own logic puts it there, and 107 other properties sit with it.
4. The `training_parity_unresolved` caveat stays visible in the payload (it already does).
5. The per-feature SHAP ranking is not presented as causal or as stable to the last digit; grouped contributions are the honest unit.

## 11. What must be fixed before submission

| Priority | Item | Why |
|---|---|---|
| **P0** | Restore or archive `Expanded64_v2_training.csv` and record its SHA-256 in `MODEL_REGISTRY.json` | The artifact's declared training source is missing; the fitted imputer/scaler statistics cannot be reproduced from any committed file |
| **P0** | Pin the SHAP random seed in `ShapExplainer` and record it in the explanation payload | Attributions currently vary by up to 14 points per feature between runs |
| **P1** | Document the inverted population response as a known limitation in the model card / report | It is the single largest driver of low scores and it is counter-intuitive |
| **P1** | Resolve the two measurement-method mismatches: whole-pixel vs partial-pixel population, and total-band vs age-band raster products | Two different estimators are used for the same physical quantity |

## 12. What should be deferred until after submission

1. **Rebuild the population block.** Replace 4 totals + 12 age counts with one population level plus age *shares* (or drop the age block). Historical evidence already shows 52 features score 0.6983 vs 0.6998 for 64 — the age block buys ≈ 0.0015 AUC and costs all interpretability.
2. **Re-derive the label contrast.** U are unlabelled commercial properties, not confirmed negatives; the P/U design imports geography into the target. A proper negative set or a case-control design is required before any "suitability" claim.
3. **Spatial cross-validation at a finer block size** and a held-out city, to measure true generalisation rather than within-corridor fit.
4. **Calibration** (Platt/isotonic) if the score is ever to be read as a probability rather than a rank.
5. **Stratified SHAP background** (e.g. by state or density decile) with a fixed seed, so attributions are stable.
6. **Duplicate-location handling** in the catalogue (11991/11992 and the other duplicate pair).

## 13. Evidence index

| File | Contents |
|---|---|
| `MODEL_ARTIFACT_AND_PREDICTION_VERIFICATION.json` | Phase A machine-readable verification |
| `YIHETANG_64_FEATURE_SHAP_ANALYSIS.csv` | 64 features: value, unit, source, method, validation, SHAP, points, percentile, z |
| `TRAINING_DISTRIBUTION_COMPARISON.csv` | P / U / all distribution statistics and Yihetang's position |
| `FEATURE_CORRELATION_MATRIX.csv`, `..._SPEARMAN_MATRIX.csv`, `..._TOP_PAIRS.csv` | Full correlation structure |
| `FEATURE_VIF.csv` | Variance inflation factors |
| `FEATURE_REDUNDANCY_FINDINGS.md` | Phase D narrative |
| `MODEL_COEFFICIENT_ANALYSIS.csv` | Per-member coefficients, standardisation, linear contributions |
| `TRAINING_SERVING_PARITY_MATRIX.csv` | 64-feature parity classification with drift evidence |
| `COMPARABLE_PROPERTY_ANALYSIS.csv` | Neighbours, feature-space neighbours, 316, catalogue extremes |
| `PREDICTION_SENSITIVITY_RESULTS.json` | 25 controlled in-memory tests + SHAP stability runs |
| `MODEL_RELIABILITY_RECOMMENDATIONS.md` | Prioritised recommendations |
| `READ_ONLY_EXECUTION_VERIFICATION.md` | Proof that nothing was modified |
| `evidence/` | Reproduction scripts and raw outputs |

---

**Final status: `READ_ONLY_AUDIT_COMPLETED_AWAITING_OWNER_REVIEW`**
