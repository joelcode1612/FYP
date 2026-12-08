# FYP Adaptive Questionnaire Demonstration Gap Investigation

**Date:** 2026-12-06 MYT  
**Status:** `PROPOSAL_UNDER_REVIEW` — investigation complete; no implementation or owner acceptance.  
**Scope:** Read-only review of revision 14's existing business context, selected objectives, actual QG records and prompt contracts, adaptive routing prompt/validator, adopted EGD-CS catalogue/policy and persisted human journey. Revision 14 and session `36ad314b-aeab-4b3b-b7e7-ae4764da49dc` are preserved. No cloud calls, question regeneration, database mutation, release change, or CP14 enhancement work occurred.

## Executive finding

Revision 14 did not omit conditional routing because eleven questions were too few. It contains eleven distinct measures (below the confirmed 15-question ceiling), but the selected objectives and measures are mostly independent. The actual generation path asked for one measurement candidate at a time, while the active whole-pool routing prompt expressly rejects invented dependencies, terminal decisions and evidence-sufficiency rules. The adopted catalogue then declares every one of its eleven requirements mandatory and unconditionally applicable. It authorizes no supplementary omission or early-completion policy.

The owner’s actual response followed the all-applicable path: all eleven questions were shown and answered. The route trace has 11 `SHOWN`, 0 `NOT_SHOWN`, no branch, and no early terminal. This confirms normal completion, not a question-count limitation.

A separate screen-out terminal is present in revision 14 for `NOT_OFFICE_WORKER`. Its scientific basis is not adequate as currently stated: the question is a self-reported segment classifier, while the BCB treats office-worker membership/catchment as sampling-time verification. The prior audit explicitly cautions that segment classification alone does not establish participant ineligibility. The respondent answered `OFFICE_WORKER`, so the path was not triggered in this session.

## Findings by cause

