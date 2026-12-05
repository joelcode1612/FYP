# SiteWise Location Intelligence — UI Cleanup and Backend Integration Recovery

## Conclusion

The Location Intelligence tab was not suffering from a model or measurement failure. The authoritative prediction and SHAP explanation were already persisted for property 11992. The regression was introduced by the admin read path: the Location Intelligence endpoint returned a measurement-only projection, and the targeted refresh on tab selection overwrote the review detail's genuine score and explanation with null values.

The visible Measurement Recovery panel has been removed from the normal admin review interface. Backend recovery services and endpoints remain intact. The Location Intelligence endpoint now returns one coherent payload containing both the measurements and the prediction/explanation produced from that exact fenced vector.

## Root causes

### Missing Location Suitability

`GET /api/v1/staff/properties/{id}/location-intelligence` used `informational_measurements()`, which deliberately excludes inference fields. The UI's `_refreshLocation()` replaced the detail payload with that measurement-only projection. The result had `available: true` because measurements existed, but `score: null`, so the suitability component rendered “Location analysis is not available yet.”

The underlying record was valid:

- model: `Expanded64_v2`
- model version: `Expanded64_v2_candidate`
- persisted score: `0.08741093050482532`
- prediction state: `current`
- no required inputs missing

### Missing feature contributions

Same root cause. `explanation` is an inference field and was excluded from the measurement-only projection. The persisted SHAP explanation contains 64 contributions, a baseline association of `0.4295716487805584`, and reconciles with the displayed score.

### Missing location details

Two contributing factors:

1. Earlier in the recovery work, `SITEWISE_AGE_RASTER_DIR` was not configured, so the `age` category settled as `unavailable` for affected properties.
2. The measurement-only projection did not carry the inference fields; it did carry measurements. Once the raster path was configured and the existing worker drained the queue, all 69 displayed measurement rows became available.

No value was inferred from district proportions and no unavailable measurement was converted to zero.

## Modified files

### Frontend

- `fyp_jaspr_web/lib/features/property_verification/presentation/components/location_intelligence_panel.dart`
  - Removed Measurement Recovery heading, state statement, row count, all three buttons and category retry buttons.
  - Added mutually exclusive `loading`, `failed`, `not_calculated`, `unavailable` and `success` states.
  - Preserved 500 m / 1 km selectors and radius-dependent rendering.
- `fyp_jaspr_web/lib/features/property_verification/presentation/components/verification_detail_view.dart`
  - Removed recovery action callbacks and busy/notice state.
  - Kept targeted location refresh and polling based on genuine backend state.
  - Avoids redundant refresh on tab selection when a current payload is already loaded.
- `fyp_jaspr_web/web/admin_property_review_accessibility.css`
  - Removed recovery-specific styling; added compact state-card styling.

### Shared logic

- `shared_logic/lib/src/domain/entities/property_verification.dart`
  - Added `measurementsAvailable`, `predictionPending`, `predictionUnavailable`, and `missingRequiredInputs` decoding.

### Backend

- `backend/src/sitewise/services/expanded64_enrichment.py`
  - Added `INFERENCE_KEYS` and `location_intelligence_projection()`.
  - The projection reads one fenced state with `read_score=True`, then combines measurement reports with genuine score/explanation fields.
- `backend/src/sitewise/api/v1/property_verification.py`
  - Location Intelligence read endpoint now uses the combined projection.
  - Existing analyze/recalculate/retry and worker endpoints remain unchanged and available for maintenance workflows.
- `backend/tests/test_expanded64_recovery.py`
  - Added regression coverage proving the projection preserves score and explanation.

## Relevant database tables and API endpoints

### Tables

- `fyp.rental_properties` — property identity and coordinates.
- `fyp.property_geospatial_features.expanded64_measurements` — measured values, sources, methods, validation, coordinate hash and calculation version.
- `fyp.property_geospatial_features.pu_inference_snapshot->expanded64` — persisted prediction, model identity and SHAP explanation.
- `fyp.property_enrichment_category` — per-category queue state and failure reasons.

### Endpoints

