# CP-S5-UI — Stage 5 consolidation, 4 December 2026

Branch: merge_jed_branch_2. Existing application 8090 and PostgreSQL project1_pg18_migrated_tests:5544.

## Completed
- Removed `_tab`, `_tabs()`, `_tabButton()`, standalone `_routingView()`, `_ruleCard()`, `_coverageView()` and duplicate all-item `_detailsView()`.
- Main card renders questionnaire directly. Existing AdaptiveDesignCards, independent adoption callback, exact EGD-CS policy review/adoption, routing reads, preview, collection planning, exclusions and publication safeguards remain.
- Compact objective mapping is in main content before design cards. Individual mappings expand under More details. Unique measurement metadata stays within existing per-question details rather than repeating the question list/options.
- Replaced admission-inflated coverage calculation with Objectives mapped. Presentation helper normalizes only known permanent O1–O6 aliases to O01–O06. It is not a coverage engine.
- Read-only canonical objective API supplies current approved additional scope. Generation holds do not remove approved research scope. Unapproved objectives are excluded; unverified mappings are explicitly not counted; scope-read failure is nonfatal and disclosed.
- Removed unused scoped tab and obsolete route-flow/count CSS after searching consumers. Two-column layout and responsiveness retained.
- Existing independent routing counts now prevent contradictory fixed-core-only labels; no routing adoption or records changed.

## Actual authenticated browser readback
Assessment bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2 -> M2 15ad0136-6b51-4ce7-aeb8-762f7db41119, revision 51.
24 composed questions, 24 recorded approvals. Mapping counts O01=7, O02=5, O03=0, O04=3, O05=2, O06=7; currently approved AO03=0. Indicator 5 / 7 mapped, not scientifically covered.
Composed questionnaire, execution-contract and qg-v7/objectives GET requests returned HTTP 200. No standalone view tabs after deployment. Current design has 24 adopted independent decisions. Existing publication read still returns HTTP 409; its backend guards were not altered or bypassed.
Screenshots of pre-deployment page and deployed mapping section captured through signed-in Chrome in this chat.

## Verification
33 component/mapping tests passed; two existing skips (respondent preview, already-published case) remain disclosed.
24 routing/adaptive-card regression tests passed, including independent adoption display.
Jaspr release build succeeded; deployment to backend/var/e2e/frontend.
Analysis has no errors or warnings; informational brace-style notices remain. git diff --check passed.

## Boundaries
No backend source modifications, migrations, paid calls, question decisions, answer writes, policy adoption or publication executed. Existing cluster/application were stopped; existing cluster started with normal recovery, existing backend started on 8090. No clone or duplicate application instance.
Browser verification is read-only; adoption callbacks verified through retained wiring and component regression, not by creating a new adoption.
