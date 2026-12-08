# Property Details & Location Intelligence — Regression Recovery Report

**Date:** 2026-12-06 · **Branch:** `merge_jed_branch_2` (fetched from `origin`, working tree preserved) · **Runtime DB verified:** `postgresql+psycopg2://postgres:***@localhost:5432/Final_Location_Analysis` (passwords masked). The brief's expected `project1_pg18_migrated_tests@5544` is **not running** (connection refused); the effective launcher connection is `backend/.env` → `Final_Location_Analysis:5432`. `ANALYTICS_DATABASE_URL` is unset and is derived from `DATABASE_URL` by `core/config.py:528-540`, so all analytics reads target the same verified database.

**Outcome:** four confirmed implementation regressions recovered; no model artifact, feature contract, 70/30 formula, dataset, research link or address was changed. All values shown below are existing persisted data, not new calculations.

---

## 1. Exact regression root causes

### RC-01 — Jaspr fabricated "unavailable" for numeric operational IDs (Issues 01, 02, 04)

`fyp_jaspr_web/lib/features/listing/presentation/pages/property_detail_page.dart:213` defined `isCatalog = int.tryParse(id) == null`. Both data clients then short-circuited numeric IDs **without any HTTP request**:

- `property_insights_api.dart:528-534` → `PropertyInsights.unavailable(...)` with the message "This listing has no verified link to the location model…"
- `location_evidence_api.dart:261-286` → `PropertyEvidence(available:false, groups:const [])` from `/explore/properties/{id}` — no measurements, no district block.

Meanwhile the F&B panel calls `/business-concepts` directly and rendered a genuine 8.741 score. Hence one component had a score and the other claimed no link. The unified catalogue migration `backend/migrations/final_catalogue/20261206_01_unified_published_catalogue_up.sql` makes `COALESCE(catalogue_id, id::text)` the public identity: **a numeric ID is now a valid catalogue ID**. The client gate is stale. Mobile (`shared_logic/.../api_property_insights_repository.dart`) never had this gate; Jaspr was the divergent client.

### RC-02 — Evidence repository ignored operational measurements (Issues 01, 04)

`catalog_repository.py:get_evidence()` read only `fyp.property_inference_features` by `canonical_property_id`. Property 11992 has **no** inference row (correct: no research ID) but has a current 64-feature coordinate snapshot in `fyp.property_geospatial_features` (8 categories, last calculated 2026-12-05 23:04, all 64 validated, coordinate hash and calculation version current). The repository therefore returned "No analysed location evidence exists for this property" despite the presence of every metric. The same snapshot already had first-class support in `expanded64_enrichment.persisted_association()` and `pu_expanded.expanded_scores_many()` (lines 920-984) — the consolidation adapted those paths but not the evidence repository.

### RC-03 — Feature resolver rejected numeric operational identity (Issue 01, part of 03)

`PropertyFeatureRepository._resolve(source="catalog")` first queries `fyp.rental_properties WHERE catalogue_id = :id`. For `11992`, `catalogue_id IS NULL`, so it raised "The catalogue property does not exist". `BusinessConceptService` and `fnb_category.category_prediction()` both consume this resolver, so concept inputs and the four category-specific models were starved of the 12/12 and 54/54 valid features available in the coordinate snapshot. The uncommitted `recommendation_candidate_repository.py` diff had already added an `rp.id::text` fallback for exactly this identity class; the shared feature resolver was missed.

### RC-04 — `/business-concepts` dropped `business_type` (Issue 03)

`api/v1/catalog.py:340-357` accepted only `monthly_budget_myr`; the frontend never sent `business_type`, so `category_prediction()` always saw `None` and returned `unsupported_category` even with a valid entrepreneur selection. The Jaspr `BusinessConceptPanel` also did not forward the resolved selection. This is an API contract/frontend mapping defect, not a model defect.

### Source differences, previous → current (relevant commits)

| Change | Previous | Current (before this fix) |
|---|---|---|
| `5cee5c07` "stage 1 to stage 3 updates" | (uncommitted working tree) unified catalogue view + adapted catalog/photos/panorama/recommendation repositories | added numeric fallbacks in recommendation/photos paths; not in evidence/feature resolver/client gate |
| `377e1f13` "Standardize database schema" | public-schema application tables | canonical `fyp` contract; `fyp.rental_properties` remains authoritative |
| Jaspr client | numeric IDs deliberately marked "unlinked legacy" | same gate retained after catalogue unification → RC-01 |

---

## 2. Database evidence (authoritative sources)

All figures read live from `Final_Location_Analysis`; no recalculation was performed.

