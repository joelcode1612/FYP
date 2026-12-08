# Reconciliation: Adaptive Successor on the Confirmed Kota Damansara BCB

**Prepared:** 2026-12-06 MYT  
**Status:** `PROPOSAL_UNDER_REVIEW`; no implementation, model call, confirmation, adoption, release or owner acceptance.  
**Decision scope:** Reconcile the earlier hypothetical weekday office-lunch proposal with the owner’s preference to retain the confirmed Kota Damansara business context. Preserve revision 14 and completed respondent session `36ad314b-aeab-4b3b-b7e7-ae4764da49dc` unchanged. No cloud calls or DB/source changes were made.

## Recommendation

Use a successor questionnaire based on the **existing confirmed Kota Damansara BCB**. Do not proceed with the office-lunch alternative unless the owner later chooses a different research scenario. The existing BCB already supports a narrow, scientifically grounded adaptive relationship within AO01: whether a respondent has a usual alternative for a social visit determines whether a comparison against that alternative is meaningful.

Recommended successor pool: **12 distinct questions**, below the maximum of 15:

- Reuse **9 of the current 11 question versions unchanged**.
- Publish successor versions for the two existing AO01 items: the usual-alternative source item and the concept-versus-usual-alternative comparison. Their option sets and expected-response bindings must be re-reviewed.
- Add **one binary usual-alternative applicability question**.
- Preserve all eight selected objectives: O01–O06, AO01 and AO03. Keep every applicable existing objective obligation mandatory.

The proposed route is:

```text
All other mandatory Kota Damansara measurements
                    ↓
Q12: Do you have a usual alternative for a social visit?
       ├─ No → AO01 source/choice comparison is inapplicable
       │       → after all other objective evidence is sufficient: EARLY_COMPLETE
       ├─ Yes → Q8 alternative type → Q7 concept-versus-alternative choice
       │        → after both are answered sufficiently: NORMAL_COMPLETE
       └─ Cannot judge / prefer not to answer → applicability unresolved;
               do not skip as “No” or claim evidence-sufficient completion
```

The “No” response is **not** a screen-out. Current business facts do not establish an in-questionnaire eligibility criterion. Retain the office-worker item as a segment measure; do not equate its response with verified sampling eligibility. If the FYP must demonstrate legitimate screen-out in a customer instrument, the owner must first define and authorize a true eligibility boundary (population and geography). The current BCB does not state a sufficiently exact catchment for that purpose.

## Comparison with the earlier 12-question office-lunch alternative

| Dimension | Weekday office-lunch alternative | Confirmed Kota Damansara successor (recommended) |
|---|---|---|
| Business facts | Requires a different proposed offer, recent behavior framing, and a defined office catchment. Those are not in the current BCB. | Reuses confirmed café concept, location, social-visit occasion, offer and existing objectives. |
| Scientific routes | Naturally supports recent-orderer and delivery-user follow-ups, barrier follow-ups, and an explicit new target-population screener, after new business decisions. | Supports an AO01 comparator branch: no usual alternative makes the comparison inapplicable; having an alternative makes it applicable. |
| Current questionnaire reuse | Little or none; it is a new instrument. | 9 exact current question versions reused; 2 AO01 items versioned; 1 applicability question added. |
| Distinct question count | 12. | 12. |
| Screen-out | Possible only after owner defines age/geographic/role eligibility. | Not supported by current confirmed facts; no screen-out is proposed. |
| CP14 dependency | Requires objective-conditioned obligations and the same deferred completeness guard. | Requires the same narrow objective-to-evidence guard, specifically for AO01’s conditional validation requirement. |
| Proposed model budget | Prior planning ceiling was 31 calls. | Reduced reuse-first ceiling: at most 3 coordinated QG dispatches plus 1 Adaptive Routing dispatch (4 total); no explanation call included. |

The earlier 31-dispatch alternative is retained as historical analysis, not a second implementation plan. The current-BCB successor is the single recommended route.

## Proposed successor question changes

The other nine current questions remain unchanged and retain their existing objective/measurement mappings. Their existing BCB scope includes the planned café, Kota Damansara The Strand, takeaway and delivery, broad product categories, advance ordering/quick collection, a social-visit occasion, and the existing target-customer framing. Existing confirmed option wording and expectations must be checked against the unchanged BCB, not broadened by inference.

