# Current adaptive participation: revision14 versus revision44

Status: FINDINGS_FOR_OWNER_REVIEW — NOT_IMPLEMENTED. 2026-12-06, Asia/Kuala_Lumpur.

No source, authority, invitation, session, release, account or database record changed for this comparison. No questionnaire generation, new adoption or cloud calls. Deferred CP14 objective/nonresponse/scope enhancement remains inactive.

## Recommendation

Use the existing revision14 release for current adaptive end-to-end verification through normal Surveys, with test account roles following its actual ownership. Add a tightly governed human development-pretest participation path using existing authority/event JSON, participant/session controls and CustomerQuestionnaireService. Do not alter the frozen release, promote its source_class or let a human acknowledge simulated nonhuman consent. Revision44 is shorter only for legacy distribution testing, not the requested current EGD-CS end-to-end acceptance.

## Verified comparison

| Area | Revision44 | Revision14 |
|---|---|---|
| Publisher | tabhello1612@gmail.com /32ef694a-69b0-4863-a77f-b9cf6c056b56 | jedthj-wm23@student.tarc.edu.my /f56fa3fa-6dde-4176-92e5-d8a460aafd01 |
| Independent test respondent | Student account | tabhello account |
| Assessment |15ad0136-6b51-4ce7-aeb8-762f7db41119|5d961aa4-a1af-4425-b21e-7c7b7cbdf60a|
| Frozen release |8597e328-988e-5b23-84c7-7df5bd8279c0|889cb1ae-4628-5365-b968-6db9aa35f96d|
| Campaign |c7e47323-fcce-4f7c-b477-53f3a33c24e9|d7d74886-3e6d-4456-84f0-7f628a708ef2|
| Questions |11|11|
| Stored source |ADOPTED|SYNTHETIC_FIXTURE|
| Current execution |Supported sequential ar-transition-test/1; no ready-set catalogue|Adopted EGD_CS_READY_SET/1; exact catalogue/policy/question bindings|
| Existing participation authority |Valid FIELDING authorization; default adapter creates CUSTOMER_DEMAND_SURVEY|No ordinary FIELDING authorization; existing run grants authorize nonhuman synthetic developer execution only|
| Normal distribution currently ready |No; designated student not invited, test provenance unresolved|No; normal authority rejects synthetic release, human pretest authority/notice and recipient enrollment absent|
| Development classification correction |Governed recipient-specific COGNITIVE_PRETEST metadata/disclosure, preserving default authority for others|Same classification/enrollment plus narrowly gated human pretest authority for existing technical release and correct human notice handling|
| EGD-CS upgrade needed |Yes for EGD acceptance: future reviewed catalogue/adoption and new immutable release; cannot retrofit old release|No; reuse frozen adopted policy|
| Relative effort |Lower for distribution-only; higher overall for requested current adaptive proof|Moderate bounded participation integration; shortest for requested current adaptive proof|

Role reversal changes the test assignment only. Both accounts are active and retain their stored entrepreneur role; credentials/identity/ownership are untouched. Actor routes support independent respondent participation without changing the account's business role.

## Exact existing restrictions and required permissions

get_cq_authority currently always returns ProductionCqAuthority. That adapter accepts ADOPTED releases only, validates a FIELDING event and notice, then constructs a PRODUCTION grant with CUSTOMER_DEMAND_SURVEY context. It cannot currently express human development-only participation. Returning a broad production grant for revision14 would weaken the existing protection and is not proposed.

The existing synthetic authority is also unsuitable for this human test: it delegates a developer to a suspended nonhuman fixture, requires a specific case/control hash and SIMULATED_NONHUMAN_NOT_INFORMED_CONSENT, and uses developer inspection rather than the normal participant route. Do not relabel a real account as nonhuman to pass it.

Revision14 requires a separately authorized, exact owner/recipient/campaign/release/hash bound human DEVELOPMENT PRETEST participation decision, limited to private local development, with revocation and expiry. It must authorize only the named account's controlled test and retain production_fielding_authorized=false. Existing nonhuman grants must remain unchanged and must not become human participation grants by inference. Reuse the existing authority port/event ledger and existing per-session controls if their constraints support this scoped variant; verify compatibility before a write. No new database table or new questionnaire engine is inherently needed.