| Candidate cause | Finding | Evidence and effect |
|---|---|---|
| Business Context Brief | **Material contributor.** The confirmed context describes a planned café in Kota Damansara, its broad offer, a social-visit occasion, and office workers as the target segment. It does not define a reference-period behavior funnel, recent-orderer subpopulation, conditional service experience, or independently justified eligibility boundary for an adaptive F&B instrument. | The eleven confirmed stems measure separate preferences/intentions/classification constructs. No factual dependency between those constructs is implied by the brief. An address is not a defined catchment. |
| Selected research objectives | **Material contributor.** O01–O06 and approved AO01/AO03 objectives ask about separate interest, product preference, service mode, convenience, price-information needs, alternatives, and access/barriers. | Eight objective IDs are measured. These are legitimately independent cross-sectional measurements; making one depend on another merely to create a route would bias coverage. O06 segment classification is not itself proof of eligibility. |
| Active Question Generation input/prompt | **Material limitation in the executed path.** The persisted runs name `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2`; the service builds per-objective/purpose requests with `maximum_questions=1`. The compact candidate has no whole-instrument navigation authority; response routing targets are validated as `END`. | QG proposes individual measurement items, not a full conditional graph. Its actual BCB projection, objective, measurement purpose and existing items support grounded item drafting, not a respondent-flow plan. A newer QG-V7 prompt exists in source and can carry prerequisites/applicability for candidate drafting, but it was not the prompt used for these revision-14 calls; even that prompt forbids the model from emitting final navigation/termination authority. |
| Generated measurements | **No demonstrated scientific dependency among the eleven.** All selected items have their own construct and population; the current catalogue makes each unconditional. | Examples include overall concept interest, category preference, service-mode preference, access difficulty, price-information needs and barrier perceptions. These should remain independently measurable for every in-scope respondent. Conditional follow-up is justified only for a narrower construct such as prior delivery reliability among respondents who actually used delivery. |
| Adaptive Routing LLM input/prompt | **Direct cause of no proposed branch/early-complete plan.** The active `AR-LT-PROMPT-4-POOL-2` whole-pool prompt sees confirmed questions and answer-code facts, but says independent questions should be abstained as independent; it permits only executable option facts, `ALL` conditions and `ADMIT` effects. It explicitly disallows group exits, evidence-sufficiency rules, utility and new termination authority. | This is intentional governance: the LLM may propose a narrow applicability dependency, not choose who is eligible or decide the survey is complete. Since the question set had no scientifically grounded prerequisite, abstention was the correct result. |
| Routing candidate validation | **Restrictive by design, and relevant.** The generic contract supports a broader set than the active pool prompt, but executable pool candidates are narrowed to a single target and exact answer-code facts. The active prompt cannot express OR/ANY, a group exit, WITHHOLD, `TERMINATE`, or evidence-sufficiency stopping. | The deterministic validator requires grounded facts and checks candidate/manifest bindings. It does not let an LLM turn a negative preference into a terminal or invent a relationship. Screen-out/early-completion authority is handled separately by governed terminal policies. |
| EGD-CS catalogue / adopted policy | **Primary execution constraint.** `KOTA14-EXACT11-EVIDENCE/1` has 11 requirements, all `mandatory=true`, all with empty applicability. `allow_supplementary_omission=false`, `evidence_completion_policy_id` is empty, and there is no adopted early-completion policy. | The runtime therefore must collect every applicable item; in this release every listed item applies. It cannot legitimately skip a mapped required item or complete early. It can represent applicability and early completion in the existing engine, but revision 14 did not adopt those rules. |
| EGD-CS eligibility | **Separate unresolved scientific issue.** The release does contain `KOTA14-SELFREPORTED-TARGET-QUALIFICATION/1` for `NOT_OFFICE_WORKER`, but the corresponding item is a segment self-classifier and the BCB says sampling verifies target membership. | The runtime has structural checks that a screen-out condition references a qualification-role requirement. Those checks do not make the underlying criterion scientifically justified. Do not present this condition as an accepted eligibility rule without a valid target-frame decision. |
| Selected-objective completeness validation | **Known deferred gap; blocks safe adoption of the proposed objective-conditioned catalogue.** Existing validation does not independently bind every selected objective to all mandatory evidence obligations. | The owner deferred the CP14 objective-to-evidence enhancement. The proposed design below is therefore a review artifact only; its conditional objective map must not be adopted or published until that separate deferred decision is revisited. This report does not resume CP14 work. |

## Independent questions versus adaptive opportunities

The current interest, product preference, service-mode preference, access, usual-alternative and price-information questions do not depend on each other. For example, low concept interest is still valid evidence for interest and does not make price-information needs or access perceptions inapplicable. These should not be skipped to shorten the questionnaire.

A real adaptive opportunity exists when the *construct itself* has a bounded population: delivery reliability applies to respondents who have used delivery; recent group-order channel applies to respondents who recently arranged a group order; reasons for a cited barrier apply to respondents who report a barrier. The gate establishes applicability, while the conditional evidence obligation remains mandatory for respondents to whom it applies. A definite “no prior use” makes that experience measure inapplicable; a refusal or “cannot recall” does not establish “no” and must remain unresolved/nonresponse under the consented policy.

## Alternative F&B scenario for owner review

### Proposed brief (hypothetical, not yet a confirmed BCB)

A café in Kota Damansara is considering a **weekday office-lunch pre-order service** with collection and delivery choices. Before any generation, the owner must decide whether this is a real concept worth evaluating, confirm the menu/service wording, and define a named office catchment. The current assessment address alone cannot supply that catchment. The target would be adults who work at least one day each week in that owner-defined catchment; this makes the two screeners below explicit eligibility checks. No exact price, delivery promise, menu item, or operational capability is assumed.

### Research objectives