| Successor item | Proposed wording/options | Objective and obligation |
|---|---|---|
| New Q12 — applicability | **For a social visit, do you have a usual food or drink place that you would normally consider as an alternative?** `Yes`; `No`; `Cannot judge`; `Prefer not to answer`. | AO01 applicability/existence. `Yes` makes the two following AO01 items applicable. `No` is substantive evidence of no comparator. Uncertainty/refusal leaves applicability unresolved. Not an eligibility question. |
| Revised usual-alternative item (current AO01 exploration item) | **For a social visit, which option best describes your usual alternative?** `An existing café`; `Another existing food or drink outlet`. | AO01 exploration, required only after Q12=`Yes`. Remove the `NO_USUAL_ALTERNATIVE` option because Q12 now records that state and the item is not shown to respondents without an alternative. Fresh question-version and owner-expectation review required. |
| Revised concept-comparison item (current AO01 validation item) | **For a social visit, would you choose the proposed café or your usual alternative?** `The proposed café`; `My usual alternative`; `Neither or equally both`; `Cannot judge`; `Prefer not to answer`. | AO01 validation, required only after Q12=`Yes`. Remove `NO_USUAL_ALTERNATIVE`; that response is covered by Q12. Do not carry forward the old expected code `NO_USUAL_ALTERNATIVE` to this new option set. The owner must confirm expected code(s) for the successor version. |

Place the AO01 sequence after the other applicable measures so a definite Q12=`No` can end the route only once O01–O06 and AO03 evidence has been collected. The sequence preserves the current objective set; it narrows AO01 validation to respondents who actually have a usual alternative, which is necessary for a meaningful comparator. For respondents without one, AO01 validation is explicitly `INAPPLICABLE`, not “failed” or “negative.”

The successor remains a new immutable confirmation/release bound to the same confirmed BCB facts. It must not rewrite revision 14, its existing release, owner expectations, or any historical session. The exact successor revision/confirmation must be assigned by the existing workflow, not assumed here.

## Execution paths and scientific controls

| Profile | Expected path | Completion condition |
|---|---|---|
| Usual alternative absent | All other mandatory items → Q12=`No`; skip AO01 source and comparison items. | `EARLY_COMPLETE` only after O01–O06 and AO03 are sufficient, AO01 exploration is resolved by the explicit absence answer, and AO01 validation is approved as inapplicable for this respondent. |
| Usual alternative present | All other mandatory items → Q12=`Yes` → successor alternative-source item → successor comparison item. | `NORMAL_COMPLETE` after both conditional AO01 obligations and all other applicable objective obligations are sufficient. |
| Q12 cannot judge/refused/missing | Do not infer a `No`; applicability of AO01 source/comparison remains unknown. | No evidence-sufficient completion. Preserve respondent refusal/pause/withdrawal rights under current policy. |
| Low or negative concept interest | Continue every other applicable selected-objective measurement. | Never screen out or terminate based on preference. |
| Office-worker segment code | Retain as segment classification and use only for valid, authorized subgroup reporting. | No screen-out unless a separately approved target/sampling rule establishes it as eligibility and the sampling frame is verified. |

Early completion is not a quota or a way to shorten every path. It is allowed only after the applicable objective obligations are actually resolved, including after answer revisions. For the “No usual alternative” profile, two AO01 comparison items are skipped because their comparison population does not exist; no response is fabricated. If the Q12 answer is missing, refused or uncertain, those items cannot be declared inapplicable.

The current EGD-CS runtime requires the existing evidence-completion terminal to be explicitly adopted (`evidence_completion_policy_id` bound to an `EARLY_COMPLETE` terminal) and `allow_supplementary_omission=true` before it can return early. The successor must set those only in its new immutable policy, and its validator must bind the early terminal to the exact Q12=`No` condition plus successful objective-coverage validation. No other mandatory obligation may be omitted; the current revision-14 policy remains unchanged.

## Can Question Generation coordinate relationships?

