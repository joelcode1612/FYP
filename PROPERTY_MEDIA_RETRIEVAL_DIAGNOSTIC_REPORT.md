# Property Photograph and 360° Panorama Retrieval Diagnostic Report

Status: **MEDIA-GATE-01 — investigation only. No application, API, database, identity mapping or storage change has been applied.**
Branch: `merge_jed_branch_2` (local HEAD `0baec68d4d57dd144553a492ddf5338172518c24`, equal to `origin/merge_jed_branch_2`).
Date: 2026-12-06.

---

## 1. Exact affected property identifiers

| Field | Value |
|---|---|
| Operational property ID | **11992** (`fyp.rental_properties.id`) |
| Property name | Taman Bunga Raya Ground Floor F&B Shoplot – Yihetang |
| Address | No. 9, Jalan Malinja 2, Off Jalan Genting Kelang, Taman Bunga Raya |
| Rental / size | RM7,500 / 1,500 sq ft |
| Verification / publication | `verification_status = approved`, `is_published = true`, `published_at = 2026-12-06 00:42:52+08` |
| `fyp.rental_properties.catalogue_id` | **NULL** |
| `fyp.rental_properties.listing_id` | **NULL** |
| `fyp.property_subject_links` row for 11992 | **None** (checked `property_id`, `subject_id`, `sitewise_property_id`) |
| Canonical research catalogue ID | **Not assigned** to this operational property |

A similarly named catalogue row exists — `MD-02926`, "Taman Bunga Raya Ground Floor Shoplot for rent (Near TARUMT Setapak)", RM7,500, 1,800 sq ft — but it is linked to operational property **925**, not 11992. It is **not** the Yihetang listing and must not be used as its media source.

---

## 2. Database media inventory

All queries were read-only against the configured operational database (`localhost:5432/Final_Location_Analysis`).

| Table | Finding |
|---|---|
| `fyp.rental_properties` | Row 11992 exists, approved and published. No catalogue/link identifier. |
| `fyp.property_photos` | **1 row**: id `6127`, `property_id = 11992`, `is_primary = true`, caption empty, created `2026-12-05 02:43:59+08`. URL is the public Supabase object `.../property-photos/listings/11992/a17b29d3960e1992770185fdef057fe0.jpg`. |
| `fyp.property_subject_links` | No row for `property_id = 11992`, `subject_id = '11992'` or `sitewise_property_id = '11992'`. |
| `fyp.virtual_tour` | **No row** for property 11992. This is the table used by the legacy insights panorama resolver. |
| `fyp.capture_sessions` | One completed session `9013d1ae-2c24-5f1e-ab26-89aad7ee8d74`, `property_id = '11992'`, `status = completed`, 44 frames, 44 `capture_frames` rows. |
| `fyp.panorama_jobs` | One job `bcf27b49-e836-46c7-b547-6be6c4fc56ad`, `status = done`, `progress = 100`, output `properties/11992/sessions/.../panorama.jpg`. |
| `fyp.panoramas` | One panorama `d49444c1-52df-4a87-8681-60c0486f1c9b`, `verification_status = approved`, `published_at = 2026-12-06 00:42:52+08`, 4096×2048, equirectangular 2:1, storage path `properties/11992/sessions/.../panorama.jpg`. |

The photo and panorama records are internally consistent and belong to the same operational property 11992. They satisfy the publication state: the listing is published and the panorama is approved with a non-null `published_at`.

---

## 3. Authenticated API response evidence

Identity method: a real ES256 JWT verified by the production FastAPI verifier against a locally served JWKS, using a real existing active entrepreneur user (`public.users`). This is the repository's `LOCAL_JWKS` harness: it proves backend resolution and rendering paths, **not** that Supabase issued the token. No token or signed credential is reproduced in this report.

