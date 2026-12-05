# Adaptive questionnaire delivery — current execution

LATEST VERIFIED INDEPENDENT CORRECTIONS: see INDEPENDENT_CORRECTIONS_REVIEW.md. Reservation/failure accounting corrected; 10 attempts recovered in cumulative readback with incomplete usage retained; compact citation-schema mismatch corrected; O06 stale Students instruction removed. Fixed thirteen reviewed against current declaration; no automatic reuse or final supplementary quantity. 173 tests pass, including all five behaviours through the actual customer routing hook; persisted-case driver prepared but not executed without actual released questions. Same backend restarted and verified loaded through HTTP /health; no new QG requests. OR records updated; actual questionnaire remains blocked, not complete.

## Latest reconciliation — prior generation discovered

OR-02 CRITICAL_FAILURE / recovery BLOCKED: owner-run script successfully passed authentication but refused existing generation. Direct readback discovered earlier campaign 74918940-b4c5-4b67-968b-ce0f94d7b06a at 13:56–13:57 Malaysia time on 5 December. This campaign predates the current fallback script; it requested 10 slots with a different allocation, not the reviewed 11-slot plan. Ten provider attempts exist and zero questions persisted. Seven provider outcomes remain unknown, two responses ended at the 4000-token ceiling, and one candidate failed QG_CONFIRMED_FACTS_NOT_CITED. No consumed consent or failed run was reset or deleted. Count all ten attempted dispatches conservatively toward the current 33 ceiling: at most 23 remain, subject to reconciliation and exact slot authority. Do not mint another 33-call envelope.

Evidence: ADAPTIVE_GENERATION_RECONCILIATION.json captures original status and complete stored history. Provider artifacts include one complete rejected candidate, one truncated HTTP envelope, two finish_reason=length responses, and no response bodies for six other failed requests. No valid question can be recovered by merely relabelling these failures. Known usage is incomplete; no billing total is asserted.

Significant implementation correction: qg_generation_status previously marked unknown provider failures resolved merely because a terminal failure run existed. It now reports UNKNOWN / unresolved=true for the seven unknown outcomes, retains them even when later consent rows exist, and prevents campaign accounting from overwriting this status. Existing generation preflight already refuses unresolved=true. Fresh direct service readback verifies UNKNOWN, seven unknown outcomes, ten reserved attempts, zero persisted questions and automatic_retry_allowed=false. ADAPTIVE_GENERATION_STATUS_CORRECTED.json records this. Verification: 56 hermetic status/recovery tests passed with --noconftest (no database or provider access); the initial ordinary pytest invocation was refused by the repository integration-database isolation guard and made no test database changes. Running-backend reload of this source change remains unverified.

Additional defect observed, not yet corrected: the historical budget summary reports only one used provider call although ten attempts are evidenced. Failure paths skip budget.charge; provider usage is nested. The ten-attempt reconciliation is authoritative for the present stop; do not use the historical remaining-budget number to authorize retries. Concurrency reservation and failure-path accounting need correction before further execution.

The owner's console authentication is verified by reaching the generation-history guard. No new consent or cloud call was issued by that script. CP12 remains IN_PROGRESS; CP13–CP16 remain blocked by the empty pool. Next required external evidence: provider-side completion/failure/cancellation records for the seven unknown attempts, or an explicit material decision about unrecoverable outcomes through a governed reconciliation mechanism. Existing application records alone cannot prove provider non-execution. Do not ask the owner to rerun the generation script.

Owner-run follow-up: script stopped at its first origin check, before authentication, consent or dispatch. The original guard accepted only 127.0.0.1; corrected to accept HTTP loopback hostnames localhost, 127.0.0.1 and [::1] on the existing port 8090. Actual browser origin is not yet known. Failure now displays the origin and directs execution in the SiteWise page context. No retry lock was written by the reported failure. Syntax check passed; authenticated execution still pending.

Owner authorization: current conversation directive authorizes continuous development execution, existing application consent, 11 QG slots / 33 maximum dispatches, bounded subsequent routing execution, validated pool confirmation, development policy adoption and synthetic persistence. Public fielding and actual customer recruitment remain excluded. Earlier conflicting holds are historical.

## OR-01 — INFORMATIONAL / authenticated execution BLOCKED

Fresh verification in this turn:

- Existing backend health responds HTTP 200 on port 8090. The earlier terminal socket blocker is no longer reproduced.
- Existing PostgreSQL Final_Location_Analysis:5432 is reachable through existing configuration using authorized postgres login. Existing M2 adapter assumes its established p1_m2_runtime role.
- Confirmed assessment 5d961aa4-a1af-4425-b21e-7c7b7cbdf60a is revision 14, linked to marketplace assessment 25f6e217-4b00-476c-85ef-69ac2eb5c523 / MD-01755.
- Confirmation 233b6055-9713-4ba2-b39c-4103fe4a9776; BCB e734416b-728f-565b-a487-4012a1303bfc. Current BCB is compatible. Fingerprint 45995d125cbe3ee12a9db9fcf2344e254c997b68e037a39086465ac7399ee40e.
- Exact execution preview is ready with no holds: O01–O05 one slot each, O06 two, AO01 two, AO03 two; 11 slots, 33 maximum provider calls, two recovery rounds, 4000 maximum output tokens per call. Configured model deepseek-v4.1-flash-1017. O03 is EXPLORATION only.
- Unauthenticated questionnaire-history API returns HTTP 401 as expected. Authentication has not been bypassed or substituted.
- Two supported native browser-control attempts returned `Computer Use native pipe is unavailable` / missing file. Existing CDP endpoint :9222 is not listening. No browser-extension tool is exposed in this session.
- Workspace writes work. An owner-run browser script is saved at backend/tools/adaptive_delivery_browser.js. It uses the existing real sitewiseAuth bridge and existing authenticated API endpoints. It exports no credentials, verifies owner/objective/revision/BCB/allocation, persists exact consent, permits one generation request and reconciles status. Existing history or an unknown outcome blocks redispatch. JavaScript syntax check passed; live authenticated execution remains unverified.

No migrations repeated; no security policies removed; no backup created. RLS acceptance remains DEFERRED_BY_OWNER. No consent, cloud dispatch, pool confirmation, routing adoption or synthetic writes occurred in this turn.

Evidence: CORE_READONLY_STATE.json and ADAPTIVE_DELIVERY_PREFLIGHT.json. These are current read-only evidence, not live questionnaire acceptance.

## Checkpoints and next action

CP11 installed infrastructure remains verified with comprehensive RLS acceptance deferred. CP12 remains IN_PROGRESS with empty confirmed pool. CP13–CP16 and applicable RD requirements remain pending actual integrated execution. OR-02–OR-06 are not achieved. No functional questionnaire or customer screenshots exist for this assessment yet.

Affected files: the two new tools, the preview JSON, this progress record, refreshed CORE_READONLY_STATE.json and appended checkpoint/owner-review records. Existing dirty application work is preserved.

Next: restore supported browser access or execute the saved script in the signed-in application tab. Read persisted results and actual stems/options; review and confirm only valid questions, then continue design selection, EGD-CS, routing adoption, development questionnaire persistence and integrated journeys. No renewed cloud authorization is required within the current scope.