**Yes, the repository contains a path that can represent candidate prerequisites, but the executed revision-14 campaign did not use that coordinated path.** The actual QG ledger records `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2` with one candidate per objective/purpose request and `maximum_questions=1`. The compact fixed-option validator restricts response routing to `END`; it does not generate a whole-instrument design.

The source also contains the QG-V7 prompt/contract, which can carry applicability/prerequisite references to existing items or earlier temporary keys. That is candidate-planning capability, not authority to publish dependencies or terminate a respondent. It instructs the model not to emit final navigation/termination decisions. The next implementation should use this existing capability only after a server-bound whole-pool measurement plan exists; it should not create a second Question Generation service.

### Minimum coordinated QG changes

1. **Input assembly:** Build one revision-bound whole-pool packet containing the confirmed BCB facts, all eight selected objectives, all current question versions/expectations, measurement requirements, existing evidence mappings, burden cap, and an owner-reviewed dependency plan. Mark each item `REUSE`, `REVISE`, or `GAP`; do not send separate isolated objective calls that hide cross-objective relationships.
2. **Measurement plan:** Assemble a deterministic plan in the existing QG workflow. For this case the only approved relationship proposal is `Q12=YES → AO01 alternative source and AO01 comparison apply`; `Q12=NO → those two comparison-specific obligations are inapplicable`. Every other objective stays unconditional. The plan is review input, not authority to silently rewrite BCB objectives.
3. **QG prompt/output:** Ask QG to retain the nine reusable questions, draft/revise only the approved three slots, attach each candidate to exact selected objective/evidence-plan IDs, and cite the exact BCB. QG may not invent a dependency, new objective, eligibility boundary, branch, or completion policy. Keep owner review and deterministic validation after generation.
4. **Quantity validation:** Count unique question IDs in the successor release: 12 total, maximum 15. A version change to an existing question does not add another distinct slot; version history remains immutable.

## Adaptive Routing Design, evidence catalogue and validation

### Routing prompt and validator

The current whole-pool AR prompt is intentionally conservative: independent questions must remain independent; the active executable subset accepts only `ALL` conditions, exact option facts and `ADMIT`; it refuses model-invented group exits and evidence-sufficiency termination. Keep those safeguards. For this successor, the plan supplies one simple, owner-reviewed `YES` dependency. AR may propose only that predeclared relation; validation must reject any extra or altered condition. No arbitrary `WITHHOLD`, OR/ANY expansion, low-interest gate, or model-authored terminal is needed.

### Evidence catalogue

Prepare the successor catalogue in the existing EGD-CS workflow with exact objective bindings, for example:

- O01–O06 and AO03: retain their existing mandatory measurements and mappings.
- AO01 alternative existence: mandatory for everyone through Q12.
- AO01 alternative source: mandatory when Q12=`Yes`; inapplicable when Q12=`No`.
- AO01 concept-vs-alternative comparison: mandatory when Q12=`Yes`; inapplicable when Q12=`No`.

For `Q12=Cannot judge`, refusal, missing answer or unresolved revision, the two conditional obligations remain unresolved; they are not `INAPPLICABLE`. Recompute branch applicability and objective coverage from effective answers after edits.

## Minimum CP14 objective-coverage correction required

This successor needs only the following narrow guard before catalogue adoption/publication and evidence-sufficient completion:

1. Bind the exact selected objective IDs in the successor manifest to an owner-reviewed set of evidence obligations.
2. Require every selected objective to have at least one mandatory evidence obligation; reject missing objective mappings and reject any catalogue that makes the only required evidence for an objective optional.
3. For conditional obligations, bind an explicit reviewed applicability predicate and the evidence question/version. A false predicate may yield `INAPPLICABLE` only when established by a valid substantive answer; absent/refused/unknown answers remain unresolved.
4. At policy adoption, release validation and runtime completion, verify that every selected objective is either sufficiently covered or explicitly inapplicable under its approved population definition. Re-evaluate from effective answer revisions, not historical answered events.
5. Permit `EARLY_COMPLETE` only after that check passes and the existing adopted evidence-completion terminal is bound to the same manifest/catalogue. Keep screen-out authority separately tied to real approved qualification evidence.

