# Stage 3 / Stage 4 actual application integration — 2 December 2026

## Shipped to the existing application

The existing Jaspr frontend was rebuilt, and the existing backend restarted on port 8090. HTTP `/` returns 200. The served `main.client.dart.js` matches the newly built file byte-for-byte (SHA-256 `1faecba74b44233837783e44877a9d4d29fd9da5d6db4e1574f2aa9aa2adb2c1`). Static JavaScript uses `Cache-Control: no-cache`.

- `assessment_workspace_page.dart`: added missing Continue to Stage 4 control after the Stage 3 replacement page. Uses the existing server-readiness-aware navigation method; no stage completion or authorization is granted by navigation.
- `stage_four_five_api.dart`: QgCandidate now decodes actual measurement rules, original fixed measurement specification, question purpose and manual-revision lineage. Option exclusivity is retained.
- `stage_four_question_development.dart`: question cards expose Measurement specification with construct, population, revised interpretation, denominator and separately reported codes, reference period, bounds, order and limitations. Corrected questions are labelled as manual interpretation revisions of original LIVE questions. Selecting an exclusive intended answer such as NONE clears other intentions; choosing another option removes exclusive intentions.
- `v7_question_selection.py`: active Stage 4 read returns nine current questions. Superseded questions remain in historical_candidates; deterministic test records remain in excluded_test_candidates. Neither is eligible for pool inclusion. Invalid combinations containing exclusive owner-intention codes are refused, including stale historical selections read back from storage.

## Actual evidence and verification scope

The owner-bound backend service reads the existing PostgreSQL database, not a clone:

- Nine current real question versions; four pending review.
- Two superseded historical O01 versions retained.
- Two deterministic test records excluded from the active list.
- Both revised O01 interpretations are present exactly, with their own version identities and parent linkage.
- The current authoritative confirmed pool is empty.

The actual frontend decoder passed against this captured DB readback. This verifies data compatibility; it is not authenticated HTTP or visual acceptance. Three changed frontend files passed Dart analysis before the build; the complete client build succeeded.

Actual negative backend calls, with no decision writes:

| Check | Result |
|---|---|
| Approve superseded O01 original | QG_QUESTION_VERSION_SUPERSEDED |
| Confirm approved O02 without a prior selection | V7_SELECTION_REQUIRED |
| Select against stale assessment revision | V7_SELECTION_CONTEXT_STALE |

Selection events were zero before and after these checks. Positive approval, selection and confirmation were deliberately not executed because they are owner decisions. Current frontend wiring calls the existing review endpoint, then separate SELECT/CONFIRM calls with current confirmation/revision and owner-intended codes, and reloads authoritative readback. End-to-end successful owner actions remain unverified until performed.

Running protected Stage 4 endpoints return 401 without credentials; health returns 200. No authentication bypass or manual web/mobile testing was performed.

Evidence files: `stage4_current_server_readback.json`, `stage4_live_guard_checks.json`, `stage3_stage4_active_api.json`, `stage3_stage4_served_build.json`.

## Current checkpoints

| Checkpoint | Status |
|---|---|
| Stage 3 Continue | Implemented and included in served frontend; visual acceptance belongs to owner. |
| Stage 4 nine-question retrieval | Real DB service read plus actual frontend decoding passed; authenticated browser acceptance not claimed. |
| Corrected O01 measurement display | Implemented in served question cards; exact current rules/specifications retained. |
| Review / history / selection guards | Four current pending versions ready; historical and test records separated; negative backend checks passed. |
| Pool confirmation / AR | Awaiting owner approval, intended-answer selection and pool confirmation. No arbitrary ten-question minimum. Fresh exact cloud consent required afterward. |
| Deterministic runtime | Existing reviewed whole-pool assembly/publication hook retained. Actual adopted-policy and authorized customer-session verification still pending. |
| EE-01 production measurement | Dynamic IDs/version/specification/exposure metadata connected as previously reported. Production authority/replay/admission counterpart remains partial; no real production snapshot was fabricated. |
| Dynamic charts/report | Approved measurement-to-R01–R12 mapping and production ChartSpec admission remain unresolved. Seven presentation headings unchanged. |

The existing report agent confirmed that ExplanationExecutionService, its authorization/validation/admission gates, evidence-hash-bound UI rendering and legitimate deterministic fallback remain intact. No explanation-owning or report files were edited in this continuation. Unknown cloud outcomes still prohibit automatic retry. Valid AI prose does not confer report admission.

No migration, QG/AR cloud request, automatic approval, selection, publication or customer-response change was made in this continuation.