| ID | Proposed objective | Population/applicability | Required evidence |
|---|---|---|---|
| D01 | Describe recent weekday lunch purchasing frequency at work. | All eligible respondents. | Q4 substantive frequency response. |
| D02 | Measure stated likelihood of trying the proposed pre-order lunch service. | All eligible respondents. | Q5 substantive ordinal response. This is stated intention, not demand. |
| D03 | Measure preferred fulfilment mode for a weekday workplace lunch. | All eligible respondents. | Q6 substantive preference. |
| D04 | Identify preferred broad lunch category. | All eligible respondents. | Q7 substantive preference. Menu categories must be owner-confirmed or labeled hypothetical. |
| D05 | Describe the channel used for a recent office group-lunch order. | Respondents answering yes to Q3. | Q8 if Q3=yes; otherwise D05 is `INAPPLICABLE`, not missing. |
| D06 | Describe delivery timeliness among recent office group-lunch orderers who used delivery. | Q3=yes and Q8 is a delivery code. | Q9 if both conditions hold; otherwise `INAPPLICABLE`. |
| D07 | Measure whether any listed barrier would reduce stated likelihood of trying the service. | All eligible respondents. | Q10 substantive yes/no. No is a finding, not screen-out. |
| D08 | Identify a principal barrier and useful mitigation among respondents reporting a barrier. | Q10=yes. | Q11 and Q12; both mandatory for this conditional objective. Q10=no makes D08 inapplicable. |

The D05, D06 and D08 scopes are explicitly conditional. Q3/Q8/Q10 establish the scope and do not turn refusal or missing evidence into a negative answer. All applicable selected objectives remain mandatory.

### Proposed 12-question pool

Eligibility screeners are not counted as research outcomes. The research pool is 12 distinct questions total, below the 15-question ceiling.

| # | Proposed stem and response options | Mapping and routing |
|---:|---|---|
| 1 | **Are you 18 years old or older?** `Yes`; `No`; `Prefer not to answer`. | Eligibility only. `No` may screen out only if the approved target is adults. Refusal leaves eligibility unconfirmed/participant may decline; do not label it a definite ineligible finding. |
| 2 | **Do you currently work at least one day per week at an office within [owner-confirmed catchment]?** `Yes`; `No`; `Not sure`; `Prefer not to answer`. | Eligibility only. `No` may screen out only if the owner approves that exact sampling boundary. “Not sure”/refusal is unresolved or voluntary exit, not a negative eligibility fact. |
| 3 | **During the past 30 days, did you personally choose, arrange, or place a weekday lunch order for two or more people at your workplace?** `Yes`; `No`; `Cannot recall`; `Prefer not to answer`. | Applicability filter for D05, not an eligibility screen. `Yes` admits Q8. `No` makes D05 inapplicable. Cannot recall/refusal does not establish no. |
| 4 | **During the past 30 days, on how many weekdays did you buy lunch from a café, restaurant, or food outlet while at work?** `0`; `1–2`; `3–5`; `6–10`; `11 or more`; `Cannot recall`; `Prefer not to answer`. | D01; all eligible. Report ordered categories, not an invented mean. |
| 5 | **If this weekday office-lunch pre-order service were available, how likely would you be to try it in the next three months?** `Very unlikely`; `Unlikely`; `Neither likely nor unlikely`; `Likely`; `Very likely`; `Cannot judge`; `Prefer not to answer`. | D02; all eligible. Hypothetical stated intention, not demand or purchase forecast. |
| 6 | **For a weekday lunch at work, which fulfilment option would you prefer?** `Collect it yourself`; `Have it delivered to work`; `No preference`; `Neither`; `Cannot judge`; `Prefer not to answer`. | D03; all eligible. |
| 7 | **Which broad lunch category would you most want considered for a workplace pre-order?** `Rice-based meal`; `Noodle-based meal`; `Sandwich or wrap`; `Salad or other light meal`; `Bakery item or snack`; `No preference`; `None of these categories`; `Cannot judge`; `Prefer not to answer`. | D04; all eligible. Categories require owner review; until then they are hypothetical options, not the café’s confirmed menu. |
| 8 | **Thinking about your most recent weekday group-lunch order at work in the past 30 days, how was it obtained?** `Direct from a food outlet for collection`; `Direct from a food outlet for delivery`; `Delivery platform`; `Workplace cafeteria/caterer`; `Other`; `Cannot recall`; `Prefer not to answer`. | D05; show only if Q3=yes. Delivery codes make Q9 applicable. Other channel answers do not. |
| 9 | **For that most recent office lunch delivered to work, did it arrive at about the time you expected?** `Earlier than expected`; `About when expected`; `Later than expected`; `Cannot recall`; `Prefer not to answer`. | D06; show only if Q3=yes and Q8 indicates delivery. Do not infer delivery quality from non-delivery channel. |
| 10 | **Would any of these factors make you less likely to try the proposed weekday office-lunch service?** `Yes`; `No`; `Cannot judge`; `Prefer not to answer`. | D07; all eligible. `No` is substantive barrier-absence evidence; it does not screen out. `Yes` admits Q11/Q12 and D08. |
| 11 | **Which one would be the main barrier for you?** `Order cut-off time`; `Collection distance or time`; `Uncertain delivery timing`; `Menu does not suit me`; `Coordinating a group order`; `Other`; `Cannot judge`; `Prefer not to answer`. | D08; only if Q10=yes. |
| 12 | **Which change would most help with the barrier you selected?** `A later order cut-off`; `A wider collection window`; `More predictable delivery timing`; `More suitable menu choices`; `An easier way to combine a group order`; `Other`; `None of these`; `Cannot judge`; `Prefer not to answer`. | D08; only if Q10=yes. D08 is complete only after both Q11 and Q12 have sufficient responses under reviewed nonresponse rules. |

