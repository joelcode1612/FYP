# Mobile Application State Synchronisation and Targeted Refresh Audit

Date: 2026-12-05
Project: `fyp_mobile_app` (SiteWise mobile)
Status: **Not declared resolved.** Static analysis and unit verification passed; live verification against persisted backend state was not possible in this environment.

---

## 1. Summary

The active mobile workspace uses three overlapping mechanisms:

1. **Riverpod** notifiers/providers for role, dashboard, notifications, recommendations and assessment state.
2. **`ServiceLocator.listingsRevision` (`ValueNotifier<int>`)** for cross-screen workspace invalidation.
3. **Locally cached `Future` instances in `StatefulWidget`s** (`FutureBuilder`) for drill-in pages and tab hosts.

The principal defects were not missing reads but **duplicated invalidation** (one mutation raised the revision two or three times and additionally called a parent reload callback), **missing invalidation** (ownership evidence, panorama confirmation and owner-side agent requests changed server state without notifying all consumers), and **shared invalidation from unsaved form input**.

The correction consolidates every successful property mutation onto one notification path, `ServiceLocator.notifyPropertyMutation(int)`, which records the affected property id and raises `listingsRevision` exactly once. Local dirty-form state no longer reaches that path.

---

## 2. Screen / component audit table

| # | Screen / component | Source file : line | Event | Current refresh mechanism before correction | Defect / missing dependency | Required targeted invalidation | Modified files |
|---|---|---|---|---|---|---|---|
| A | Agent verification panel — ownership evidence | `lib/features/property_management/presentation/widgets/provider_agent_inspection_panel.dart:319`, `:348` | Confirm evidence; request correction | Direct `apiClient.post` + local `refresh()` only | No shared notification: dashboard, listings, verification queue and notification count stayed stale after success | One `notifyPropertyMutation(propertyId)` from the service after the POST is acknowledged | `provider_agent_inspection_panel.dart`, `provider_workspace_service.dart`, `service_locator.dart` |
| B | Agent verification panel — 360° capture | `provider_agent_inspection_panel.dart:627` | Open capture, cancel, confirm panorama | `refresh(loadChecklist: false)` in `finally` on **every** return | Opening or cancelling the capture screen fetched inspection data and rebuilt the tour section; no notification on confirmed panorama | Notify and re-read only when the capture route returns `true` (persisted panorama) | `provider_agent_inspection_panel.dart` |
| C | Property Details | `lib/features/property_management/presentation/pages/provider_property_detail_mobile_page.dart:71`, `:106` | Initial open, pull-to-refresh, mutation return, app resume | Cached `_future` / `_locationFuture`; parent callbacks `onEdited: _bumpRevision`, `onSaved: _load` | `_load()` reset `_selectedTab = 0` and cleared `_locationFuture` on every refresh; no stale-response guard; no resume revalidation | Keep last good future until success, preserve tab/scroll, publish only current response, listen to revision with property-id guard, revalidate on resume | `provider_property_detail_mobile_page.dart` |
| D | Owner workflow — request agent | `lib/features/property_management/presentation/pages/owner_property_workflow_mobile_page.dart:148` | Send inspection request | Direct API POST + `ref.invalidate(providerDashboardProvider)` | Riverpod consumers updated; `listingsRevision` consumers (listings, tasks, queue, notifications, detail) did not | Route mutation through `ProviderWorkspaceService.requestAgent`, which notifies once; dashboard invalidates through its existing revision listener | `owner_property_workflow_mobile_page.dart`, `provider_workspace_service.dart` |
| E | Inspection panel — unsaved notes / checkboxes | `provider_agent_inspection_panel.dart:589`, `:2094` | Typing; toggling a checklist box | `widget.onEdited?.call()` → `listingsRevision.value++` | Every keystroke/checkbox caused workspace-wide refetches while nothing was persisted | Local `setState(() => saved = false)` only; revision raised only by `saveInspection` after success | `provider_agent_inspection_panel.dart` |
| F | `ProviderWorkspaceService.inspectionCommand()` + panel callbacks | `lib/features/property_management/data/provider_workspace_service.dart:39`; `provider_agent_inspection_panel.dart:403` | Accept, decline, submit | Service bumped revision; panel then called `onEdited` (second bump) and `onSaved` (parent `_load`, a second full read) | Duplicate revision increments and duplicate parent reads for one POST | Service owns the single notification; panel re-reads only its own inspection payload; parent revalidates from revision | `provider_workspace_service.dart`, `provider_agent_inspection_panel.dart`, `provider_property_detail_mobile_page.dart` |
| G | Add Property — photo / evidence / request | `lib/features/property_management/presentation/pages/sitewise_add_property_mobile_page.dart:378`, `:498`, `:598`, `:878` | Upload photo, upload ownership proof, send agent request | Four separate `listingsRevision.value++` calls plus a read-only assignment check that also bumped | Open-only read raised revision; final save added a third bump after repository and upload helpers had already notified | Property-id-specific notification after each confirmed write; remove bump on read-only assignment check and final duplicate | `sitewise_add_property_mobile_page.dart` |
| H | Owner requests list | `lib/features/property_management/presentation/pages/provider_owner_requests_mobile_page.dart:371`, `:765` | Upload proof; send corrected proof to agent | Direct revision bumps | Revision carried no property id, so unrelated detail screens also reloaded | Route through `notifyPropertyMutation(property.id)` | `provider_owner_requests_mobile_page.dart` |
| I | Agent property details sheet | `lib/features/property_management/presentation/widgets/agent_property_details_sheet.dart:182` | Save property details | Direct revision bump | No property id on signal; duplicate with navigation-return parent reload possible | `notifyPropertyMutation(widget.propertyId)` | `agent_property_details_sheet.dart` |
| J | Dashboard, Assigned Properties, tasks, notifications | `provider_dashboard_mobile_page.dart:60`, `provider_listings_mobile_page.dart:63`, `provider_tasks_mobile_page.dart:112`, `provider_tab_host.dart:132` | Revision change / app resume / tab switch | Each screen listens to `listingsRevision`; `IndexedStack` keeps tabs mounted | Mechanism was correct, but duplicate bumps caused multiple reads per mutation; tab switching itself did not refetch | No code change required; duplicate producers removed | none |
| K | Property evidence provider | `lib/core/di/property_evidence_providers.dart:11` | Evidence read | `FutureProvider.family` keyed by property id | Not invalidated by `listingsRevision`; consumers of this provider can remain stale | Outstanding: invalidate this family from the same signal when a consumer is introduced | not changed |
| L | Recommendations / comparison / saved / assessment | Various (`entrepreneur_*`, `cq_view_model.dart`) | Search, save, compare, questionnaire edits | Riverpod notifiers and local draft persistence | Not part of the property-refresh defect; no global invalidation observed on unsaved input | No change | none |

