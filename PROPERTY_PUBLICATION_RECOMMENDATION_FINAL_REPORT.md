# Property Publication, Recommendation Integration and Media Recovery — Final Report

Branch: `merge_jed_branch_2`
Commit inspected: `0baec68d4d57dd144553a492ddf5338172518c24`
Date: 2026-12-06

**Result:** targeted implementation and verification are complete. Publication-aware candidate retrieval, cache invalidation and media resolution are fixed. Live TC03 publication-transition API testing and mobile screenshots remain unavailable because the authoritative test cluster was not running and no device was attached; these are recorded as limitations, not as passes.

---

## 1. Confirmed root causes

### RC-01 — Recommendation batch cache ignored the candidate dataset state

`RecommendationGenerationService._inputs_hash()` covered the preference profile, filters, limit, scoring version, Layer-1 variant/artifact and artifact checksum. It did **not** include publication state, candidate population changes, rental/characteristic edits, geospatial measurement revisions or prediction revisions. With identical preferences the hash stayed unchanged, so `store.latest()` returned an old batch without re-reading the eligible population.

### RC-02 — Operational measurement lookup required a research catalogue reference

`RecommendationCandidateRepository._OPERATIONAL_SELECT` resolved `property_inference_features` and `property_population_spatial` through `coalesce(sitewise_property_id, rental_properties.catalogue_id)`. Owner-created approved properties with no subject link and null `catalogue_id` had a null lookup key. Property 11992 does obtain a genuine LSPM score from the spatial feature resolver, but the candidate row's own measurement documents were not addressed correctly.

### RC-03 — Catalogue media resolution had no direct numeric-operational path

`FypPropertyRepository.get_catalogue_photos()` and its batch variant resolved photos only through a verified subject link or `rental_properties.listing_id`. Property 11992 has neither, so `/catalog/properties/11992` returned 200 with `photos = []` while `/explore/properties/11992` returned the real photo.

### RC-04 — Recommendation/search cards used the legacy panorama resolver

`PropertyInsightsService._panorama()` and `panoramas_by_catalogue_ids()` join `fyp.property_subject_links` to `fyp.virtual_tour`. Property 11992 has an approved, published `fyp.panoramas` record but no virtual-tour row, so cards and the mobile hero reported no panorama while `/api/v1/360/published/properties/11992` returned `ready`.

### RC-05 — Mobile hero coupled the 360° chip to Location Insights

`_heroWithPanorama()` passed only `snap.data?.panorama.readyUrl` from the catalogue insights request. Media availability was therefore decided by a model/legacy-metadata endpoint rather than the dedicated published-panorama endpoint.

---

## 2. Implemented source-code changes

| File | Function / area | Change |
|---|---|---|
| `backend/src/sitewise/repositories/recommendation_candidate_repository.py` | `candidate_revision()` | New SHA-256 revision digest over operational lifecycle/characteristics, research catalogue set, geospatial snapshots, feature freshness and inference snapshots. Optional-table failures degrade safely. |
| same | `_OPERATIONAL_SELECT` | Measurement/population LATERAL lookups now fall back to `rp.id::text` when no verified catalogue reference exists. |
| `backend/src/sitewise/services/recommendation_generation_service.py` | `_inputs_hash()`, `generate()` | Candidate revision is now part of the generation input hash; each stored result carries `generation_candidate_revision`. A publication or measurement change produces a new batch instead of reusing the old one. Historical batches are untouched. |
| `backend/src/sitewise/repositories/fyp_property_repository.py` | `get_catalogue_photos()`, `get_catalogue_photo_urls_batch()` | Added a direct approved+published numeric operational ID target, with preserved priority: verified link → canonical catalogue row → numeric operational ID. No cross-property merging. |
| `backend/src/sitewise/services/property_insights_service.py` | `panoramas_by_catalogue_ids()` | Added canonical `fyp.panoramas` fallback for numeric IDs not resolved by the legacy subject-link/virtual-tour chain; signed view URLs are produced through the existing capture storage service. |
| `fyp_mobile_app/lib/features/listing/presentation/pages/entrepreneur_property_detail_mobile_page.dart` | `_publishedPanoramaFuture`, `_loadPublishedPanoramaUrl()`, `_heroWithPanorama()`, `_tourFact()`, `_tourState()` | Published 360° media is read from `/api/v1/360/published/properties/{id}` independently of Location Insights. Hero chip and 360° fact cell use the same dedicated result. |