| Endpoint | Status | Relevant result |
|---|---:|---|
| `GET /api/v1/auth/me` | 200 | Entrepreneur identity resolved. |
| `GET /api/v1/catalog/properties/11992` | 200 | Correct title/ID, `is_published = true`, `verification_status = approved`, `image_url = null`, **`photos = []`** despite the DB photo row. |
| `GET /api/v1/catalog/properties/MD-02926` | 200 | Different property (operational 925); `photos = []`. Not the Yihetang listing. |
| `GET /api/v1/explore/properties/11992` | 200 | Correct Yihetang name, `is_published = true`, **`photos` length 1** with the expected public photo URL. |
| `GET /api/v1/catalog/properties/11992/insights` | 200 | `panorama.available = false`, `status = unavailable`, reason "No completed 360° panorama is linked to this property." |
| `GET /api/v1/360/published/properties/11992` | 200 | `status = ready`, `available = true`, `panoramaId = d49444c1…`, `verificationStatus = approved`, signed `viewUrl`, `expiresInSeconds = 3600`. |
| `GET /api/v1/360/published/properties/MD-02926` | 404 | "No published panorama for this listing." Expected: wrong property. |
| `GET /api/v1/360/properties/11992/panorama` | 403 | Owner/agent management guard. Expected for an entrepreneur; not a media failure. |
| `GET /api/v1/360/properties/11992/panorama-state` | 403 | Assigned-agent guard. Expected. |
| `GET /api/v1/360/panoramas/{id}/view` | 403 | Management guard. Expected. |
| `GET /api/v1/virtual-tours/property/11992` | 403 | Legacy management guard. Expected. |

The authoritative panorama is retrievable through the dedicated published endpoint. The insights endpoint, which the mobile detail hero actually uses, reports it as unavailable.

---

## 4. Storage accessibility results

| Object | Check | Result |
|---|---|---|
| Public property photo | HTTP HEAD on the exact URL returned by Explore | **200**, `Content-Type: image/jpeg`, `Content-Length: 7,516,807`, `Access-Control-Allow-Origin: *`, `Cache-Control: private, no-cache`. |
| Published panorama | HTTP GET with `Range: bytes=0-1023` on the signed URL from `/360/published/properties/11992` | **206 Partial Content**, `Content-Type: image/jpeg`, `Content-Range: bytes 0-1023/2046174`. Signature TTL 3,600 s. |

No signed URL value is included here. No bucket policy, object ACL or publication control was changed. The media objects themselves are accessible from the network; the failure occurs before the image widgets receive a URL.

---

## 5. Frontend rendering evidence

| File / function | Observation |
|---|---|
| `fyp_mobile_app/lib/features/listing/presentation/pages/entrepreneur_property_detail_mobile_page.dart:246` `_loadProperty()` | Calls `ServiceLocator.properties.detail(id)` (catalogue endpoint) **first**. For numeric 11992 the catalogue endpoint returns HTTP 200 with an empty photo list, so the Explore branch at line 315 is never reached. |
| Same file, lines 311-321 | Explore would return one photo URL, but it is only used when catalogue lookup returns `null`, which it does not for a numeric operational ID. |
| `shared_logic/lib/src/data/mappers/catalog_property_mapper.dart:28` `_imageUrls()` | Correctly orders/deduplicates `row['photos']`; the list is empty because the API sent no rows. It also deliberately does not append `image_url`, which is null for this property. |
| `fyp_mobile_app/lib/shared/presentation/components/mobile_property_gallery.dart:107` `build()` | When `urls.isEmpty`, renders `MobilePropertyImage` — the illustrated shoplot placeholder. This is the observed screen. |
| `fyp_mobile_app/lib/shared/presentation/components/sitewise_network_image.dart:213` `build()` | Not implicated: it is never invoked because no URL reaches the gallery. |
| `fyp_mobile_app/lib/features/listing/presentation/pages/entrepreneur_property_detail_mobile_page.dart:91` `_insightsFuture` | Calls `ApiPropertyInsightsRepository.fetch(widget.propertyId)` → `/catalog/properties/{id}/insights`. |
| Same file, lines 1374-1382 `_heroWithPanorama()` | The 360° chip is passed only `snap.data?.panorama.readyUrl`. Since insights says unavailable, no chip is rendered even though the published panorama endpoint returns `ready`. |
| `shared_logic/lib/src/data/repositories/api_property_insights_repository.dart:19` `fetch()` | Decodes the insights payload and swallows request failures to `null`; it does not query the dedicated panorama endpoint. |
| `fyp_mobile_app/lib/shared/presentation/components/mobile_property_image.dart:47` `build()` | Uses `property.imageUrls` then `property.imageUrl`; both empty/null on the catalogue record for 11992. |

