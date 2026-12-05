# Property Photo Replacement Workflow Correction

Date: 2026-12-05
Repository: `joelcode1612/FYP`
Target branch: `merge_jed_branch_2`
Initial reproduction property: `11992`
Status: **Implementation and static/contract verification complete. Live mobile + database verification is NOT complete.**

---

## 1. Verified root cause

The mobile Add/Edit Property screen had no replace operation. Its two photo actions both added a photograph:

- `_takeOwnerPhoto()` and `_pickOwnerGalleryPhotos()` cleared `_ownerPhotoQueue` and appended one selection.
- Saving then called `PrimaryPropertyPhotoService.addPhoto()` or `upload()`, both of which `POST` to `/api/v1/properties/listings/{property_id}/photos`.
- The backend `add_listing_photo()` always `INSERT`s a new `fyp.property_photos` row.

The labels said "Replace photo" / "Choose another", but the persisted operation was always **add**. Replacing therefore increased the gallery count by one.

Confirmed in:

- `fyp_mobile_app/lib/features/property_management/presentation/pages/sitewise_add_property_mobile_page.dart` — old `_takeOwnerPhoto`, `_pickOwnerGalleryPhotos`, `_uploadOwnerPhotoQueue`, `_uploadSelectedPropertyPhoto`.
- `fyp_mobile_app/lib/features/property_management/data/primary_property_photo_service.dart` — old `upload()` / `addPhoto()` only.
- `backend/src/sitewise/repositories/fyp_property_repository.py` — `add_listing_photo()` inserts.
- `backend/src/sitewise/api/v1/properties.py` — only POST collection, DELETE item, POST primary existed.

---

## 2. Modified files and functions

### Backend

| File | Function | Change |
|---|---|---|
| `backend/src/sitewise/repositories/fyp_property_repository.py` | `listing_photo()` (line ~1666) | Reads one row, optionally `FOR UPDATE`. |
| same | `replace_listing_photo()` (line ~1680) | `UPDATE ... SET url = :url, caption = COALESCE(:caption, caption) ... RETURNING`. Keeps id, `is_primary`, `created_at`; leaves provenance columns untouched. |
| same | `photo_url_reference_count()` (line ~1718) | Cleanup guard: counts remaining references to the old object URL. |
| `backend/src/sitewise/api/v1/properties.py` | `replace_listing_photo()` (line ~1311) | New `PUT /listings/{property_id}/photos/{photo_id}` multipart endpoint. Validates/upload new object first, updates row transactionally, audits agent edits, deletes old object only after commit and only when unreferenced. |

### Mobile

| File | Function | Change |
|---|---|---|
| `fyp_mobile_app/lib/features/property_management/data/primary_property_photo_service.dart` | `listPhotos()` (line ~33) | Reads the authoritative photo list. |
| same | `replacePhoto()` (line ~96) | `PUT` multipart to the photo id. |
| same | `setPrimaryPhoto()` (line ~120) | Reuses the existing primary endpoint. |
| `fyp_mobile_app/lib/core/di/mobile_api_client.dart` | `uploadMultipartWithMethod()` | Allows PUT multipart while preserving POST for all existing callers. |
| `shared_logic/lib/src/core/network/api_client.dart` | `uploadMultipartWithMethod()` | Default implementation; POST delegates, other methods rejected unless overridden. |
| `fyp_jaspr_web/lib/core/utils/web_api_client.dart` | `uploadMultipartWithMethod()` | Web transport implements POST only; no change to existing upload behaviour. |
| `fyp_mobile_app/lib/features/property_management/presentation/pages/sitewise_add_property_mobile_page.dart` | `_addAnotherPhoto()` (line ~402) | One Add action; appends to queue, never clears it. |
| same | `_replaceSavedPhoto()` (line ~441) | Picks source, calls `replacePhoto`, updates the row in place, notifies the property revision. |
| same | `_replaceQueuedPhoto()` (line ~499) | Replaces an unsaved queue item locally; no API call. |
| same | `_setCoverPhoto()` (line ~2819) | Calls primary endpoint, re-reads authoritative list, notifies. |
| same | `_removeSavedPhoto()` (line ~2858) | Calls delete endpoint, re-reads authoritative list, notifies. |
| same | `_uploadOwnerPhotoQueue()` | Always adds with `isPrimary: false`, so an existing cover is not demoted; de-duplicates retry rows by id. |
| same | `_buildPropertyPhotos()` / `_queuedPhotoTile()` | Persisted photos render first; queued additions are appended and only show the cover badge when they are the first-ever photo. |
| `fyp_mobile_app/lib/features/property_management/presentation/widgets/primary_property_photo_panel.dart` | `choosePrimaryPropertyPhoto()` | Accepts a title so Add and Replace share the Take photo / Choose gallery source sheet. |

### Compile fix required by the shared client change

`shared_logic/lib/src/domain/entities/property_verification.dart` had duplicated `predictionPending` declarations/arguments (pre-existing compile failure). Removed the duplicates so the shared package and mobile tests compile. No behaviour change.

---

## 3. Implemented API contract

### Replace one photo

```http
PUT /api/v1/properties/listings/{property_id}/photos/{photo_id}
Authorization: Bearer <token>
Content-Type: multipart/form-data

file: <JPG|PNG|WebP, <= 8 MB>
caption: <optional string>
```

Success `200`:

