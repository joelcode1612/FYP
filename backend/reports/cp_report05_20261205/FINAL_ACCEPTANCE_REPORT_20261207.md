# SiteWise — Final acceptance report: Adaptive Routing, customer execution and end-to-end verification

Prepared: 2026-12-07  
Scope: CP-01 to CP-08 from the remaining Adaptive Routing / customer execution investigation.  
Evidence root: `backend/reports/cp_report05_20261205/`.

## 1. Executive outcome

The functional workflow is verified for the evaluated releases, with two important boundaries:

1. **Customer questionnaire execution is functional.** The original `EVIDENCE_INSUFFICIENT` state was correct: both saved answer events were `SKIPPED` with `value_json=null`, so mandatory evidence requirements `EV_O02` and `EV_O04` could not be resolved. A fresh owner-authorized development release was completed with substantive answers and reached `SUBMITTED` / `NORMAL_COMPLETE` / `COMPLETED`.
2. **The Adaptive Routing provider behaved correctly on the evaluated pools.** Three genuine cloud executions (historical EP-02341 plus two new bounded calls) produced 0 `PROPOSE` candidates and 15 correct `INDEPENDENT_QUESTION` abstentions. Validation accepted 15/15; no provider, validation or persistence defect was found. The evaluated confirmed pools contain no scientifically valid executable dependency, so a conditional rule would have had to be fabricated.
3. **Screen-out is an EGD-CS policy responsibility, not an AR LLM output.** It was prepared, adopted and exercised. Early completion is supported by the engine but no early-completion policy was adopted for the evaluated releases, so it remains a demonstrated capability boundary rather than a fielded result.
4. **Report integration was verified with synthetic/development data only.** Production report admission remains deliberately held.

No source-code correction was required for either major investigation finding. The defects were: an incomplete respondent execution (skipped answers) and a locally authored reference that initially overstated two dependencies; both were corrected in evidence and procedure, not by altering provider outputs or validators.

## 2. CP-01 — Customer authorization and execution

### Root cause

Authoritative session `26123356-8af3-490e-a58e-4bc3a2a1a965` showed:

- state `ACTIVE`, revision 3, `consented=true`;
- both answer events `state=SKIPPED`, `value_json=null`;
- routing status `EVIDENCE_INSUFFICIENT`, reason `NO_ACTIONABLE_QUESTION_FOR_OUTSTANDING_OBLIGATIONS`;
- unresolved mandatory requirements `EV_O02`, `EV_O04`.

The adopted EGD-CS policy for that release correctly mapped both questions to those requirements. The blocker was therefore caused by skipped substantive answers, not missing policy, bad grant, broken invitation, stale manifest, or validation filtering.

### Correction and verification

A new bounded development release was prepared through the existing publication and authority mechanisms:

- synthetic run: `d2bf62b2-93e0-5e4e-8ea9-e569e0ad041d` (derived UUIDv5 from the prior authorized run);
- release: `69f5ec90-e95d-5753-999c-04bd053cbe4c`;
- campaign: `8a8a311f-66cf-4df7-8f31-b8b5ba6dbc30`;
- manifest: `d5e97d939a46621c794285beafe54b358e610e21721e421c5cce17d5c846fc81`;
- authority event: `1a1636a7-2400-4367-99b2-636080170b97`;
- source class `SYNTHETIC_FIXTURE`, `fielding_authorized=false`, `production_fielding_authorized=false`;
- respondent: `tabhello1612@gmail.com` / `32ef694a-69b0-4863-a77f-b9cf6c056b56`.

Fresh session `f443521f-a4fe-489f-a160-76e9458a5d85` completed:

- question sequence: `v7:cbcabc8b…` then `v7:de303846…`;
- substantive answers: `OTHER_BEVERAGES` and `DINE_IN`;
- `EV_O02` and `EV_O04`: `RESOLVED`;
- adaptive status: `NORMAL_COMPLETE`;
- session status: `SUBMITTED`;
- lifecycle status: `COMPLETED`;
- consent and receipt hashes validated.

Evidence: `CP01_FRESH_DEV_RELEASE_22C9.json`, `CP01_SUBSTANTIVE_NORMAL_COMPLETION_22C9.json`, `REV14_HUMAN_PRETEST_POSTSUBMISSION_READBACK.json`.

### Device note