### Expected respondent paths

| Profile | Answers/path | Expected terminal and evidence result |
|---|---|---|
| Eligibility screen-out | Q1=`No`, or Q1=yes and Q2=`No` under the owner-confirmed target definition. | `SCREEN_OUT` at the justified eligibility item; no D01–D08 customer measurement is attributed to the out-of-scope respondent. Preference answers never trigger screen-out. |
| Conditional branch and skip | Eligible; Q3=`Yes`, Q8=`Direct from a food outlet for collection`. | Q8 is shown; Q9 is `INAPPLICABLE` and skipped because no delivery was used. All eligible core D01–D04/D07 measures remain required. |
| Separate experience branch | Eligible; Q3=`Yes`, Q8=`Delivery platform`. | Q8 is shown, then Q9 is shown. D06 denominator is only respondents meeting both prerequisite conditions. |
| Evidence-sufficient early completion | Eligible; Q3=`No`, Q10=`No`; all all-eligible D01–D04/D07 evidence is substantive. D05/D06/D08 are inapplicable. | Only after all applicable mandatory objectives are sufficient, an owner-approved evidence-completion terminal may return `EARLY_COMPLETE`; Q8/Q9/Q11/Q12 are not treated as negative or missing. |
| Normal completion | Eligible; Q3=`Yes`, Q8=`Delivery platform`, Q9 answered; Q10=`Yes`, Q11/Q12 answered. | Every applicable objective is covered; no branch remains pending, so `NORMAL_COMPLETE`. |
| Nonresponse guard | Eligible but refuses/cannot recall at Q3 or a required question. | Do not treat as `No`, skip as if inapplicable, or declare evidence-sufficient completion. Record refusal/nonresponse and preserve the right to stop/submit incompletely only under existing authorized policy. |

The early-completion path is conditional on a future reviewed/adopted evidence-completion policy. It cannot be enabled by merely making D05/D06/D08 optional. The existing objective-completeness binding gap is currently deferred, so this proposal is not ready for adoption.

## EE-01 and Explanation Engine plan