This is the **minimum objective-to-mandatory-evidence coverage guard** for the proposed successor. It does not require implementing the full deferred CP14 package: general AND/OR evidence alternatives, alternative evidence collection, expanded refusal/partial-submission policy, global objective analytics, or scope/receipt semantic corrections can remain deferred. This report does not activate even the minimum guard; separate implementation approval is required because CP14 was deferred by owner.

## EGD-CS termination policy

Reuse the existing deterministic EGD-CS engine and versioned terminal policies. The current Kota policy has all 11 existing evidence requirements mandatory and unconditional, `allow_supplementary_omission=false`, and no `evidence_completion_policy_id`, so it cannot currently early-complete. The successor must adopt a separate immutable policy version:

- `NORMAL_COMPLETE`: all applicable mandatory objective obligations resolved and no eligible questions remain.
- `EARLY_COMPLETE`: only the approved `Q12=No` path, after objective coverage validation confirms all other selected objectives are sufficient and the two AO01 comparator obligations are genuinely inapplicable.
- `EVIDENCE_INSUFFICIENT`/hold: any applicable required evidence is missing, refused, uncertain, stale or invalid.
- No questionnaire `SCREEN_OUT` in this successor. The existing office-worker item is a segment classifier. A future screen-out needs a separately approved population and verification basis, not a preference or segment proxy.

## Coordination with the approved context-aware Explanation Engine work

A context-aware adapter already exists in the shared working tree at `backend/src/sitewise/project1/explanation_context.py`. It builds a version-bound business/objective/question/expectation/EE-01 context and a deterministic expectation comparison. It is currently an untracked working-tree file; preserve it. Inspection did not find it wired into the normal `ee01_explanation_service.py` report explanation path. The existing report path still prepares its technical explanation packet separately. Do not create a competing context builder or replace the current adapter.

Integrate the successor with that adapter by supplying the same successor manifest and catalogue bindings, including:

- exact selected objective, construct, question version and confirmed expected code(s);
- Q12 predicate, AO01 applicability state, presentation/exposure state and the conditional denominator;
- exact EE-01 snapshot and response states, keeping not-shown/inapplicable separate from refusal/nonresponse;
- successor BCB, release, catalogue and routing-policy digests in the explanation context hash.

A non-alternative respondent’s Q7 must produce `NOT_COMPARABLE_NOT_SHOWN`/inapplicable context, not an expectation failure or negative response. New Q7/Q8/Q12 versions require fresh exact-version owner expectations; never copy the old Q7 expected code after removing it from the new options. EE-01 remains the sole numeric source. Use the already approved context-aware implementation for both synthetic/demo and eligible report paths; preserve existing synthetic labels/admission holds. No explanation model call is part of this proposal.

## Revised proposed execution budget (not authorized)

The 31-dispatch office-lunch plan is superseded for the recommended existing-BCB successor:

- One coordinated QG whole-pool plan/candidate package covering the 12-question pool, with no more than two recovery rounds: **maximum 3 QG dispatches total**.
- One whole-pool Adaptive Routing Design proposal after the candidate pool is reviewed: **1 AR dispatch**.
- Proposed pre-explanation maximum: **4 provider dispatches**. The other nine questions are reused; only Q12 and new versions of the two AO01 items are candidate work. If those items are owner-authored without cloud assistance, QG usage could be lower; do not dispatch merely to consume a ceiling.
- Explanation context assembly and deterministic EE-01 comparison: **0 provider dispatches**. Any later LLM narrative generation needs its own exact preview/authority if the approved Explanation Engine scope does not already cover it.
- No monetary estimate is supplied; confirm provider/model/rates/output limits in a new preview.
- The historic QG allowance is 43/45 and remains bound to the existing revision-14 campaign/context. Its remaining two dispatches cannot authorize this successor.

This budget is a planning ceiling only. No consent or execution authority is created by this report, and no provider call was made.

## Status and next decision boundary

