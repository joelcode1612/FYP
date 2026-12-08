# Final FYP Demonstration Scenario — Revision 14 and Adaptive Routing

**Prepared:** 2026-12-06 MYT  
**Status:** Demonstration package ready for owner review; final owner acceptance remains pending.

## Purpose and provenance

This scenario presents three distinct evidence sets without mixing them: (1) the owner's submitted revision-14 human development pretest, (2) the separately persisted technical adaptive-routing demonstrations, and (3) the existing synthetic EE-01/report package. The submitted pretest is a human usability/development test, not a customer sample. Its data must not be presented as market findings.

## Segment 1 — Normal Surveys journey on Android

1. Open the installed SiteWise app on device `22c9eedb`, signed in as `tabhello1612@gmail.com`, and open **Surveys**.
2. Show the revision-14 card titled **SYNTHETIC TECHNICAL TEST — EGD-CS questionnaire**. The card now says **Submitted. 11 saved answers.**
3. Show the saved completion screenshot. It displays **Thank you**, **11 saved answers**, and the existing **Submission status: Unresolved** label. Explain that this label is a research/report eligibility disposition and conflicts with the completed session state; it does not mean answers or mandatory evidence were missing.
4. Show the database readback: session `36ad314b-aeab-4b3b-b7e7-ae4764da49dc` is `SUBMITTED`; all 11 questions were presented and answered; all 11 release-specific mandatory evidence obligations are `RESOLVED`; EGD-CS reports `NORMAL_COMPLETE`; receipt and decision integrity hashes validate.
5. Explain that the respondent consented to the six-part human development pretest notice. The bounded authority is development-only, does not authorize production fielding, and expires at `2026-12-07 03:27 MYT` (readback conversion from UTC).

**Do not** claim this owner's journey exercised pause/resume, branches, skips, screen-out, early completion or answer revision: it did not. The current route presented all 11 questions.

## Segment 2 — Adaptive routing evidence

Use `CURRENT_ADAPTIVE_FOLLOWUP_FIXTURE_EXECUTION.json` and the associated persisted technical demonstration evidence under `current_respondent_traces/` to show conditional branching, skip behavior, evidence-sufficient early completion, normal completion, screen-out, nonresponse/evidence insufficiency and answer revision/re-evaluation. Keep the classification visible: the adaptive fixture evidence is development test evidence and is separate from the human pretest session. Explain the journey-specific trace and applicable evidence obligation at each transition; do not infer that the owner's 11-question normal completion demonstrated every behavior.

If asked whether each behavior was persisted as an ordinary respondent record, distinguish the artifact's stated provenance. In particular, `CURRENT_ADAPTIVE_FOLLOWUP_FIXTURE_EXECUTION.json` explicitly labels its checks `FIXTURE_ONLY` and says it is not DB persistence. Use only the separate `current_respondent_traces/` readbacks that identify actual persisted session IDs as persisted evidence. Never describe a fixture-only case as a persisted respondent journey.

## Segment 3 — Research report and EE-01

Open the existing MD-01755 report using the assessment list's **View report** action. Show the eleven charts and the three saved AI explanations, retaining their visible synthetic/demo and not-report-admissible labels. The saved Chrome comparison is 11/11 chart rows matched to the stored chart source. Explain that the report package is synthetic technical QA, and its source admission is withheld; it is not a customer research report.

For the AI explanations, explain the audit finding: three provider outputs match their bound technical measurement values and question/snapshot associations; they do not interpret results against the entrepreneur's expected answers or the business construct. Eight additional visible items are offline technical fixtures, not eight more AI runs. Exact byte-for-byte replay of the historical model requests is not verified because only payload hashes were retained.

## Evidence to open during the presentation

- `REV14_HUMAN_PRETEST_POSTSUBMISSION_READBACK.json` — actual session, question/answer/objective mappings, EGD trace, evidence states and receipt/hash checks.
- `REV14_HUMAN_PRETEST_COMPLETION_22C9.png` — actual Android completion screen.
- `REV14_SURVEYS_AFTER_SUBMISSION_22C9.png` — actual Surveys card after submission.
- `CURRENT_ADAPTIVE_FOLLOWUP_FIXTURE_EXECUTION.json` and `current_respondent_traces/` — separate routing demonstrations; always inspect each artifact's provenance.
- `CHROME_ACTUAL_VERIFICATION_20261206.md` and its linked chart/explanation screenshots — actual report render and saved-value comparison.
- `EXPLANATION_ENGINE_CORRECTNESS_AUDIT.md` and `EXPLANATION_EVIDENCE_COMPARISON.json` — CP16 interpretation and provenance audit.

## Known issues to disclose

1. The submitted completion UI shows `UNRESOLVED` although session and EGD execution are complete and mandatory evidence is resolved. Fix the presentation/lifecycle semantics before claiming unambiguous completion acceptance.
2. Nested EGD trace metadata says `PRODUCTION` while the governing authority and actual submission are `ISOLATED_TEST`, with production fielding disabled. This is a trace-label defect; it is not production authorization.
3. The submitted human pretest did not exercise pause/resume.
4. The persisted cross-account journey verifies revision-14 access through normal Surveys and EGD-CS execution, but owner acceptance remains pending.
5. Objective-completeness CP14 enhancement remains deferred by owner and is a known limitation; the readback establishes only the adopted release's 11 evidence obligations.

## Acceptance boundary

The owner should review this scenario and the evidence before final owner acceptance. Do not change the submitted session, rerun it, create extra explanations, issue cloud calls or present synthetic responses as customer evidence.
