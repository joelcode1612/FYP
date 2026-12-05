# Stage 5 cards and publisher configuration

Reference: `merge_jed_branch_2`. The continuous `_mainCard()` / `_listView()`
implementation is preserved. No separate Stage 5 page was created.

## CP-01 — PASS in component tests; live persistence BLOCKED

Modified `fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart`:
`_aside()`, `_candidateTargetBlock()`, `_clampCandidate()`, `_editTarget()`,
`_saveTarget()`, `_loadCollection()`.

Before: Collection planning, range slider plus number field, silent clamping,
small Set/Update action, ambiguous draft/persisted state, editing still possible
through the number field after collection ended.
After: Respondent Target card, numeric draft from 1–9,999, optional 50/100/200/500
presets, full-width Save Target/Update Target, separate server-confirmed target,
explicit validation/saving/saved/unsaved/failure states, duplicate-save guard,
and all target editing locked when ended. Failed saves retain the draft.
The confirmed response replaces the draft after a successful save.

`fyp_jaspr_web/lib/features/assessment/data/stage5_collection_api.dart` adds
`parseRespondentTarget()` for explicit validation; transport URLs are unchanged.

Backend audit: `CollectionStateService.set_target()` requires `_campaign()`
before writing. The target is campaign-bound, not a publication prerequisite.
Missing campaign disables Save and explains that publication must happen first.
No requirement was established for a new assessment-level pre-publication
planning store, so no campaign, localStorage state or planning record was invented.

Automated checks cover invalid boundaries, normalized server response, reload by
remount against the persisted fake port, saving locks/duplicate requests, ended
controls, absent campaign and service failure. Actual save/page-reload verification
is blocked because `EE01_DATABASE_URL` is unset; the service correctly returns
`CQ_COLLECTION_STATE_TARGET_UNVERIFIED`. No target was written to live data.

## CP-02 — PASS in component tests; browser acceptance BLOCKED

Modified methods in the same component: `_publishStateLabel()`,
`_publishCaption()`, `_publishCaptionForCode()`, `_publishDetails()`,
`_publicationDiagnostics()`, `_readinessDetails()`, `_loadPublication()` and
the read-only status action in `_aside()`.

Before: infrastructure codes and repeated technical wording appeared beside the
publication control; refreshing status required reloading the page.
After: checking, ready, unresolved questionnaire, infrastructure unavailable,
changed revision, publishing and verified published states are distinguished.
Check Publication Status calls only the existing preview port. The Publish
control still requires the backend's eligibility report and does not enable on
a stale/failed status. Technical codes, HTTP status and raw service diagnostics
are in collapsed Technical details, with Copy diagnostic details and an honest
manual-copy fallback. Existing fielding and receipt verification remain intact.

## CP-03 — IMPLEMENTED; final browser layout check BLOCKED

Modified `fyp_jaspr_web/web/sitewise_stage5_publication.css`:
`.cq-candidate`, `.cq-candidate__num`, `.cq-candidate__row`,
`.cq-candidate__set`, `.cq-candidate__presets`, `.cq-candidate__meta`,
`.cq-candidate__note`, `.cqr-ready__row`, `.cqr-ready__status`,
`.cqr-ready__copy`, `.cqr-gate__cap`, `.cqr-diagnostics`, and scoped card/header
rules. Diagnostic rows are vertical, labels and long codes wrap, number fields
shrink correctly, and the target/status/copy actions use consistent full widths.
All rules remain scoped to `.cq5`; global components were not restyled.

## CP-04 — BLOCKED on explicit migration/operator approval

Inspected `backend/src/sitewise/{core/config.py,api/v1/customer_questionnaire.py,
repositories/cq_repository.py,services/cq_publication_service.py}` and
`backend/migrations/cq/{20261125_02_cq_publication_principal.sql,
20261125_03_cq_publication_context_read.sql}`.

Exact initial 503 cause: `CQ_PUBLICATION_DATABASE_URL` and
`CQ_PUBLICATION_EXPECTED_DATABASE` were both unset. `get_publication_engine()`
refuses before connecting unless a dedicated publisher DSN names the restricted
publisher and the expected database.

Read-only database preflight:

- `p1_cq_publisher` exists but is **NOLOGIN**; no direct login connectivity can be
  established with an absent DSN/password.
- It has no superuser, BYPASSRLS, CREATEDB or CREATEROLE privileges.
- SELECT/INSERT exist on the four release tables, without UPDATE/DELETE.
- It can read M2 binding/build receipts; it cannot read the checked respondent
  sessions or submission receipts.
- Existing central credentials can assume it in a READ ONLY transaction; the
  effective role is restricted. This diagnostic was rolled back and is **not**
  used as an application fallback.
- The two original migration versions are not recorded in
  `cq_schema_migrations`; existing grants alone were not relabeled as approvals.

Safe correction completed: local `backend/.env`
`CQ_PUBLICATION_EXPECTED_DATABASE` now equals the verified central target. No
credential, database name or port was hardcoded in source. The DSN remains unset
and the role remains NOLOGIN, so publication still fails closed.

Prepared but **not applied**:
`backend/migrations/proposed/20261204_cq_publisher_login.sql`. It reuses the
existing CQ target/approval-receipt/hash convention, requires an operator-supplied
publisher password, checks current least-privilege grants, and enables only that
existing role's login. It grants no table privileges, changes no RLS and writes
no research or publication record. Operator approval is required before execution
and before configuring the dedicated publisher credential. No receipt was fabricated.

## CP-05 — PARTIAL; final browser/persistence checks BLOCKED

`fyp_jaspr_web/test/stage5_composed_questionnaire_test.dart` and objective mapping
tests: **40 passed, 2 existing skips**. Production Jaspr build succeeded; the
server was restarted and HTTP asset bytes were checked against the build.

The browser captured the actual before state, then the rebuilt app redirected to
sign-in. A signed-in browser session is required to finish after screenshots,
numeric-entry/diagnostic-copy checks and narrow-screen layout verification.
No after screenshot or successful live persistence is claimed yet.

Local evidence: `backend/var/configuration_consolidation/`:
`stage5-before.jpg`, `stage5-before-cards.jpg`, `publication-preflight.json`,
`stage5-assets.json`, and server restart logs. No publication, fielding or consent
authorization was performed to demonstrate the interface.
