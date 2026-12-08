# FEATURE_REDUNDANCY_FINDINGS

**Model:** Expanded64_v2 (`Expanded64_v2_candidate`), SHA-256 `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4`
**Subject:** property 11992 — Taman Bunga Raya Ground Floor F&B Shoplot – Yihetang
**Scope:** Phase D of the LSPM reliability audit. Read-only; all statistics computed in memory from the committed 1,796-row training dataset.
**Status:** findings only — no coefficient, feature, artifact or dataset was modified.

---

## 1. Headline

The 64-feature manifest is **not 64 independent measurements**. Three structural identities and one near-identity make a large part of the design matrix a re-expression of the same underlying quantities:

| Redundancy | Evidence | Effect on effective dimensionality |
|---|---|---|
| Residential **density** is a deterministic function of residential **count** and a fixed circular area | Pearson **0.9999997**; `density / (count ÷ area)` median **1.0015** at both radii | 8 residential columns behave as 6 |
| The six **age bands** sum to **total population** | bands ÷ total median **1.005–1.008**; correlation with total **0.9987** (500 m) / **0.99985** (1 km) | 12 age columns + 4 population totals behave as 4 radii × ~1 population level + composition |
| **Nested radii** restate the same population field at 0.5/1/2/3 km | `pop_2000m`–`pop_3000m` Pearson **0.977**; all population-ring pairs mean \|r\| **0.90** | 4 population totals behave as ~1 level + 1 gradient |
| **F&B competitor total** ≈ sum of its categories | category sum ÷ total **0.956** (500 m) / **0.938** (1 km); Pearson **0.9984 / 0.9993** | 10 competition columns behave as ~5 |

The consequence is not merely cosmetic. It is the mechanism behind Yihetang's explanation (see §5).

---

## 2. Measured correlation structure

Full matrices: `FEATURE_CORRELATION_MATRIX.csv` (Pearson) and `FEATURE_CORRELATION_SPEARMAN_MATRIX.csv`.
Ranked pairs: `FEATURE_CORRELATION_TOP_PAIRS.csv`.

Across all 2,016 feature pairs:

| Threshold | Pairs |
|---|---|
| \|Pearson\| > 0.95 | **40** |
| \|Pearson\| > 0.90 | **95** |
| \|Pearson\| > 0.80 | **190** |
| Maximum \|Pearson\| | **0.9999997** |

### 2.1 Strongest pairs

| Feature A | Feature B | Pearson | Spearman | Nature |
|---|---|---|---|---|
| `residential_building_count_1000m` | `residential_building_density_1000m_km2` | 1.0000 | 1.0000 | deterministic (count ÷ π·1²) |
| `residential_building_count_500m` | `residential_building_density_500m_km2` | 1.0000 | 1.0000 | deterministic (count ÷ π·0.5²) |
| `pop_1000m` | `pop_age_25_34_1km` | 0.9970 | 0.9969 | shared population factor |
| `pop_500m` | `pop_age_25_34_500m` | 0.9956 | 0.9955 | shared population factor |
| `fnb_competitors_1000m` | `restaurant_count_1000m` | 0.9945 | 0.9880 | category ⊂ total |
| `fnb_competitors_500m` | `restaurant_count_500m` | 0.9905 | 0.9783 | category ⊂ total |
| `pop_age_50_64_1km` | `pop_age_65_plus_1km` | 0.9886 | 0.9863 | shared population factor |
| `pop_2000m` | `pop_3000m` | 0.9766 | 0.9709 | nested radii |
| `pop_age_35_49_500m` | `pop_age_35_49_1km` | 0.9713 | 0.9713 | nested radii |

### 2.2 Within-family summary

| Family | n | max \|r\| | mean \|r\| | pairs > 0.9 |
|---|---|---|---|---|
| Population rings | 4 | 0.977 | 0.900 | 3 |
| Age bands, 500 m | 6 | 0.988 | 0.928 | 10 |
| Age bands, 1 km | 6 | 0.989 | 0.936 | 12 |
| Residential | 8 | 1.000 | 0.560 | 3 |
| Competition | 10 | 0.994 | 0.887 | 19 |
| Demand generators | 14 | 0.876 | 0.362 | 0 |
| Accessibility | 12 | 0.850 | 0.312 | 0 |
| Parking | 3 | 0.933 | 0.535 | 1 |

Demand generators and accessibility are the only two families that are close to orthogonal internally. Everything the model uses to explain Yihetang's penalty (population, age, residential) sits inside a heavily collinear block.

---

## 3. Variance inflation

`FEATURE_VIF.csv` (computed on the 1,758 complete-case rows).

| Threshold | Features |
|---|---|
| VIF > 10 | **41 of 64** |
| VIF > 5 | 48 of 64 |
| VIF > 2.5 | 58 of 64 |
| Maximum VIF | **13,886,724** (`residential_building_density_1000m_km2`) |

Highest-VIF block:

| Feature | VIF |
|---|---|
| `residential_building_density_1000m_km2` | 13,886,724 |
| `residential_building_count_1000m` | 13,881,781 |
| `residential_building_density_500m_km2` | 10,422,242 |
| `residential_building_count_500m` | 10,419,300 |
| `pop_age_25_34_1km` | 53,900 |
| `pop_age_25_34_500m` | 49,546 |
| `pop_age_15_24_1km` | 24,399 |
| `pop_age_50_64_1km` | 20,229 |
| `pop_age_15_24_500m` | 19,500 |

VIF in the millions is the arithmetic signature of an exact linear dependency: two columns that are the same measurement divided by a constant.

## 4. Design-matrix conditioning

Standardised design matrix, complete cases (1,758 × 64):

| Property | Value |
|---|---|
| Matrix rank | **64** (full — no exact collinearity across all 64) |
| Condition number | **34,258** |
| Largest singular value | 213.90 |
| Smallest singular value | **0.00624** |
| Singular values below 0.05 | 2 |
| Singular values below 0.01 | 1 |

A condition number above ~30 already signals interpretability risk in a linear model; 34,258 means the fitted coefficient vector is only weakly identified. Small perturbations of the training sample can rotate the coefficient vector substantially while leaving predictions almost unchanged. That is exactly what the five bags show (see `MODEL_COEFFICIENT_ANALYSIS.csv`): 13 of 64 features flip sign across members, and the total-population coefficients are near zero while the individual age-band coefficients are ±0.4 to ±1.05.

---

## 5. Why the redundancy matters here — and why it is not the whole story

Yihetang's SHAP total is **−0.3422** (baseline 0.4296 → 0.0874). Grouped (`YIHETANG_64_FEATURE_SHAP_ANALYSIS.csv`):

| Group | Points | Share of negative mass |
|---|---|---|
| Population age distribution (12) | **−25.48** | 50 % |
| Population and reachable population (5) | **−25.14** | 49 % |
| Residential characteristics (8) | −5.55 | — |
| F&B competition (10) | −0.89 | — |
| Demand generators (14) | +4.80 | — |
| Parking (3) | +6.94 | — |
| Road and public transport accessibility (12) | +11.09 | — |

The two population groups together account for **−50.6 points** of attribution, yet the positive and unlabelled samples have almost identical population levels (`pop_500m` mean 5,441 vs 5,336, Cohen's d ≈ 0.04; `pop_1000m` 21,215 vs 20,200, d ≈ 0.10). Age composition does not separate the classes either (all 12 age bands have |d| ≤ 0.14).

So the features that dominate the explanation have **essentially no class-discriminative power**, while carrying coefficients of ±0.4 to ±1.05. That is the definition of an unstable, collinearity-driven decomposition: the model splits one common population factor into large offsetting per-band coefficients, and for a location whose population sits ~1.3–1.7 standard deviations above the training mean, the offsets do not cancel.

Net coefficient sums per population block (mean across the five members):

| Block | Sum of mean coefficients | Sum of SHAP for Yihetang |
|---|---|---|
| 500 m (total + 6 bands) | **−0.658** | −0.288 |
| 1 km (total + 6 bands) | **+0.022** | −0.036 |
| 2 km + 3 km | −0.200 | −0.028 |

The 500 m block has a **net negative** population response. That is why the controlled test `POPULATION_SCALE_x0.5` raises the score from 8.74 to 44.59 while `POPULATION_SCALE_x2.0` drives it to 0.14 (see `PREDICTION_SENSITIVITY_RESULTS.json`). A model whose 500 m population response is net negative, for a task where the labelled and unlabelled samples do not differ in population, has not learned "high population is bad for F&B". It has fitted a collinear block whose individual coefficients are arbitrary.

---

## 6. What the redundancy does **not** prove

Correlation is not causation and redundancy is not automatically a defect:

1. **The prediction is not unstable.** The five members agree closely for Yihetang (0.0637–0.0984, σ = 0.0123) and the reproduced prediction matches the persisted one to 0.0 absolute error. Collinearity has not made the *output* erratic at this point in feature space.
2. **The rank is full.** No feature is an exact duplicate of another; the model can technically invert the design. The problem is interpretability and identification, not singularity.
3. **Dropping features would be a modelling change**, not a bug fix. Reducing 64 → 52 (the historical `baseline_plus_residential_52` variant) scored AUC 0.6983 versus 0.6998 for 64 — statistically indistinguishable, and it removes the age block that produces most of the current explanation. That is a *future* decision for the owner, not part of this audit.

## 7. Conclusion

- **Redundant feature groups: CONFIRMED.** Four structural identities are demonstrated numerically, not inferred.
- **Collinearity is severe: CONFIRMED** (41 features with VIF > 10; condition number 34,258).
- **Collinearity is a contributing factor to Yihetang's low score: CONFIRMED.** It is what turns a near-zero class difference in population into a −50.6-point attribution.
- **Collinearity is the sole root cause: NOT SUPPORTED.** The score is exactly reproducible and the members agree; the deeper issue is that the model's population block encodes an association the data does not support (see the root-cause report, hypotheses H7/H9/H13).