```json
{
  "data": {
    "id": 77,
    "property_id": 11992,
    "url": "https://.../listings/11992/<digest>.jpg",
    "caption": "existing or supplied caption",
    "is_primary": true,
    "created_at": "..."
  }
}
```

Semantics:

- Row id is unchanged; gallery count is unchanged.
- `is_primary` is unchanged.
- `caption` is unchanged when the field is omitted; an explicitly supplied caption replaces it.
- `local_source_photo_id` (where present) is not read, cleared or rewritten.
- Same bytes (content-addressed URL equal to the current URL) returns the existing row without a write.
- New object is uploaded before the DB update; a DB failure deletes the new object and leaves the old row/object.
- Old object is deleted only after commit and only when `photo_url_reference_count(old_url) == 0`.
- Authorization reuses `require_property_owner`, `_owner_write_only` / agent edit window and `_require_listing_edit_permission`.

---

## 4. Required evidence status

| Evidence | Status |
|---|---|
| Verified root cause | Complete (code trace above). |
| Modified files/functions | Complete (section 2). |
| Implemented API contract | Complete (section 3). |
| Before-and-after database records | **Not captured** — no database connection was available. |
| Actual gallery counts | **Not measured** — no live backend/device. Code path guarantees `UPDATE`, not `INSERT`. |
| Mobile UI screenshots | **Not captured** — no emulator/device attached. |
| API test results | Contract tests pass; no live HTTP test against a running backend. |
| Regression test results | Mobile contract tests 3/3 pass; static analysis clean for modified files; backend `py_compile` passes. |

### SQL to capture the missing evidence

```sql
-- Before
SELECT id, url, caption, is_primary
FROM fyp.property_photos
WHERE property_id = 11992
ORDER BY id;

-- After replace: same row count, same id, same is_primary, changed url
SELECT count(*) AS gallery_count,
       count(*) FILTER (WHERE is_primary) AS primary_count
FROM fyp.property_photos
WHERE property_id = 11992;
```

Expected:

- PHOTO-01: count 1 → 2 after Add.
- PHOTO-02: count unchanged after Replace.
- PHOTO-03: replaced primary row still `is_primary = true`.
- PHOTO-04: replacing a secondary row leaves the primary row untouched.
- PHOTO-06: setting cover leaves count unchanged and `primary_count = 1`.

---

## 5. Test and analysis results

| Check | Result |
|---|---|
| `flutter test test/photo_replacement_contract_test.dart` | **3/3 passed**: PUT on photo id for Replace; POST collection for Add; POST primary + DELETE for cover/remove. |
| `dart analyze lib` (mobile) | 0 errors; 4 pre-existing `capture_360` warnings. |
| `dart analyze lib` (shared_logic) | 0 errors / 0 warnings. |
| `dart analyze lib/core/utils/web_api_client.dart` (Jaspr) | No issues. |
| `python -m py_compile` backend modules | Passed. |
| Full Jaspr `dart analyze lib` | Still reports pre-existing errors in `location_intelligence_panel.dart` and related files, unrelated to this change. |

---

## 6. Acceptance criteria status

| ID | Criterion | Status |
|---|---|---|
| PHOTO-01 | Add changes count 1 → 2 | Code path correct; live count not measured. |
| PHOTO-02 | Replace preserves count | Code path uses `UPDATE`; live count not measured. |
| PHOTO-03 | Replacing primary preserves primary | SQL preserves `is_primary`; not live-tested. |
| PHOTO-04 | Replacing secondary leaves primary | `is_primary` untouched; not live-tested. |
| PHOTO-05 | Remove deletes only selected | Existing DELETE endpoint reused; not live-tested. |
| PHOTO-06 | Set cover preserves count | Primary endpoint reused; not live-tested. |
| PHOTO-07 | Cancel causes no DB change | Source picker returns null before any call; not live-tested. |
| PHOTO-08 | Failed replacement preserves original | Upload-before-update + rollback + old-object retention; not live-tested. |
| PHOTO-09 | Repeated submissions do not duplicate | Same-bytes idempotency + row de-dupe; not live-tested. |
| PHOTO-10 | Unauthorized users cannot modify | Existing authorization reused; not live-tested. |
| PHOTO-11 | Mobile/admin show consistent photos | Both read the same table; not live-compared. |
| PHOTO-12 | UI updates without reload | `notifyPropertyMutation` + local list re-read; not live-tested. |
| PHOTO-13 | Evidence/panorama unaffected | No changes to those paths; not live-regression-tested. |

---

## 7. Outstanding limitations

1. **No live backend, database or device was available**, so the required demonstration through the mobile interface and `fyp.property_photos` records was not performed.
2. No screenshots were produced.
3. No HTTP-level test of the new endpoint (multipart, authorization, 404/413/422/503) was run against a running server.
4. Concurrency was protected with `SELECT ... FOR UPDATE` and idempotent same-bytes handling, but not stress-tested with two simultaneous replacements.
5. `local_source_photo_id` was not referenced because its presence depends on the environment’s migration state; the update deliberately leaves it untouched.
6. Full Jaspr analysis has unrelated pre-existing errors in `location_intelligence_panel.dart`; they were not modified.
7. The shared `predictionPending` duplicate declaration was fixed only to make the shared package compile; it is unrelated to photo behaviour.

The task must not be marked fully complete until the SQL evidence and mobile screenshots are captured against a running backend and device.