---

## 3. Targeted refresh architecture

- **Single producer:** `ServiceLocator.notifyPropertyMutation(int propertyId)` (`service_locator.dart:99`) is now the only method that raises `listingsRevision` for a property write. It also publishes `lastMutatedPropertyId` so a mounted screen can ignore unrelated properties.
- **Resource separation retained:** property details (`_DetailData`/`_future`), assignment status (`inspectionCommand`), verification readiness (`updateSubmissionReadiness`), ownership evidence (`ProviderWorkspaceService.confirmOwnershipEvidence`), photographs (Add Property helpers), panorama state (`tourRevision` + confirmed capture result), verification queue and dashboard aggregates remain separately modelled.
- **No second event system:** no new broadcast/event bus was introduced. Riverpod consumers already invalidate via their existing `listingsRevision` listeners.
- **Stale-response protection:** `provider_property_detail_mobile_page.dart` uses `_loadRevision`; `provider_agent_inspection_panel.dart` already used `_refreshRevision`. Responses from superseded requests are discarded.

---

## 4. Loading-state behaviour

- Initial load: loading interface only (`providerLoadingView`).
- Background refresh: last good `_future` remains mounted; a 2 px `LinearProgressIndicator` at the top of Property Details indicates activity (`provider_property_detail_mobile_page.dart:807`). Tab index, scroll offset and unsaved inputs are preserved.
- Individual mutation: `busy` / `_sending` flags disable the affected action; no success state is set before the backend response is received.
- Failed refresh keeps the previously valid snapshot rather than replacing it with an error that claims the record disappeared.