Both paths require explicit human test disclosure and consent before answers. The published revision14 consent_text is a nonhuman simulated-consent statement and must not be shown as human informed consent. Existing consent() already accepts a separately bound authoritative notice hash. However _view currently chooses synthetic_notice automatically for every ISOLATED_TEST grant; that must distinguish an approved human development notice from a nonhuman fixture notice. The explicit human notice must be validated rather than relying on require_approved's existing nonhuman-scope early return. This is a controlled-participation integration correction, not the deferred objective-completeness enhancement.

Normal invitations must remain owner-authorized and recipient-specific. Only after valid test authority/classification exists may the existing invite/start path create the new independent session. Record human participation as COGNITIVE_PRETEST with explicit development-test provenance from its first write; do not rewrite an existing customer-demand session afterward. Enforce recipient limits on enrollment as well as execution. No unrelated broadcast or permanent hardcoded email/allowlist.

## Minimal integration work for revision14

1. Extend the existing authority resolution/decision validation with a bounded human development-pretest policy; leave default production and existing nonhuman paths held/unchanged.
2. Reuse normal participant invitation, start, present, rendered, answer, pause/resume, submit and withdrawal services. Preserve ownership and session binding checks.
3. Supply the approved human test notice through the authority context; select it in the existing session view and consent validation without mutating manifest text or hashes.
4. Carry the frozen synthetic run binding required by execute_release_transitions when using ISOLATED_TEST, while explicitly recording that this session is a HUMAN development pretest rather than a delegated nonhuman case. Do not create a fake nonhuman case/source. Verify runtime replay compatibility for these facts.
5. Keep COGNITIVE_PRETEST distinct from DEVELOPER_PREVIEW and CUSTOMER_DEMAND_SURVEY. Current EE-01 qualification expects the latter two by source lane; pretest data must remain excluded from ordinary measurement. Verify exclusion and report fingerprints rather than assuming it from a UI label.
6. Reuse existing mobile normal session host. It distinguishes nonhuman flow using syntheticRunId/synthetic_execution; do not set those nonhuman UI flags for the human test. Use a clear development-pretest label and the real test notice, while retaining ISOLATED_TEST and production-disabled safeguards.

This is a proposal, not an assertion that flipping one factory condition is sufficient. Metadata must distinguish instrument provenance from respondent provenance. A SYNTHETIC_FIXTURE release can remain a technical instrument; a human operator's real answers must not be falsely represented as generated nonhuman data.

## Dependencies and acceptance

- Owner confirms revision14 role reversal and exact bounded human test authority/disclosures; no public production fielding, measurement or report-admission expansion.
- Implement and test the small authority/notice/enrollment distinction, including foreign-account, wrong-release, expired/revoked grant and source-class rejection cases. Preserve all RLS controls.
- Confirm the tabhello account has no conflicting current campaign session; preserve all existing sessions and the paused developer demonstration.
- Run normal Surveys invite/start, human test consent, EGD execution, pause/resume, answers, final review/submission and read-after-restart. Verify exact context, policy and receipt hashes and source classifications.
- Current revision14 design has independent research items; it supports qualification screen-out, normal completion and evidence insufficiency. Its adoption must not be changed to force conditional research branches or early completion. Continue to demonstrate those through the separate already persisted six-question instrument.
- Concurrency defect remains an independent P0 blocker. Rehearse its correction in isolation and obtain the required shared-application decision; do not cite serialized cross-account testing as concurrent safety.
- Retain the existing11 EE-01 snapshots,3 AI results, frozen cutoff and report evidence; development pretest answers must not silently update customer findings. No additional AI requests.
- Owner manual acceptance remains explicit. Normal Surveys availability is NOT_READY until the above minimal pathway is implemented and verified.

## Device/account setup

Only the respondent needs Android for mobile participation. For revision14, sign the connected device87a63d4e into tabhello1612@gmail.com; use the student account in Chrome as publisher. Do not switch until readiness notification, since no invitation exists yet. The publisher does not need a second connected phone. If both sides are to be demonstrated on mobile, two devices are convenient but optional; sequential account switching also works if saved sessions remain intact. Current adb inventory shows87a63d4e only. No account switch/device interaction was performed for this comparison.

## Decision boundary

Recommend revision14 for full current-architecture participant acceptance, with the above bounded human-pretest extension; revision44 remains an optional separate legacy distribution test. No implementation until this comparison is reviewed. This does not resume the deferred CP14 objective-binding, nonresponse, partial-submission or scope/receipt enhancement proposal.