- Existing confirmed BCB is the recommended context; weekday office-lunch alternative is superseded as the preferred proposal.
- Revision 14 and the completed owner session are unchanged.
- Successor: 12 distinct questions, nine exact-version reuses, two AO01 successor versions, one applicability screener; eight selected objectives retained.
- Conditional AO01 path is scientifically plausible, subject to owner review of wording, option domains, applicability, and the narrow CP14 guard.
- Screen-out is not supported by the current BCB.
- The approved context-aware Explanation Engine adapter is present but report integration is not verified; reuse and complete that integration without duplicating it.
- Proposed maximum: four QG/AR dispatches before any explanation call; not authorized or executed.
- Checkpoint remains `PROPOSAL_UNDER_REVIEW`; owner acceptance is `PENDING`.


## Owner preservation review — compatibility matrix and final decision — 2026-12-06

This section supersedes the prior 12-question successor recommendation as an implementation decision. It follows the owner’s minimum-change policy. Revision 14 and session `36ad314b-aeab-4b3b-b7e7-ae4764da49dc` remain unchanged.

| Proposed functionality | Existing support and source locations | Already implemented? | Configuration needed | Source change / impact | Classification and disposition |
|---|---|---|---|---|---|
| Detect usual-alternative status from the current AO01 exploration question | Its options distinguish `EXISTING_CAFE`, `OTHER_EXISTING_FNB_OUTLET`, and `NO_USUAL_ALTERNATIVE`; readback and catalogue bind them to the current question version. | **Yes, as a measurement.** The answer distinguishes no alternative from either of two alternatives. | None for revision 14. | None. | **A — retain as currently published.** |
| Gate the AO01 comparison only when either positive alternative code was selected | `routing_design_prompt.py::pool_instruction` v2 narrows executable proposals to `ALL` + one `ADMIT` effect + `IS_TRUE` on exact option facts. `routing_design_contract.py::pool_compiler_defects` and `routing_design_engine.py::compile_confirmed_pool_design` enforce one disposition per target and reject multiple positive codes for the same single-choice source as contradictory. A conjunction of the two positive codes can never be true. | **No, not for the current answer codes through the active pool contract.** Generic historical contract operators do not change the executable pool subset. | None can safely express “either positive code” using current active rules. | Supporting OR/ANY or a verified derived `HAS_ALTERNATIVE` fact would be a contract/input/runtime expansion. | **D — future improvement. Do not implement.** |
| Use a new yes/no applicability gate, then conditionally show the two AO01 items | Existing AR pool can admit a question on one exact `YES` option fact. `routing_design_engine.py::TransitionQuestion` and `EvidenceRequirement` support `EQ`/`CONTAINS` applicability; `_execute_ready_set` distinguishes false (inapplicable) from unresolved. | **Mechanics: yes.** A single-answer prerequisite fits current contracts. The revised instrument/policy has not been adopted. | Would add one gate question, successor versions of the two AO01 items (remove unreachable no-alternative options), and a new conditional AO01 evidence catalogue. Total would be 12 distinct question IDs. | No routing-engine redesign, but new question/version/policy authoring and immutable release work. The existing objective-coverage guard is still absent. | **B mechanically, but blocked. Do not adopt.** |
| Mark conditional AO01 evidence mandatory for “Yes” and inapplicable for “No” | `EvidenceRequirement.applicability` and question applicability in `routing_design_engine.py` support conditions; policy compiler checks mappings and approval references. | **Partly.** Per-question condition mechanics exist, but objective-level completeness is not checked. | New successor catalogue rows and manifest bindings. | Depends on the deferred selected-objective-to-required-evidence validation described below. | **B mechanics; adoption blocked by deferred CP14.** |
| Validate every selected objective has mandatory evidence, including conditional populations | Current `ReadySetPolicy` validates requirement/question mappings, but does not receive or enforce the authoritative selected-objective set against the catalogue. The prior audits identify this exact coverage gap. | **No.** | None can fix the missing invariant through configuration alone. | Minimum CP14 source correction: bind selected objectives to reviewed requirements; validate mandatory coverage at adoption/publication and recompute from effective answers after revisions. | **D — deferred by owner. This makes Option B unavailable under the stop rule.** |
| Evidence-sufficient early completion | `ReadySetPolicy` carries `evidence_completion_policy_id` and `allow_supplementary_omission`; `validate_terminal_policies` and `_execute_ready_set` support an adopted `EARLY_COMPLETE` terminal after mandatory evidence is resolved. | **Engine support exists; current revision-14 configuration does not use it.** Current policy has no completion policy and disallows supplementary omission. | Successor policy would need a new bound terminal and exact gate condition. | No new engine needed, but it is not scientifically safe until the objective-coverage guard proves all applicable selected objectives complete. | **B runtime configuration, blocked by deferred CP14. Do not adopt.** |
| Screen-out based on office-worker status | Terminal-policy validation requires qualification-role evidence, but the current O06 item is a self-reported segment classifier and the BCB does not establish a verified individual eligibility/catchment rule. | **A screen-out terminal exists, but this is not a justified eligibility basis.** | No valid eligibility configuration established by the current BCB. | Do not promote the segment classifier to eligibility. A valid target-frame definition would need a separate owner decision. | **Not proposed. Keep segment reporting only.** |
| Coordinated whole-pool QG measurement planning | Actual generation used `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2` with `maximum_questions=1` in the per-objective/purpose flow. QG-V7 has prerequisite-capable candidate drafting, but does not issue final routing/termination authority. | **Not in the executed revision-14 path.** | Not needed to retain revision 14 or to explain why AO01 is independent/unresolved. | Whole-pool planner/coordinated generation remains future work under the new owner directive; do not add a subsystem. | **D — defer.** |
| Context-aware Explanation Engine | Shared `backend/src/sitewise/project1/explanation_context.py` adapter builds business/objective/question/expectation/EE-01 comparisons. Standard `ee01_explanation_service.py` integration remains unverified. | **Adapter present; normal report integration not verified.** | Use the existing adapter and approved component-level report changes. | Separate approved CP16 work; no dependency on changing revision 14’s adaptive policy. | **Continue as separately approved CP16 work; do not duplicate the adapter.** |

