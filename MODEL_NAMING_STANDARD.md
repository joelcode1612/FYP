# SiteWise Model Naming Standard

Status: canonical descriptive naming for documentation, API descriptions and user-facing methodology copy.
Scope: naming only. No retraining, feature change, score change, artifact replacement or database migration.

Branch inspected: `merge_jed_branch_2`
Commit inspected: `0baec68d4d57dd144553a492ddf5338172518c24` (identical to `origin/merge_jed_branch_2` at audit time).

---

## 1. Canonical names

| Layer | Canonical descriptive name | Abbreviation | Legacy identifiers (preserved) |
|---|---|---|---|
| Location model | Location Suitability Prediction Model | LSPM | `Expanded64`, `Expanded64_v2`, `expanded64_v2` |
| Category models | Category-Specific Location Suitability Models | CLSM | `Four Category PU`, `Final 54`, `sitewise_clsm_four_category_pu` |
| Recommender | Personalised Property Recommendation Engine | PPRE | `Five-Question Recommender V3`, `recommender_v3`, `sitewise_rule_based_5q_dosm_v3_2026_11_11` |
| Enrichment service | Location Feature Enrichment Service | LFES | `Expanded64 enrichment`, `expanded64_enrichment`, `expanded64_worker` |
| Extractor | Geospatial Feature Extractor | GFE | `Expanded64CoordinateExtractor`, `expanded64_network`, `expanded64_feature_definitions`, `expanded64_display` |

Feature count and version are **metadata**, not the primary name. LSPM currently uses 64 features; each CLSM uses 54. Neither number belongs in the model's descriptive name.

---

## 2. LSPM

- Descriptive name: **Location Suitability Prediction Model**.
- Abbreviation: **LSPM**.
- Learning approach: Positive–Unlabeled (PU) learning.
- Current input dimension: **64 features** (metadata).
- Runtime artifact: `backend/src/sitewise/ml/Expanded64_v2.joblib`.
- Internal identifier: `Expanded64_v2` (preserved for deserialization, checksum pinning and API payloads).
- Model version: `Expanded64_v2_candidate`.
- Checksum: `03873dd73242fa4b40ed76861d3376397d957152661a2baef8599d48a188a7b4`.
- Score meaning: uncalibrated association with observed F&B locations in the positive–unlabelled research sample. It is not a business-success probability.

Use "Location Suitability Prediction Model (LSPM)" in methodology and technical descriptions. Keep `Expanded64_v2` in artifact loading, checksums, database/JSON keys and historical scripts.

---

## 3. CLSM

Collective name: **Category-Specific Location Suitability Models (CLSM)**.

| Business category | Descriptive model name | Artifact |
|---|---|---|
| Restaurant | Restaurant Location Suitability Model | `SiteWise_Restaurant_PU_RESEARCH_ONLY.joblib` |
| Café / Coffee | Café Location Suitability Model | `SiteWise_Cafe_Coffee_PU_RESEARCH_ONLY.joblib` |
| Bakery / Dessert / Beverage | Bakery, Dessert and Beverage Location Suitability Model | `SiteWise_Bakery_Dessert_Beverage_PU_RESEARCH_ONLY.joblib` |
| Fast Food / Takeaway | Fast Food and Takeaway Location Suitability Model | `SiteWise_Fast_Food_Takeaway_PU_RESEARCH_ONLY.joblib` |

Constraints preserved:

- Four independent binary P-versus-U models; outputs are **not comparable across categories**.
- Research-only; the artifacts' own warning says "NOT APPROVED FOR PRODUCTION".
- Not incorporated into the personalised recommendation formula.
- Existing artifacts, dataset lineage and deployment eligibility unchanged.

---

## 4. PPRE

- Descriptive name: **Personalised Property Recommendation Engine**.
- Abbreviation: **PPRE**.
- Legacy name: Five-Question Recommender V3 (preserved as a compatibility alias).
- Calibration artifact: `backend/src/sitewise/ml/recommender_v3.joblib`.
- Internal version: `sitewise_rule_based_5q_dosm_v3_2026_11_11`.
- Engine kind: **deterministic rule-based scoring engine**, not a trained machine-learning predictor.
- Existing formula (unchanged):

```text
Final Recommendation Score =
  (0.70 × Location Suitability Score) +
  (0.30 × Entrepreneur Preference Score)
```

Preserved: all preference components, Q4 dynamic component weights, eligibility constraints, missing-data policy (`exclude_and_renormalise`) and v1/v2/v3 preference compatibility. The 70/30 split and component weights remain a research baseline, not fitted or validated against business outcomes.

---

## 5. Geospatial services

| Legacy identifier | Descriptive name | Decision |
|---|---|---|
| `Expanded64CoordinateExtractor` | Geospatial Feature Extractor (GFE) | Descriptive alias; class/module rename deferred until serialization and import compatibility are proven. |
| `expanded64_enrichment.py` | Location Feature Enrichment Service (LFES) | Module rename deferred; compatibility wrapper required. |
| `expanded64_worker.py` | Location Feature Enrichment Worker | Descriptive documentation name; module name preserved. |
| `expanded64_network.py` | Geospatial Network Features | Module name preserved. |
| `expanded64_feature_definitions.py` | Location Feature Definitions | Module name preserved. |
| `expanded64_display.py` | Location Feature Display | Module name preserved. |

Reason for deferral: queue categories, migration identifiers, imports and persisted JSON keys still use `expanded64_*`. A module rename without an adapter would break persisted records and deployed workers. The canonical descriptive names are therefore applied in documentation and new descriptive constants, not by uncontrolled global replacement.

---

## 6. Usage rules

1. User-facing copy uses the descriptive name, never the artifact filename or internal identifier.
2. API payload fields that already exist (`expanded64_measurements`, `expanded64_*` queue categories, `source: "expanded64_v2"`) are persistence/API contracts and remain unchanged.
3. New documentation uses LSPM, CLSM, PPRE, LFES and GFE.
4. Historical research documents may retain legacy names when quoting the original study; the first mention should map the legacy name to the canonical name.
5. Do not rename a `.joblib` artifact or a serialized class/module path without a separately authorised migration and checksum update.