No schema migration, model artifact, feature definition, formula, storage policy, ownership evidence, panorama record, property identity mapping or training dataset was changed. No artificial `MD-` link was created and no duplicate property was inserted.

---

## 3. Candidate retrieval evidence before and after approval

All candidate-transition checks ran inside a single **rolled-back** transaction on the operational database. No test row or state change was committed.

| Check | Result |
|---|---|
| Property 11992 with `is_published = false` | `0` operational candidates |
| Same property with `is_published = true`, approved | `1` operational candidate |
| Candidate identity after publication | `property_id = 11992`, title "Taman Bunga Raya Ground Floor F&B Shoplot – Yihetang", `catalogue_ref = null`, rent RM7,500 |
| Duplicate identity check | Unique IDs; no false `MD-02926` association |

The administrator final-decision path already writes `is_published`, `published_at`, panorama publication and `verification_audit` actions in one transaction (`property_verification_service._set_final_publication()`). The new candidate revision reads the resulting operational changes, so publication is reflected on the next recommendation request.

---

## 4. Cache invalidation verification

| Check | Result |
|---|---|
| `candidate_revision()` before an in-transaction rent edit | captured |
| `candidate_revision()` after rent edit | **changed** |
| `_inputs_hash()` with same preferences/filters/model before vs after revision change | **changed** |
| `_inputs_hash()` after geospatial `last_calculated_at` revision | **changed** |

This confirms that identical entrepreneur preferences no longer reuse a batch produced against an older eligible population or older measurement state. The store continues to save new batches; old batches remain in history and are not presented as current once their hash differs.

Full API-level TC03 (generate → approve/publish → generate with identical preferences) was not executed because the authoritative test cluster was unavailable; the verification above exercises the exact hash/revision mechanism without committing data.

---

## 5. Recommendation scoring evidence

Fixed preferences: v3, café/coffee concept, dine-in, high nearby population, mid segment, walking access, target residents/office workers, max rent RM6,000, min 1,200 sq ft, moderate competition tolerance.

| Field | Value |
|---|---:|
| LSPM (`Expanded64_v2_candidate`) score | `0.08741093050482532` |
| LSPM input features / state | 64 / `ready` |
| PPRE preference score | `0.6625747756729811` |
| PPRE final score | `0.25996008405527204` |
| Scoring basis | `pu_0.70_preference_0.30_q4_high_nearby_population` |
| Formula recomputation error | `0.0` |

Dynamic component weights remained: target market 0.35, budget 0.15, accessibility 0.10, competition 0.10, physical 0.10, size 0.10, parking 0.05, property type 0.05.

Authenticated search response for `query = Yihetang`:

- status `200`; one row, `property_id = 11992`, `is_published = true`.
- `research.pu_score = 8.741093050482531` (0–100 scale), `pu_available = true`, source `expanded64_live_inference`.
- `recommendation.available = false` with `score = null` because the search endpoint intentionally performs requirement-fit ordering only; PPRE scoring is produced by the generation endpoint. This is the required distinction between candidate inclusion and final top-ranked visibility.

---

## 6. Photograph and panorama verification

Authenticated API evidence (LOCAL_JWKS entrepreneur identity, real backend verification path):

