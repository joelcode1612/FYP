# Naming Refactor Verification (CP-07)

Branch: `merge_jed_branch_2`
Commit: `0baec68d4d57dd144553a492ddf5338172518c24`
Environment: `backend/.venv` (Python), Dart/Flutter SDK, local repository only. No backend server, database or device was used.

---

## 1. Verification inputs

- LSPM: fixed zero vector of 64 features.
- CLSM: fixed zero vector of 54 features per category.
- PPRE: fixed `PropertyCandidate` and `PreferenceProfile` with three PU scores (`0.15`, `0.45`, `0.80`), `recommendation_priority = high_nearby_population`, `space_size_preference = standard_business_space`, max rent RM 6,000, minimum floor area 1,200 sq ft.
- SHAP: real rows from `backend/ml_reference/shap_background_64.csv` and the real category training CSV; no synthetic background.
- Numerical tolerance: exact equality for scores/weights/ranking; SHAP additivity tolerance is the implementation's own `max(1e-6, |output| × 1e-6)`.

The reproducible probe is `backend/scripts/verify_model_naming_refactor.py`.

---

## 2. Model loading

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | LSPM loads original artifact | **Pass** | `ModelLoader().load("Expanded64_v2")`: 64 features, checksum matched `03873dd7…` |
| 2 | All four CLSM models load | **Pass** | Restaurant, Café/Coffee, Bakery/Dessert/Beverage, Fast Food/Takeaway all loaded; 54 features each |
| 3 | PPRE loads calibration artifact | **Pass** | `load_snapshot()` verified calibration against domain constants; 955 population count |

---

## 3. Behavioural equivalence

Command:

```bash
cd backend
PYTHONPATH=src .venv/Scripts/python.exe scripts/verify_model_naming_refactor.py \
  --out ../.workbuddy-ai/tmp/model_naming_after.json \
  --compare ../.workbuddy-ai/tmp/model_naming_baseline.json
```

Result:

```text
EQUIVALENT: scores, weights and ranking are identical
{
  "lspm_zero_vector_score": 0.1519655949712144,
  "ppre_ranking": ["P3", "P2", "P1"]
}
```

| # | Criterion | Result |
|---|---|---|
| 4 | Identical inputs produce equivalent prediction scores | **Pass** — LSPM, all four CLSM scores and all three PPRE final scores identical |
| 5 | 70% location / 30% preference weighting unchanged | **Pass** — `pu_weight=0.70`, `preference_weight=0.30` |
| 6 | Dynamic preference component weights unchanged | **Pass** — every component value and effective weight identical |
| 7 | Recommendation ranking equivalent | **Pass** — `P3, P2, P1` before and after |

Fixed values:

| Case | PU score | Final score | Preference score |
|---|---:|---:|---:|
| P1 | 0.15 | unchanged | 0.8204180922668921 |
| P2 | 0.45 | unchanged | 0.8204180922668921 |
| P3 | 0.80 | unchanged | 0.8204180922668921 |

The exact final scores are stored in `.workbuddy-ai/tmp/model_naming_baseline.json` and `..._after.json`; the comparison script asserts equality rather than printing rounded values.

---

## 4. SHAP explanations

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 8 | SHAP explanations functional and reconcile with scores | **Pass** | CLSM Restaurant: `available=True`, `additivity_verified=True`, error `1.088e-14`. LSPM: baseline `0.5499800829532803`, association `0.2435420369893524`, contribution sum `-0.3064380459639278`, reconstructed `0.24354203698935245`, error `5.551e-17`. |

CLSM uses `TreeExplainer`/`LinearExplainer` and checks `base + sum(contributions) == model output`. LSPM uses `PermutationExplainer` and reports `baseline_association`, `positive_label_association` and per-feature contributions; the probe compares the reconstructed association with the reported association.

---

## 5. Application and API verification

| # | Criterion | Result |
|---|---|---|
| 9 | Location Intelligence calculations and workers functional | **Not live-tested.** Code paths were not modified; the naming module is import-only. |
| 10 | Existing API consumers compatible | **Static review pass; no live HTTP test.** No request/response field was removed or renamed; PPRE/PPRE config additions are additive. |
| 11 | Web and mobile applications compile | **Changed files pass static analysis.** `report_page.dart` (Jaspr) and `provider_property_detail_mobile_page.dart` (Flutter): no issues. Full Jaspr analysis still reports pre-existing errors in `location_intelligence_panel.dart` and related files, unrelated to this task. Mobile full `dart analyze lib`: 0 errors (4 pre-existing capture_360 warnings). |
| 12 | Every model and dataset remains accessible | **Pass** — all paths listed in `MODEL_DATASET_TRACEABILITY.md` are readable; no file moved or deleted. |
| 13 | Historical preference profiles use supported logic | **Not live-tested.** v1/v2/v3 mapping and weights were not edited; behavioural fixture used v3 only. |
| 14 | Security, authorisation, verification controls intact | **Static review pass.** No auth, RBAC, property-verification or ownership-evidence file was modified. |

### Backend test attempt

```bash
PYTHONPATH=src .venv/Scripts/python.exe -m pytest -q \
  tests/test_fnb_category_model.py tests/test_expanded_property_scores.py \
  tests/api/test_selected_pu_model.py
```

Result: **not executed**. The repository's test isolation guard refused the configured database:

```text
TEST ISOLATION REFUSED: 'Final_Location_Analysis' must never be a test target;
port 5432 is not the authoritative cluster port 5544.
```

No test was run against a non-authoritative database. This is an environment blocker, not a passing result.

---

## 6. Regression assessment

- No unexpected score, weight, feature-order or ranking change was observed in the fixed-input probe.
- The naming additions are import-only and do not alter any inference path.
- The only runtime-visible additions are descriptive fields in PPRE/PPRE-config descriptions; existing keys are unchanged.
- Unresolved items: live API/worker verification, live v1/v2 preference-profile regression, full web build (pre-existing Jaspr errors), and the CLSM artifact-manifest hash discrepancy.

---

## 7. Reproduction commands

```bash
# Load and smoke-test all artifacts
cd backend
PYTHONPATH=src .venv/Scripts/python.exe scripts/verify_model_naming_refactor.py

# Compare against the captured baseline
PYTHONPATH=src .venv/Scripts/python.exe scripts/verify_model_naming_refactor.py \
  --out ../.workbuddy-ai/tmp/model_naming_after.json \
  --compare ../.workbuddy-ai/tmp/model_naming_baseline.json

# Static analysis for the changed frontend files
cd ../fyp_jaspr_web && dart analyze lib/features/assessment/presentation/pages/report_page.dart
cd ../fyp_mobile_app && dart analyze lib/features/property_management/presentation/pages/provider_property_detail_mobile_page.dart
```