No mobile device was attached, so this is code-level rendering evidence plus live API/DB evidence; no screenshot was captured.

---

## 6. Confirmed root causes

### RC-01 — Photograph: catalogue-first resolution hides an operational photo set

The mobile detail route resolves a numeric operational ID through the catalogue endpoint first. `GET /catalog/properties/11992` succeeds with `photos = []` because `FypPropertyRepository.get_catalogue_photos()` resolves photos only through a verified `property_subject_links` row or `rental_properties.listing_id`. Property 11992 has neither. The Explore endpoint does return the photo, but the mobile fallback runs only when the catalogue request returns `null`/404, not when it returns a record with empty media.

Consequence: `MobilePropertyGallery` receives an empty URL list and renders the deterministic shoplot placeholder. The stored photo is valid; the failure is identity resolution and fallback policy.

### RC-02 — Panorama: the mobile hero reads the legacy insights resolver, not the authoritative published endpoint

`PropertyInsightsService._panorama()` and `panoramas_by_catalogue_ids()` join `fyp.property_subject_links` to `fyp.virtual_tour`. Property 11992 has no subject link and no `virtual_tour` row, so insights correctly reports "unavailable" **for that legacy chain**. The actual published panorama lives in `fyp.panoramas` and is served by `/api/v1/360/published/properties/11992`, which returns `ready`. The mobile hero never calls that endpoint.

Consequence: a valid approved+published panorama is hidden because the UI depends on the catalogue location-insights endpoint. This is not a storage, publication or authorization failure.

### RC-03 — Numeric vs catalogue ID behaviour

There is no canonical research catalogue ID for this owner-created listing. Code paths that assume `MD-`/`EP-` catalogue IDs or a verified subject link cannot resolve its media. `MD-02926` is a different property and must not be substituted.

---

## 7. Affected source files and functions

| File | Function / lines | Role |
|---|---|---|
| `backend/src/sitewise/api/v1/catalog.py` | `get_catalog_property()` ~124-159 | Returns `photos` from `get_catalogue_photos`; returns 200 with empty media for numeric 11992. |
| `backend/src/sitewise/repositories/fyp_property_repository.py` | `get_catalogue_photos()` 384-443 | Resolves photos through subject link / `listing_id`; no numeric-operational fallback. |
| `backend/src/sitewise/services/property_insights_service.py` | `_panorama()` 1163-1226; `panoramas_by_catalogue_ids()` 345-409 | Legacy `virtual_tour` + subject-link resolver used by insights and search cards. |
| `backend/src/sitewise/api/v1/public_panorama_publication.py` | `published_property_panorama()` 120-154 | Working authoritative panorama endpoint; not used by the mobile detail hero. |
| `backend/src/sitewise/services/capture_session_service.py` | `published_property_panorama()` 1462-1483 | Correct canonical `fyp.panoramas` query (approved + published). |
| `fyp_mobile_app/lib/features/listing/presentation/pages/entrepreneur_property_detail_mobile_page.dart` | `_loadProperty()` 246-327; `_heroWithPanorama()` 1374-1382; `_insightsFuture` 91-94 | Catalogue-first resolution; insights-dependent 360° chip. |
| `shared_logic/lib/src/data/mappers/catalog_property_mapper.dart` | `_imageUrls()` 28-41 | Correct decoder, but receives an empty list. |
| `fyp_mobile_app/lib/shared/presentation/components/mobile_property_gallery.dart` | `build()` 107-137 | Renders placeholder when URLs are empty. |
| `fyp_mobile_app/lib/shared/presentation/components/sitewise_network_image.dart` | `build()` 213-257 | Not implicated; no URL reaches it. |
| `shared_logic/lib/src/data/repositories/api_property_insights_repository.dart` | `fetch()` 19-32 | Insights-only panorama source. |