| Endpoint / card | Before | After |
|---|---|---|
| `GET /catalog/properties/11992` | `photos = []` | **photo 6127**, primary, correct public URL |
| `GET /explore/properties/11992` | 1 photo | 1 photo, unchanged |
| `GET /catalog/11992/insights` | panorama unavailable | panorama still unavailable — expected, legacy resolver intentionally unchanged |
| `GET /360/published/properties/11992` | ready | ready, approved, 3,600 s signed view URL |
| Recommendation search card | photos 0, panorama unavailable | **1 photo**, panorama `available = true`, signed ready URL |

Storage checks:

- Photo object: HTTP 200, `image/jpeg`, 7,516,807 bytes.
- Panorama signed URL: HTTP 206 range GET, `image/jpeg`, total 2,046,174 bytes.

Signed URL query values were redacted from the local evidence file; no bucket policy was changed.

---

## 7. TC01–TC10 results

| Test | Status | Evidence |
|---|---|---|
| TC01 unpublished property excluded | **Pass** | Rolled-back transaction: 0 operational candidates. |
| TC02 publication adds candidate | **Pass** | Rolled-back transaction: 1 candidate with correct identity. |
| TC03 identical preferences after publication reconsider property | **Partial** | Candidate/input hashes changed as required; full API generate-after-publish run blocked by unavailable test cluster. |
| TC04 genuine LSPM and PPRE score | **Pass** | LSPM 0.08741093; PPRE final 0.25996008. |
| TC05 measurement arrival/ revision reconsideration | **Pass (mechanism)** | Measurement timestamp revision changed `candidate_revision()`; full model reinference API run not executed. |
| TC06 unpublish/reject removes eligibility | **Pass (rolled back)** | Unpublished state produced 0 candidates. |
| TC07 no duplicates / catalogue compatibility | **Pass** | Unique IDs; 11992 has no catalogue reference; MD-02926 remains mapped to 925. |
| TC08 property 11992 retrieved and scored | **Pass** | Candidate, LSPM, PPRE, photo and panorama verified. |
| TC09 media displayed through mobile details | **Partial** | APIs and search cards return correct photo/panorama; mobile code now reads dedicated endpoint and analyzes cleanly. No device screenshot captured. |
| TC10 70/30 formula unchanged | **Pass** | Recomputed final score error `0.0`; weights unchanged. |

---

## 8. Static verification

- Backend `py_compile`: passed for all changed Python modules.
- Flutter `dart analyze` on the changed Property Details page: 0 errors / 0 warnings.
- Authenticated backend harness: `/auth/me` 200; API evidence written to `.workbuddy-ai/tmp/media_api_evidence.json` with signed URLs redacted.
- Candidate/scoring evidence: `.workbuddy-ai/tmp/publication_recommendation_evidence.json`.
- Database test-isolation safeguard remained enabled; no `SITEWISE_TEST_ISOLATION=off` was used.

---

## 9. Remaining limitations

1. The authoritative test cluster on port 5544 was not running (`connection refused`). Controlled transitions were therefore executed in a rolled-back transaction on the operational database; no committed test fixtures were created.
2. TC03 and TC05 are verified at the revision/hash layer, not through a full generate API after a live administrator publication. A final acceptance run should repeat them on the authoritative test cluster.
3. No mobile emulator/device was available; TC09 has API and code evidence but no screenshot.
4. Identity evidence uses the repository's `LOCAL_JWKS` harness with a real entrepreneur subject. It proves backend verification and resolution, not Supabase token issuance.
5. Search cards intentionally omit a PPRE model score; PPRE scoring remains in the generation endpoint.
6. The batch cache change changes new hashes only; pre-existing stored batches retain their historical hashes by design.

---

## 10. Conclusion

The publication-to-recommendation gap is closed at the retrieval and cache-identity layers: approved published operational properties are eligible without a research catalogue ID, media is resolved through numeric operational identity, and recommendation batches cannot remain unchanged after publication, property edits or measurement revisions. Property 11992 now returns its real photograph and published panorama through catalogue, Explore and recommendation-search paths, and receives a genuine LSPM score plus a PPRE score under the unchanged 70/30 formula. Full live publication-transition and mobile-device acceptance remains outstanding for the reasons above.