- `GET /api/v1/staff/properties/{property_id}/location-intelligence` — read path repaired.
- `POST /api/v1/staff/properties/{property_id}/location-intelligence/analyze` — preserved maintenance recovery.
- `POST /api/v1/staff/properties/{property_id}/location-intelligence/recalculate` — preserved.
- `POST /api/v1/staff/properties/{property_id}/location-intelligence/retry/{category}` — preserved.
- `GET /api/v1/staff/properties/location-intelligence/worker` — independent worker readiness.

## Actual model and inference path

1. `persisted_association(..., read_score=True)` reads measurements and prediction snapshot.
2. The vector is fenced by coordinate hash, calculation version, definition version, model name, model version, model checksum and feature digest.
3. When a new measurement settles, `_save_expanded_prediction()` calls `_score_property()` with `Expanded64_v2`.
4. `ShapExplainer.explain()` generates contributions from the same vector and the repository reference background.
5. `explain_prediction()` verifies that the baseline plus contributions reconstructs the persisted score before persistence.
6. The admin endpoint now returns that exact score and explanation alongside the measurement report.

No model artifact, scoring formula, feature weight or dataset was modified.

## Verification evidence

### Automated

- Focused backend suite: **44 passed**.
- Dart analysis: **no issues** in changed Jaspr and shared-logic files.
- Jaspr client build: **succeeded**.
- Python compile check on changed backend modules: **passed**.
- Built JS does not contain `Measurement recovery`, `Run missing measurements`, `Recalculate everything` or `Refresh results`.

### Runtime API

Property 11992:

- HTTP 200.
- Score: `0.08741093050482532`.
- Model: `Expanded64_v2` / `Expanded64_v2_candidate`.
- Coverage: 69/69 displayed rows, zero display gaps, zero orphaned entries.
- SHAP: 64 contributions, 32 positive and 32 negative, baseline `0.4295716487805584`.
- Example age measurement: `pop_age_0_14_500m = 1511`.

Regression property 11991:

- HTTP 200.
- Same genuine model/version.
- 69/69 coverage.
- 64 SHAP contributions, 33 positive and 31 negative.

## Acceptance criteria

| ID | Result | Evidence |
|---|---|---|
| LI-01 | Pass | Recovery component removed from source and built JS. |
| LI-02 | Pass | All three buttons absent from source and built JS. |
| LI-03 | Pass | Property 11992 API returns 69/69 measured rows. |
| LI-04 | Pass | Genuine score `0.08741093050482532` returned. |
| LI-05 | Pass | 64 SHAP contributions reconcile with the displayed score. |
| LI-06 | Pass at API/contract level | All supported measurement fields are present in the API payload and decoded by the entity. Browser rendering not screenshot-confirmed. |
| LI-07 | Pass by implementation | Radius switch reuses one payload containing both radii; no duplicate per-radius requests. Browser interaction not screenshot-confirmed. |
| LI-08 | Pass | Missing values remain null/unavailable; measured zero remains distinguishable. |
| LI-09 | Pass | Targeted location refresh and polling retained; no manual refresh required. |
| LI-10 | Pass by implementation | Mutually exclusive state branches; no stale status beside loading. Browser state transitions not screenshot-confirmed. |
| LI-11 | Pass | No analyze/recalculate call added to tab open; recovery endpoints preserved. |
| LI-12 | Pass | Changes limited to Location Intelligence files. |
| LI-13 | Pass | No model, weight, formula or dataset modifications. |
| LI-14 | Pass | Property 11991 verified with valid score and explanation. |

## Screenshots

A page-level before screenshot and an after screenshot were captured in the WorkBuddy Browser during the session, but the browser automation could not reliably focus and activate the Location Intelligence tab for a tab-specific image. The tab-specific before/after screenshots remain outstanding. API and build evidence above confirm the data and UI source changes.

## Outstanding limitations

- Tab-specific before/after screenshots are outstanding.
- Browser-level interaction checks for LI-06, LI-07 and LI-10 were not completed; these criteria are verified at contract/source level only.
- No recovery action is exposed in the normal review UI by design. Maintenance recovery remains available through the preserved API endpoints and should be surfaced only in a separate maintenance workflow if the owner requires a UI.