### Minimum CP14 distinction

The minimum gap relevant to AO01 is not the entire deferred nonresponse/partial-submission proposal. It is the narrow invariant that the exact selected objectives in a release are bound to mandatory evidence obligations; conditional obligations carry reviewed applicability; a substantive false predicate yields `INAPPLICABLE`, while missing/refused/uncertain remains unresolved; and policy adoption, publication and early completion reject any selected objective with neither sufficient evidence nor explicit approved inapplicability. Effective answers must be recomputed after answer revisions.

The owner has deferred this invariant. Because the proposed AO01 early-completion claim relies on proving objective-level completeness, the invariant cannot be replaced by a manually prepared catalogue or a UI label. The successor may not be adopted merely to demonstrate a branch. Broader CP14 work (AND/OR obligation logic, alternative evidence, expanded refusal/partial submission and receipt/scope corrections) remains deferred as well.

### Final recommendation

**OPTION A — Retain revision 14 and the existing technical demonstration.** The current AO01 responses already collect alternative type and concept comparison for every respondent, including the valid `NO_USUAL_ALTERNATIVE` category. The active contracts cannot condition the comparison on either of two positive response codes without an OR/derived-fact expansion; a simple new yes/no gate fits the mechanics, but the resulting conditional objective coverage and early completion require the explicitly deferred CP14 guard. Under the owner’s stop condition, do not create a successor release.

Use the existing persisted six-question technical demonstration for conditional branching, skipping, screen-out and early/normal completion, with its verified provenance labels. Use revision 14 to demonstrate the business objectives, normal respondent participation, EE-01 and report. Do not claim that revision 14 demonstrates branches or early completion.

No adaptive source, BCB, question, policy, release, session, database row or cloud authority was modified in this review. CP14 remains inactive; owner acceptance remains pending.
## Final implementation reconciliation — 2026-12-06

### Adaptive successor decision

**OPTION A is final for this checkpoint:** retain revision 14 and the persisted six-question technical demonstration. The current AO01 question captures NO_USUAL_ALTERNATIVE, but the active pool router cannot express either of the two positive alternative codes as an OR condition. A new yes/no gate fits existing route mechanics, yet declaring AO01 evidence inapplicable and allowing early completion safely depends on the deferred selected-objective-to-mandatory-evidence guard. CP14 remains DEFERRED_BY_OWNER; no successor is adopted or published. Revision 14, its release and human session 36ad314b-aeab-4b3b-b7e7-ae4764da49dc remain unchanged.