The device `22c9eedb` was connected and previously used for invitation visibility, consent, answer interaction and review-hold screenshots. At the retest stage the physical device had returned to its lock screen; I did not attempt to bypass the lock. The fresh substantive completion was therefore driven through the existing authorized CQ service path, not by tapping the device UI. Earlier device evidence remains in `CP01_*_22C9.png`.

## 3. CP-02 / CP-04 — Why the AR LLM produced only independent questions

### Genuine cloud evidence

| Execution | Questions | Proposals | Abstentions | Validation | Tokens | Seconds |
|---|---:|---:|---:|---|---:|---:|
| EP-02341 historical | 2 | 0 | 2 | 2/2 accepted | 9,010 | 8.858 |
| Pool A new | 11 | 0 | 11 | 11/11 accepted | 42,281 | 40.644 |
| Pool B new | 2 | 0 | 2 | 2/2 accepted | 8,884 | 10.612 |
| New calls combined | 13 | 0 | 13 | 13/13 accepted | 51,165 | 51.256 |

All calls returned HTTP 200, exact requested/returned model identity, `finish_reason=stop`, and `validation.result=PARSED`. Persisted candidates retained `source=CLOUD_PROVIDER` / `answer_origin=CLOUD_PROVIDER`. Zero candidates were rejected by validation or persistence.

### Causal classification

**Classification: correct provider output; no evidence of application AR failure.**

The pre-execution reference initially proposed two Pool A dependencies. After the cloud run, the exact authoritative measurement clauses were rechecked:

- `v7:f32d2f67…` is a self-reported grouping variable linked to an independently answered item; it is not a response gate.
- `v7:86ff52ce…` contains the full concept in its stem and its note says interest is answered independently and linked afterwards.
- `v7:fff75dd7…` already contains `NO_USUAL_ALTERNATIVE` as an internal substantive code; the alternative source is screened at sampling.
- `v7:b8d27cd5…` is a supporting screen with its own no-alternative code.

Creating a dependency would have required inventing a fact, treating self-report as verified eligibility, or using unsupported OR/WITHHOLD logic. The provider abstained with justifications matching those clauses.

Evidence: `AR_CLOUD_EVALUATION_REFERENCE_20261207.md`, `AR_CLOUD_EVALUATION_RESULTS_20261207.md`, `AR_CLOUD_EVALUATION_METRICS_20261207.json`, `AR_CLOUD_EVALUATION_PER_QUESTION_20261207.json`, `AR_CLOUD_EVAL_20261207/POOL_A_RESULT.json`, `AR_CLOUD_EVAL_20261207/POOL_B_RESULT.json`.

## 4. CP-03 — Meaningful adaptive test cases

Pool A (11 questions) covered independent classifiers, concept-interest items, service preference, perceived access and information needs. Pool B (2 questions) was the negative-control pool.

No third cloud call was made because no available confirmed pool contained a scientifically valid, executable dependency. A third call on an invented dependency would have produced fabricated research evidence and was explicitly excluded.

**Classification: completed with limitation** — the test suite proved correct abstention and negative control, but did not prove cloud generation of a conditional `PROPOSE` because no valid conditional pool existed.

## 5. CP-05 — Terminal-policy responsibility

Evidence: `CURRENT_EGD_POLICY_ADOPTION.json`, `routing_design_engine.py`.

- Screen-out policy `KOTA14-SELFREPORTED-TARGET-QUALIFICATION/1` was prepared and adopted through the EGD-CS ready-set policy path.
- The engine authorizes `SCREEN_OUT` only when the policy id exists in the compiled design and an `AuthorizedTerminalPolicy` condition evaluates true.
- Early completion requires `evidence_completion_policy_id`, an `EARLY_COMPLETE` terminal with the same policy id, and an adopted `AuthorizedTerminalPolicy`. No such policy is adopted in the evaluated releases, so early completion was not observed at runtime.
- The AR prompt/output contract does not generate screen-out or early-completion policies.

Runtime screen-out was exercised in `current_respondent_traces/kota14-01.json`: one qualification answer, `status=SCREEN_OUT`, `can_submit=true`, policy id present. Nonresponse hold was exercised in `kota14-02.json`.

## 6. CP-06 — Respondent runtime

Verified:

- normal completion with substantive answers (fresh session and nine synthetic varied sessions);
- screen-out after qualification answer;
- nonresponse remains `AWAITING_ANSWER` rather than being forced to complete;
- stale skip answers correctly produce `EVIDENCE_INSUFFICIENT`;
- conditional skipping and early completion are engine-supported but were not exercised because the adopted designs have no applicable conditions or early-completion policy;
- unauthorized terminal policies are rejected by the compiled design check.