---

## 8. Proposed targeted fixes (not implemented — awaiting MEDIA-GATE-01)

1. **Photo fallback for numeric IDs (preferred minimal change).** In `_loadProperty()`, when the catalogue lookup returns a record whose `imageUrls` and `imageUrl` are empty and `int.tryParse(id) != null`, call `explore.detail(id)` and attach its `photos` to the same `CommercialProperty` record. Do not replace the catalogue record or change its identity.
2. **Backend catalogue photo resolution.** Alternatively/additionally, allow `get_catalogue_photos()` to recognise an exact numeric `fyp.rental_properties.id` and return that row's photos when the property is approved+published. Keep the verified-link path for `MD-`/`EP-` research IDs and never merge photos from different properties.
3. **Panorama source.** For numeric operational IDs, have the mobile hero call `/api/v1/360/published/properties/{numeric_id}` independently of Location Insights, or update `_panorama()` to use the canonical `fyp.panoramas` approved+published query for numeric IDs without requiring a subject link. Preserve the existing publication gate: approved and `published_at IS NOT NULL` only.
4. **Search/comparison cards.** Apply the same canonical-panorama rule to `panoramas_by_catalogue_ids()` where numeric IDs are present, so recommendation, saved and comparison cards do not disagree with Property Details.
5. **No identity mapping changes.** Do not assign `MD-02926` or invent a catalogue ID for 11992. Do not delete, regenerate or republish media.

---

## 9. Regression test plan

Execute with both ID spaces after owner approval and implementation:

| Surface | Cases |
|---|---|
| Explore | Numeric 11992 returns one photo and ready panorama; `MD-02926` still resolves to its own property and has no panorama. |
| Personalised Recommendations | A card using numeric 11992 shows the same primary photo and 360° state as Property Details. |
| Saved Properties | Saved 11992 retains the photo after save/unsave and app restart. |
| Property Comparison | Comparing 11992 with another listing keeps each listing's own photo and panorama; no cross-property image leakage. |
| Property Details | Hero shows the real photograph, `1` counter, fullscreen viewer, and a 360° chip that opens the signed sphere viewer. |
| Administrator review | Admin listing review still shows the same photo row and approved panorama. |
| Owner / Agent interfaces | Owner and assigned Agent see the same media, while an unrelated entrepreneur receives no management-only panorama endpoint access. |
| Negative cases | Unpublished or rejected panorama stays hidden; expired signed URL refreshes through the endpoint; empty photo set still renders the painted placeholder intentionally. |
| API contract | Assert catalogue/explore/insights/published-panorama statuses and field shapes recorded above; no existing field removed. |
| Storage | HEAD photo object and range-GET signed panorama object; never log signature query parameters. |

Acceptance: no manual reload, no cross-property media, no unauthorized panorama exposure, and no modification to ownership evidence, ML models, Location Intelligence calculations or recommendation weights.

---

## 10. Evidence handling and limitations

- Evidence JSON: `.workbuddy-ai/tmp/media_api_evidence.json` (generated by `.workbuddy-ai/tmp/media_api_probe.py`). All signed URL query strings have been redacted in that local evidence file; no credential value is reproduced in this report.
- Identity source is `LOCAL_JWKS`, not a Supabase-issued token. A normally authenticated entrepreneur session should be used for the post-fix acceptance run.
- No mobile device/emulator was available; screenshots were not captured.
- No application code, database row, identity mapping, storage policy, model or recommendation weight was modified.
- Live tests across all seven surfaces in section 9 have not yet been run; they are the post-gate acceptance plan.