---

## 5. Cross-device synchronisation

- `AppLifecycleListener(onResume: …)` revalidates Property Details (`provider_property_detail_mobile_page.dart:92`), dashboard (`provider_dashboard_mobile_page.dart:61`), listings (`provider_listings_mobile_page.dart:76`) and owner requests (`provider_owner_requests_mobile_page.dart:88`).
- `RouteAware.didPopNext()` revalidates the inspection panel (`provider_agent_inspection_panel.dart:245`).
- No continuous global polling was added. No bounded polling exists for active asynchronous processes; this remains a limitation.

---

## 6. Regression test results

| Check | Result |
|---|---|
| `dart analyze lib` (mobile) | 0 errors; 4 pre-existing warnings in `capture_360` (`target_sphere.dart` unused imports, `_onPanoramaReady` unused). No warnings in modified files. |
| `dart format` on 8 modified files | Clean; 7 files reformatted, 1 already formatted. |
| `flutter test test/property_mutation_notification_test.dart` | **2/2 tests passed.** The shell process exited non-zero because the sandbox blocked `reg.exe` invoked by Flutter tooling after the tests; the test runner itself reported `All tests passed!`. |
| Related workflow tests | Run attempted; result recorded in the session log. |
| Live integration / persisted-backend verification | **Not performed** — no backend, test identity or device harness was available. Acceptance criteria 1–14 are therefore unverified against real persisted state. |

New test: `test/property_mutation_notification_test.dart` asserts one revision increment per confirmed mutation, the published property id, and the property-id filter used by targeted listeners.

---

## 7. API request counts (static trace estimate)

Live counts were not measured; the figures below are derived from the request paths in code.

| Event | Before | After | Change |
|---|---:|---:|---|
| Unsaved note keystroke / checkbox toggle | ~4 dependent GETs per event (dashboard, listings, queue, notifications via double consumers) | 0 | Eliminated |
| Accept / decline assignment | 1 POST + ~13 dependent GETs (two revision bumps, duplicate parent `_load`, panel refresh) | 1 POST + ~9 dependent GETs (one bump, one parent revalidation, panel refresh) | ~4 fewer GETs, one notification |
| Confirm ownership evidence | 1 POST + 1 panel GET; dependent screens stale | 1 POST + 1 panel GET + ~5 target reads | Reads added intentionally to remove staleness |
| Open / cancel panorama capture | 1 inspection GET on every return | 0 | Eliminated |
| Confirm panorama | 1 inspection GET, no shared notification | 1 inspection GET + one revision signal | Correct propagation |
| Add Property final save | up to 3 revision bumps and 4+ dependent refetch waves | one bump per confirmed upload plus one draft bump | Duplicate waves removed |

---

## 8. Remaining limitations

1. **No persisted-backend verification.** The required criterion "do not declare resolved until verified against actual persisted backend state" is not met.
2. **No live API request capture.** Counts are static estimates; proxy/interceptor instrumentation was not available.
3. **`propertyEvidenceProvider`** is not invalidated by the revision signal; introduce scoped invalidation when a consumer is added.
4. **Dashboard aggregates** still revalidate globally on any property mutation rather than computing deltas; acceptable because aggregates are account-scoped, but not property-scoped.
5. **No bounded polling** for active asynchronous processes (e.g. pending panorama processing) was added; resume-based revalidation is used instead.
6. **Widget tests** for loading/background-refresh presentation states were not added; only the notification semantics have direct unit coverage.
7. Pre-existing capture_360 warnings were left untouched as unrelated to this objective.

---

## 9. Conclusion

The identified refresh defects A–F have been corrected in code, and static analysis plus the new notification unit test pass. However, **the issue is not declared resolved**: acceptance criteria 1–14 require live verification with a backend, authorised identities and a device/test harness, which were not available in this session.
