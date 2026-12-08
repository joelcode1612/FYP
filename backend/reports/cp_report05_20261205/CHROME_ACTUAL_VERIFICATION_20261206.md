# Actual Chrome verification — 6 December 2026 (MYT)

Status: VERIFIED_WITH_UI_DISCREPANCIES. OWNER_ACCEPTANCE_PENDING.

Used the existing signed-in Chrome extension session. No credentials were requested. No generation, publication, AI execution, report-admission change, respondent-session modification, DB mutation or source-code change was performed. Only verification artifacts and checkpoint documentation were written.

## Observed results

| Check | Actual Chrome result |
|---|---|
| Assessment | MD-01755, Kota Damansara The Strand; marketplace assessment 25f6e217-4b00-476c-85ef-69ac2eb5c523; confirmed revision 14 |
| Published release binding | Report explicitly displays 889cb1ae-4628-5365-b968-6db9aa35f96d; campaign d7d74886-3e6d-4456-84f0-7f628a708ef2 |
| EE-01 charts | All 11 figures rendered in the actual report DOM; each captured in its own viewport screenshot |
| Counts, percentages, denominators | All displayed option rows match existing CURRENT_EE01_CHARTS.json. Reproducible comparison: verify_chrome_saved_evidence.py; result CHROME_EE01_VALUE_COMPARISON_20261206.json: 11/11 PASS |
| Denominator exception | Question 5 (work situation): Q=11, S=11, A=11, V=10; office worker 9/10 (90%), not office worker 1/10 (10%); one non-substantive answer retained separately |
| Other denominators | Remaining ten questions: Q=11, S=9, A=9, V=9 |
| AI explanations | Three existing results appear on Questions 2, 8 and 11; each displays validation valid, SYNTHETIC_TECHNICAL_ONLY and the expected result ID |
| Synthetic labels | Demo Mode — Sample Questionnaire Data; Synthetic technical testing only; Not report-admissible; production report admission remains held |
| Workspace progress | Blue ticks, 5/5 completed and 100% |
| Assessment-list progress | MD-01755 shows 5/5 stages, 0 remaining, progress value 100; selected details explicitly show 100% |

The three AI IDs are e10534bc-5475-5c27-9984-513da2c93ace (concept interest), b66b020b-64e9-57a3-a2a9-1d03569b3f75 (price information), and 5dfa1bf3-09aa-53af-9d06-22536fd9fb3e (barriers). The other eight questions visibly use labeled offline explanations; they are not represented as additional AI executions.

## Discrepancies and limitations

1. The supplied `assessments?stage=assessment_report&id=MD-01755` URL opens Review & Publish Questionnaire, not the research document. Source confirms Stage 5 intentionally mounts CustomerQuestionnaireStep5. The report was successfully reached through the assessment list's existing MD-01755 View report action instead.
2. That Stage 5 screen says Ready to publish, exposes Publish Questionnaire, and reports publication_state PREVIEW despite the report's exact existing release binding. It also says Questionnaire preparation requires action. No republish was attempted. This discrepancy does not prove that the persisted release is missing.
3. The list labels the assessment In progress despite 5/5 and 100%; the report also says Assessment in progress. Workflow completion and report-admission status should be distinguished. Held production admission itself is expected, not a defect.
4. All 11 cards say Measurement intent: Not recorded in the released metadata. Ordinal tables show a dash in the Ordinal column. These match available saved data but remain presentation/metadata gaps.
5. The report can take time to load. An early standalone route attempt showed only the shell before navigating away; this was not established as a permanent failure. The list action later fully loaded the report. AX snapshots remained stale after rendering, so the saved actual DOM snapshot is authoritative for this verification.
6. Viewport chart screenshots can crop the upper chart rows because figures exceed viewport height and the fixed header overlaps the top. Full option values and all denominators are captured in the complete DOM and comparison JSON. Full-page screenshots worked on Stage 5 but failed on some report captures; viewport capture succeeded.

This comparison verifies frontend rendering against existing saved evidence, not a new independent DB recount or acceptance of scientific validity. Synthetic participants (12) and submitted sessions (10) are campaign summary counts; they are not interchangeable with question-specific frozen cutoff denominators.

## Evidence index

- CHROME_RENDERED_REPORT_DOM_20261206.txt — full actual report DOM, release binding, 11 charts and three explanation texts.
- CHROME_EE01_VALUE_COMPARISON_20261206.json — every option, value and denominator comparison.
- CHROME_EE01_CHART_01_20261206.jpg through CHROME_EE01_CHART_11_20261206.jpg — actual chart viewport screenshots.
- CHROME_AI_EXPLANATION_1_20261206.jpg through CHROME_AI_EXPLANATION_3_20261206.jpg — actual existing explanation screenshots.
- CHROME_ACTUAL_REPORT_DESTINATION_20261206.jpg and CHROME_ACTUAL_PUBLICATION_DETAILS_20261206.jpg — Stage 5, workspace progress and contradictory publication status.
- CHROME_ASSESSMENT_LIST_PROGRESS_20261206.jpg — second progress indicator and status discrepancy.
- CHROME_VIEW_REPORT_LOADING_20261206.jpg — report overview after rendering (filename reflects the earlier loading observation; image contains the loaded report header).

Owner acceptance remains pending. No production fielding, admission or business inference is authorized by this verification.