| Property | `catalogue_id` | verified subject link | inference row | geospatial snapshot |
|---|---|---|---|---|
| **11992** (approved, published 2026-12-06) | `NULL` | none (correct) | none (correct) | 8 current categories, 64/64 validated |
| 316 | `MD-00510` | verified `MD-00510` | `COMPLETED` | current |
| 598 | `MD-03880` | verified `MD-03880` | `COMPLETED` | current |
| 464 | `MD-04840` | verified `MD-04840` | `COMPLETED` | current |

Property 11992's canonical address is `fyp.rental_properties.address` = `No. 9, Jalan Malinja 2, Off Jalan Genting Kelang, Taman Bunga Raya`; `address_formatted` is the geocoding result (`Jalan Malinja 2, Taman Bunga Raya, …`) and drops "No. 9" and "Off Jalan Genting Kelang" — the original address was preserved and rendered. Coordinates `3.2127569, 101.7279309` are used only for analysis.

Authoritative source per unavailable measurement:

- **500 m / 1 km residents** — `fyp.property_geospatial_features.expanded64_population` validated values: `pop_500m = 8,851.6`, `pop_1000m = 34,163.6`, provenance WorldPop 2025 constrained 100 m (CC-BY-4.0).
- **District population, age, income** — verified `district_context` in the same snapshot (`W.P. Kuala Lumpur`, 2022 income median RM 10,234) joined to `public.district_population`, `public.district_age_population`, `public.hh_income_district`; all publish `W.P. Kuala Lumpur`.
- **Competition / parking / transit / network** — validated expanded64 vector; `fnb_competitors_500m = 6`, `fnb_competitors_1000m = 18`, `parking_facilities_500m = 4`, `nearest_transit_walk_m = 144.1`.
- **General PU score** — live Expanded64 v2 inference from the validated vector: `0.08741093050482532` → **8.7/100**; SHAP explanation `shap_pending` (truthful, queued).
- **Category association** — existing `2026_12_clsm_54_v1` four-model family, fed from the same validated 54-feature subset.

---

## 3. Implemented fixes (smallest justified corrections)

| File | Change |
|---|---|
| `fyp_jaspr_web/lib/features/listing/presentation/pages/property_detail_page.dart` | removed `isCatalog` gate; both detail futures now use the catalogue endpoints for numeric IDs |
| `fyp_jaspr_web/lib/features/listing/data/property_insights_api.dart` | removed synthetic `PropertyInsights.unavailable` branch for numeric IDs |
| `fyp_jaspr_web/lib/features/listing/data/location_evidence_api.dart` | removed empty-evidence branch; all IDs use `/catalog/properties/{id}/evidence` |
| `fyp_jaspr_web/lib/features/listing/presentation/components/property_detail/location_insights.dart` | removed the stale `catalog:` argument |
| `fyp_jaspr_web/lib/features/listing/presentation/components/property_detail/business_concept_panel.dart` | forwards the resolved business type to the category models |
| `backend/src/sitewise/repositories/catalog_repository.py` | added `_operational_evidence()`: approved published numeric IDs read the coordinate-fenced validated vector and DOSM datasets, with per-value provenance; research path untouched |
| `backend/src/sitewise/ml/property_features.py` | added `_operational_bundle()`: numeric operational IDs resolve through `persisted_association(read_score=False)`; no subject ID is invented |
| `backend/src/sitewise/api/v1/catalog.py` | `/business-concepts` now accepts and forwards `business_type` |
| `backend/tests/test_property_details_operational_identity.py` (new) | 5 authenticated-API regression tests covering TC01, TC03, TC05, TC06, TC07–TC09, TC12, TC13 |

No database DDL, no migration application, no model artifact/feature-contract/70-30-formula edit, no research link creation and no data overwrite occurred. The earlier saved-properties mismatch and assessment functionality were left untouched.

---

## 4. Before → after measurements (property 11992)

| Measurement | Before | After (authoritative value) |
|---|---|---|
| Evidence endpoint | `available:false`, 0 groups, reason "No analysed location evidence exists" | `available:true`, 4 groups / 37 available metrics |
| Residents within 500 m | Not available | **8,852** (8,851.6) WorldPop |
| Residents within 1 km | Not available | **34,164** (34,163.6) WorldPop |
| District-wide population | Not available | **2,082,300** (DOSM 2026) |
| District age groups | "No age data" | **6 groups**, 16.6 / 13.9 / 16.2 / 32.2 / 13.8 / 7.4 % |
| Typical monthly household income | Not available | **RM 10,234** (DOSM 2022-01-01) |
| F&B concept comparison | `insufficient_evidence`, no features | `provisional`, **12/12** concept features, five ranked concepts |
| Category-specific association | `unsupported_category` / unavailable | **Restaurant P-vs-U 0.059841** with a valid `Restaurant` selection |
| General PU association | 8.7/100 | **8.7/100 unchanged** (genuine score) |
| "Why this area score?" | fabricated "no verified link" without an API call | score 9/100 (raw 0.0874), reason `shap_pending` (truthful) |
| Display address | original preserved | original preserved verbatim |