| Measure | EE-01 population/denominator | Explanation Engine must state |
|---|---|---|
| Q1–Q2 eligibility | Screened counts and dispositions; exclude from customer-preference denominator. | Which approved target boundary was applied; do not describe a screen-out as preference evidence. |
| Q3/Q8 recent-order measures | Q3 filter population; Q8 only among Q3=yes. Preserve `cannot recall` and refusal separately. | That Q8 is conditional and its denominator is the eligible recent group-orderer subset. |
| Q9 delivery timing | Q3=yes and Q8=delivery only. | Denominator is prior delivery users in this instrument, not all respondents; do not call a selected preference actual performance. |
| Q4–Q7 | All eligible respondents with question-specific substantive V. | Q4 is recalled frequency bands; Q5 is stated future intention; Q6–Q7 are stated preferences. None alone is observed demand. |
| Q10 barrier presence | All eligible respondents with substantive yes/no V. | `No` is barrier-absence evidence; refusal/cannot judge stays separate. |
| Q11–Q12 | Q10=yes respondents; report each conditional denominator and unresolved responses. | Which barriers and mitigations were selected, with no causal claim or business recommendation unsupported by design. |

All non-shown/inapplicable questions must be excluded from their applicable denominator, not counted as “No.” AI explanations must bind to exact question version/snapshot, show denominators and synthetic/development provenance, compare with owner expectations only if confirmed and authorized, and avoid converting stated intention into demand/revenue. EE-01 remains the sole calculation authority.

## Proposed execution budget (review only; no permission to spend)

A compact LLM-assisted plan would target **10 QG research-measurement slots** (Q3–Q12; Q1–Q2 are owner-authored deterministic eligibility items) and one whole-pool Adaptive Routing Design request:

- Question Generation: 10 initial slots × maximum 3 attempts (initial plus at most two recovery rounds) = **30 dispatch ceiling**.
- Adaptive Routing Design: **1 dispatch ceiling** for the full confirmed pool, only after validated/owner-reviewed questions and an exact input preview.
- Proposed maximum before explanation work: **31 provider dispatches**. No explanation-generation dispatch is included; prepare measurement/interpretation specifications first and seek a separate decision if external explanation calls are later needed.
- Provider, model, price, exact token ceilings, and monetary cap must be confirmed in a fresh preview; no cost estimate is inferred here.
- The historical **43/45** QG consumption is preserved and is bound to the existing Kota revision-14 campaign/context; its remaining two dispatches are not treated as authority for a new BCB or campaign.
- A deterministic, owner-authored alternative could avoid QG calls, but routing candidate execution/adoption still needs the existing workflow and whatever exact owner authorization that workflow requires.

This is a planning ceiling only. It does not authorize any QG or routing call. No authorization, consent, or budget has been created or altered.

## Dependencies and review boundary

1. Owner review/approval of the alternative concept and target definition, including the exact named catchment; do not infer it from the property address.
2. Separate owner decision to create/confirm a new BCB/revision and selected research objectives. Revision 14 remains immutable.
3. Separate decision on whether to resume the deferred objective-to-evidence completeness work. It is required before safely adopting conditional objective obligations or evidence-sufficient early completion. This investigation does **not** resume that work.
4. If authorized later: revise the active QG/AR request contracts or supply manually reviewed candidates only through existing mechanisms; confirm correct dependencies, screen-out semantics and question count ≤15; validate catalogue, denominator definitions, nonresponse handling and terminal policies; then adopt and publish as a separate release.
5. Run isolated respondent profiles and read back persisted traces/EE-01 snapshots before any FYP demonstration claim. Keep production recruitment and fielding outside scope.

## Checkpoint disposition

- Revision-14 live respondent session: preserved and previously verified; no changes.
- Current 11-question instrument: unchanged; normal completion remains the only demonstrated path for the owner’s human pretest.
- Adaptive architecture cause analysis: complete from saved source and execution evidence.
- Alternative F&B design: `PROPOSAL_UNDER_REVIEW`.
- New QG/AR execution, alternative BCB, policy adoption/publication: not authorized/performed.
- CP14 objective-completeness enhancement: remains `DEFERRED_BY_OWNER — CONDITIONAL_FUTURE_EXECUTION`.
- Owner acceptance: `PENDING`.