Evidence: `CP01_SUBSTANTIVE_NORMAL_COMPLETION_22C9.json`, `CURRENT_INTEGRATED_RESPONDENT_RESULTS.json`, `current_respondent_traces/*.json`, `REV14_HUMAN_PRETEST_POSTSUBMISSION_READBACK.json`.

## 7. CP-07 — Assessment-to-report chain

The existing chain is evidenced by `CURRENT_RESEARCH_REPORT_API_READBACK.json` and browser evidence files `CHROME_ACTUAL_REPORT_DESTINATION_20261206.jpg`, `CHROME_RENDERED_REPORT_DOM_20261206.txt`, and `CHROME_EE01_CHART_*.jpg`.

Observed chain:

1. published dynamic questionnaire binding read;
2. persisted synthetic session answers;
3. submission receipts;
4. question-version chart snapshots;
5. denominator `Q/S/A/V` accounting;
6. synthetic preview limitations;
7. offline explanation fixture with V01–V10 validation;
8. report admission held with `SYNTHETIC_DATA_NOT_REPORTABLE`;
9. no production finding asserted;
10. browser-rendered report, charts and explanation confirmed.

This is a technical integration verification, not production research acceptance.

## 8. CP-08 — Final acceptance matrix

| Item | Root cause / finding | Classification | Correction | Verification | Remaining limitation | Owner action |
|---|---|---|---|---|---|---|
| CP-01 | Two answer events were `SKIPPED`; mandatory evidence unresolved | Correct validator behaviour, not code defect | Fresh authorized development release/session with substantive answers | `SUBMITTED`, `NORMAL_COMPLETE`, `COMPLETED`, EV resolved | Final fresh UI taps not repeated because device was locked | Unlock device if a second visual replay is required |
| CP-02 | Evaluated pools contain no valid executable dependency | Correct provider output | Reference corrected, provider data untouched | 3 genuine calls, 0 proposals, 15/15 accepted | No conditional `PROPOSE` demonstrated | Confirm a scientifically valid dependency pool for a future bounded call |
| CP-03 | Pool A/B are independent/negative-control pools | Completed with limitation | No fabricated dependency introduced | Per-question evidence table | Conditional branch coverage remains capability-only | Approve a valid conditional questionnaire design if FYP must demonstrate it |
| CP-04 | Cloud calls genuine and governed | Verified | Consent recorded, budget bounded | Exact prompt/request hashes, usage, receipts | No further calls needed | None |
| CP-05 | Screen-out belongs to EGD-CS | Verified | Existing adopted policy reused | Screen-out trace and compiled design readback | Early completion not adopted | Adopt an early-completion policy only if scientifically justified |
| CP-06 | Runtime enforces evidence, screen-out and holds correctly | Verified | No code change | Normal, screen-out, nonresponse and skip traces | Conditional branch not exercised on adopted design | Use a valid adopted conditional design for that demo |
| CP-07 | Report chain works but admission held | Verified synthetic integration | No code change | Report API readback and browser evidence | No production reportable evidence | Authorize real fielding and reporting only after research readiness |
| CP-08 | Functional workflow established | Provisionally accepted | Evidence consolidated | This report | Trace label `adaptive_execution.scope=PRODUCTION` remains a known display defect despite isolated authority | Decide whether the cosmetic scope-label defect must be fixed before submission |

## 9. Files created or modified in this continuation

- Edited: `AR_CLOUD_EVALUATION_REFERENCE_20261207.md` (post-execution reference correction).
- Created: `AR_CLOUD_EVAL_20261207/AR_CLOUD_EVALUATION_RESULTS_20261207.md`.
- Created: `AR_CLOUD_EVAL_20261207/AR_CLOUD_EVALUATION_METRICS_20261207.json`.
- Created: `AR_CLOUD_EVAL_20261207/AR_CLOUD_EVALUATION_PER_QUESTION_20261207.json`.
- Created: `CP01_FRESH_DEV_RELEASE_22C9.json`.
- Created: `CP01_SUBSTANTIVE_NORMAL_COMPLETION_22C9.json`.
- Created: `FINAL_ACCEPTANCE_REPORT_20261207.md`.
- Created diagnostic screenshots: `CP01_RETEST_00_CURRENT.png` through `CP01_RETEST_09_CLOSE_SHADE.png` (device lock-state evidence only).

No production QG/AR prompt, provider response, validator, publication record, historical release or saved decision was altered.