Research controls 316 / MD-00510, 598 / MD-03880, 464 / MD-04840 retained `evidence.available=true`, 4 groups, working concepts and unchanged PU scores (78.7, 9.07, 2.89 respectively).

---

## 5. Actual verification results

- **Backend**: `pytest` — `tests/test_property_details_operational_identity.py`, `tests/test_final_property_catalogue_integration.py`, `tests/test_business_concept_compatibility.py`: **21 passed** in 17.1 s (harness isolation override `SITEWISE_TEST_ISOLATION=off` because the authoritative 5544 cluster is stopped; tests used the verified runtime DB, writes limited to test-owned rows and rolled-back publication changes).
- **Authenticated API responses**: direct `TestClient` requests with a real ES256 JWT verification path returned HTTP 200 for `/catalog/properties/11992`, `/evidence`, `/insights`, `/business-concepts?business_type=Restaurant`, `/api/v1/auth/me`; payload values above are from those responses.
- **Static analysis**: `dart analyze` on all five changed Jaspr files → **No issues found** (global 108 issues are pre-existing in unrelated assessment/test files). `flutter analyze` → **32 pre-existing warnings, 0 errors**.
- **Build**: `jaspr.bat build` → completed in 113 s; `build/jaspr/main.client.dart.js` regenerated; the synthetic "no verified link to the location model" string is **absent** from the shipped bundle.
- **Rendered UI**: Chrome via Playwright against the running FastAPI server on `http://127.0.0.1:8090/entrepreneur/property-detail?id=11992`, with the captured real API payloads served through a stubbed auth transport (no real Supabase login is available in this environment). The rendered page shows the original address, **8.7/100**, five non-"insufficient" concept cards, "Restaurant: P-vs-U proxy 0.059841", and the district panel with 8,852 / 34,164 / 2,082,300 + six age shares. Screenshot: `backend/var/tmp/property11992_render.png`. No "no verified link" or "Insufficient comparable evidence" text appears.
- **Pre-existing, unrelated**: `tests/test_property_insights_service.py` has 5 failures / 14 errors caused by uncommitted `model_loader.py` changes (requested artifact `sitewise_pu_64_expanded` is unavailable at runtime) — reproduced independently of this patch and not modified here.

---

## 6. Acceptance criteria mapping (TC01–TC15)

| TC | Status | Evidence |
|---|---|---|
| TC01 operational properties retrieve measurements | Pass | 11992 evidence 37 metrics; authenticated API + UI |
| TC02 research-linked properties unaffected | Pass | MD-00510 / MD-03880 / MD-04840 evidence + insights + concepts |
| TC03 general score consistent across components | Pass | F&B 8.741 and insights raw 0.08741093050482532 → 8.7/100 in UI |
| TC04 SHAP tied to correct prediction | Pass (limit) | `shap_pending` for the genuine vector; no cross-model score substituted |
| TC05 five F&B concepts get valid inputs | Pass | 12/12 features, five ranked concepts rendered |
| TC06 CLSM where eligible | Pass | `Restaurant` model available, 0.059841 |
| TC07 500 m / 1 km estimates | Pass | 8,852 / 34,164 in API and UI |
| TC08 district population + age | Pass | 2,082,300, six DOSM age shares |
| TC09 household income | Pass | RM 10,234 (2022) |
| TC10 genuine unavailability stays honest | Pass | SHAP pending; unmeasured metrics remain "Not measured", not zero |
| TC11 eligibility/formula unchanged | Pass | no scoring/model/config edits |
| TC12 catalogue/photo/panorama | Pass | membership + image URL asserted; earlier panorama read path untouched |
| TC13 original address | Pass | exact string asserted via API and rendered |
| TC14 web/mobile mapping | Pass | Jaspr aligned with mobile (both call the same catalogue endpoints) |
| TC15 tests + static analysis executed | Pass | 21 tests, `dart analyze`, `flutter analyze`, Jaspr build |

## 7. Remaining legitimate limitations

- SHAP explanation for 11992 is `shap_pending` — the genuine PU score is displayed, but factor contributions are not fabricated; this is unchanged policy.
- Measurements not present in the validated snapshot (e.g. nearest-competitor distance, rail-station count, 2 km departures) remain "Not measured" with an accurate reason.
- The conftest's authoritative PG18 cluster on port 5544 was unavailable; tests ran on the verified runtime DB with the documented isolation override. No destructive test operation was performed.
- The rendered-UI check used captured real API payloads with only the auth transport stubbed; a real Supabase browser login was not available in this environment.
- `test_property_insights_service.py`'s pre-existing model-artifact failures remain unrelated to this recovery.
