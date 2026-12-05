# SiteWise report UI implementation contract

Use `index.html` and `report.css` as the visual reference for the existing Jaspr/Dart entrepreneur-facing assessment report. Open index.html with report.css beside it. The standalone preview embeds the same CSS. All data is fictitious, including questions D01–D11, sample objective labels, coverage and counts. The headings follow the previously presented seven-section design; do not reinterpret those headings as the canonical research objective registry. No external JS, image, chart library, or network access is required. Print uses the browser print dialog.

## Required implementation

1. Inspect the current local `assessment_report_view.dart`, report data models, `ChartSpecView`, measurement bindings and report admission. Preserve backend contracts, authorization, evidence/consent checks, historical records and actual registry identities. Do not replace working business logic with sample data.
2. Match the reference: sticky contents rail on desktop, responsive horizontal contents on small screens, report cover, section numbering, metric cards, evidence tables, question-level cards, consistent chart axis and readable labels, sources and explicit unavailable states. Integrate within existing workspace chrome rather than duplicating its global header/stepper. Namespace styles to the report component in Jaspr.
3. Render actual values only. Preserve all R01–R12 requirements through these seven presentation sections: R01→02; R02→04; R03–R07→05 (R03 may also summarize in 04); R08→03/05; R09→03; R10–R11→06; R12→07. Preserve authoritative names/mapping where they differ from prototype labels. No backend contract change is implied.
4. Section 05 must iterate released questions and their validated measurements, grouped by the canonical objective. Use appropriate chart specs (single-choice, multiple-choice, ordinal, numeric, text summaries or unavailable). Do not hardcode 11 cards, 50 respondents or fictional counts. Derive denominator per question from valid eligible responses and expose missing/skipped/inapplicable responses as appropriate. Use actual counts and rounding. Multiple-response percentages may exceed 100%; do not use pie charts for them. Do not fabricate AI interpretations or charts for held/unmeasured questions. A held O03 is illustrated; use actual current contract, not a new measurement rule. Geographic responses must respect approved coarse scope.
5. Do not conflate questionnaire completion, generation readiness, coverage or suitability. Coverage must be supplied by validated measurement, not number of questions. Withhold conclusions if report admission or evidence is unavailable. Render actual data source and provenance; if missing show honest unavailable state. Preserve detailed technical references in audit/disclosure, not duplicate main content.
6. Avoid extra UI controls that don't work. Contents anchors and print are the only interactive functions in this static reference; production should wire them correctly. Use existing chart renderer if adequate. Do not introduce dependencies just to reproduce styling.

## Acceptance checks

- Desktop at 1440px, tablet at 1024px, mobile at 390px: no horizontal page overflow; charts, labels and tables remain readable (tables may scroll locally).
- Seven headings in order, one occurrence of each section; no duplicate report header or assessment stepper.
- Empty/held/partially measured/complete admitted datasets all render safely; no invented score or evidence.
- Every actual released question represented once in the appropriate group; valid denominator, response count, correct chart, source and limitations match the measurement API.
- Regression: existing authorization, report admission, question history, source bindings and Stage 1–5 navigation remain unchanged.
- Print preview has no navigation rail or clipped cards; actual runtime and production report require independent verification.

This is a frontend design reference, not a verified implementation of the live SiteWise report. No repository files were edited.