| Capability | Finding | Classification | Status |
|---|---|---|---|
| Existing AO01 alternative classification | Current response options distinguish existing café, other F&B outlet and no usual alternative. | A — existing measurement | Keep revision 14 unchanged. |
| Conditional AO01 comparison using the two positive codes | Active routing accepts one exact response-code fact per target disposition; it cannot express the required OR. | D — contract/runtime expansion | Defer. |
| New yes/no gate plus conditional AO01 evidence | Existing exact-code admission and EQ applicability mechanics can express the branch. Objective completeness cannot be guaranteed at adoption or early completion today. | B — configuration dependent on deferred CP14 | Do not adopt. |
| Screen-out from office-worker segment | Current item is self-reported segment classification, not verified eligibility. | Unsupported configuration | Do not screen out. |
| AO01 early completion | EGD-CS has terminal mechanics; objective-level mandatory evidence coverage is not bound to selected objectives. | B — configuration blocked by deferred CP14 | Do not configure. |
| Context-aware Explanation Engine in development report preview | Existing adapter supplies exact BCB, objective, question, expectation, release and EE-01 context to the synthetic-preview report path. Jaspr renders only after binding and numerical checks pass. | Separately authorized CP16 integration | Source integrated and offline verified; runtime deployment not verified. |

### Explanation Engine integration status

The existing explanation_context.py adapter is reused; no duplicate context builder or measurement engine was added. The existing /question-charts path obtains the authoritative current owner expectation only when its question hash matches, binds the persisted BCB and release manifest, and calls the adapter only for the governed synthetic preview. The adapter makes a deterministic comparison from EE-01 values; it does not execute an LLM, write an explanation result, admit a report finding, or use the human development-pretest response as customer evidence. The existing Jaspr question-chart model and report view render the expectation comparison and structured synthetic explanation only when the assessment, release, question/version, campaign, snapshot, EE-01 context and option counts match. The panel labels the output synthetic, offline, unadmitted and non-reportable. Existing historical explanations and reports are preserved.

Verification performed against the current working tree:

- dart test test/question_chart_explanation_binding_test.dart — 21 passed, including exact binding, stale-release rejection, EE-01 count/percentage mismatch rejection, and synthetic provenance rendering.
- dart test test/explanation_report_section_test.dart — 17 passed, preserving existing withheld/admission and report-section controls.
- python -m py_compile backend/src/sitewise/project1/explanation_context.py backend/src/sitewise/api/v1/customer_questionnaire.py — passed.
- No cloud request, explanation generation, database write, release/session mutation, report admission, or service reload was performed.

Remaining CP16 limitations: modified source has not been deployed/reloaded, authenticated browser rendering of the new panel was not verified in this execution, and no customer-admissible report narrative is claimed. Existing synthetic and human-pretest evidence remains non-customer evidence. Owner review/acceptance is pending.

### Question quantity and execution budget

Revision 14 remains the published 11-question business instrument, below the 15-question limit. The six-question persisted technical instrument remains a separate adaptive-mechanics demonstration; it is not added to or substituted for revision 14. Option A adds zero questions. No QG or Adaptive Routing provider call was made, and no part of the historical QG authority is transferred to a successor.

## Final frozen-architecture completion review — 6 December 2026

Owner approves Option A: retain revision 14 and separate six-question technical demonstration. No successor, new questions or provider calls. Final evidence/report: FINAL_FYP_SYSTEM_ACCEPTANCE_REPORT.md. Backend safely reloaded after no-active-transaction check; restricted report connection defect and exact instrument-text numeric validation corrected. Operator readback returns all 11 context panels; original chart values/historical explanation payloads unchanged. Original submitted owner session now displays COMPLETED and its receipt remains valid. Progress evaluator reports all five stages complete. Tests: 78 backend and 55 Jaspr PASS.

Review required: actual Chrome new-panel/Stage 5 display (tool runtime initialization blocked); concurrent-writer deadlock remains a high-severity open defect; nested scope labels remain historical semantic limitation; source snapshot review and final owner acceptance PENDING. Synthetic/offline labels and human-pretest exclusions preserved. RLS/security and CP14 remain DEFERRED_BY_OWNER. No final acceptance inferred.
