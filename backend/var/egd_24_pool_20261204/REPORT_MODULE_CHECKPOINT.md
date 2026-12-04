# Question-driven report module — 4 December 2026

Owner decision supersedes objective-synthesis implementation priority.
The objective-synthesis proposal is not dispatched, not adopted as a measurement policy and not mounted in the report.
CP-QG-13B is DEFERRED_BY_OWNER; its remaining blockers are preserved in ../cp_qg_objective_20261204/CHECKPOINT_STATUS.md.

## Actual normal application
Branch merge_jed_branch_2. Marketplace bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2; M2 15ad0136-6b51-4ce7-aeb8-762f7db41119; revision 51.
Campaign 738b43a1-4545-432e-9e32-a93c75748f3f; release 63268b5a-08c4-5215-b741-fc0ae5cfc72c.
Existing PostgreSQL project1_pg18_migrated_tests:5544; backend/frontend:8090.
Owner authorized starting the existing PG18 cluster after connection refusal; crash recovery completed without data edits/cloning.

## Changes
- Existing AssessmentReportView remains mounted from assessment_workspace_page.dart.
- Seven sections, vertical sidebar, print controls and ChartSpecView preserved.
- Question-driven register grouped dynamically by authoritative objective IDs. No separate report page.
- New technical overview reads session, distinct participant, submitted and receipt counts from the exact owner-bound campaign.
- Existing explanation_technical.py now supplies explicitly authorized offline report fixtures, built only from verified synthetic snapshots and ChartSpec. Output uses existing ExplanationOutput and validate_authoritative V01–V10.
- Fixtures disclose original counts and saved percentages, SKIPPED/REFUSED/non-substantive counts and limitations. NOT_SHOWN has no response distribution and is not negative demand.
- Fixtures are NOT LLM output, are NOT new persisted explanation_results rows, and grant no report admission. They are reproducible read-time deterministic fixtures; the existing immutable measurements remain their source.
- Live/historical explanation records and strict retrieval are unchanged. A fixture is a separate marked UI field, never a fake LIVE result or fabricated approval.
- Refresh report evidence reloads through the existing workspace state; refresh never dispatches a model.

## Evidence and checks
ACTUAL_REPORT_QUESTION_CHARTS.json: 24 question rows, 23 drawable distributions, one NOT_SHOWN, 24 valid offline fixtures and campaign-scoped technical_summary (60 participants/submitted/receipts).
40 targeted backend report/fixture/readback tests passed; 39 existing frontend chart/report tests passed plus two new offline fixture context-binding tests (17/17 targeted binding suite); Dart analysis clean; Jaspr build completed and deployed.
24 offline fixtures each passed the existing ten validation rules (240 passed checks). QUESTION_REPORT_INTEGRATION_EVIDENCE.json preserves candidate prose, version/snapshot/context bindings and validation checks.
Served bundle SHA256 EE8136828FBAC0740BADC8DF1FB2A72007AEAF945C37F5AE2288EBBA5819A561.
Normal signed-in Assessment → View report verified technical counts (60/60/60), 24 fixture panels and preserved seven-section sidebar. GET /api/v1/assessments/bd70d7c6-cc80-4f95-98f5-f71b08d2f6f2/question-charts returned HTTP 200.
Final served-build browser verification: seven navigation links, 24 offline explanation headings, one read-only refresh control, one print/PDF control, and synthetic technical summary visibly rendered. Screenshots in the task conversation show the live overview, stacked explanation panels and research summary. The findings section was left open for owner review.
Question explanation blocks now stack vertically for readable typography. Section 06 shows synthetic technical recommendations and limitations without claiming production findings.

## Limitations retained
O03 exact-price acceptability unavailable; full O05 feature importance unresolved.
No synthetic market-demand, commercial recommendation, production fielding or report admission.
No new QG, AR, publication, simulation, migration or paid call.
Location analysis and SHAP remain unavailable where no verified persisted source exists; complete section rendering does not fabricate substantive evidence.
