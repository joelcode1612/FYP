# Independent questionnaire delivery corrections — 5 December 2026

Current owner directive: preserve duplicate-dispatch prevention; do not rerun generation; no additional provider requests until provider outcomes and execution accounting are resolved. Continue independent corrections toward an actual functional adaptive questionnaire. Public fielding and recruitment remain excluded.

## Results against the eight requested activities

| Activity | Verified result | Evidence and limit |
| --- | --- | --- |
| 1. Provider budget accounting | CORRECTED / source and durable readback verified | Each worker atomically reserves its call and output ceiling before consuming durable consent. A finally path reconciles success, timeout, provider failure, validation rejection and pre-dispatch consent refusal. Unknown usage retains the full output reservation; no failed attempt refunds a call. Existing immutable receipts reconstruct all 10 attempts instead of the historical summary's erroneous 1. Historical records were preserved. |
| 2. Concurrency/recovery | VERIFIED HERMETICALLY | Twenty concurrent contenders for two available output allowances admit exactly two reservations. Duplicate authorization IDs cannot reserve twice. Existing database consent/authorization conditional updates remain in one transaction. Recovery tests verify remaining quantity, separate round/slot identity, stop on unknown outcomes, expiry, revision changes, no progress and round/call limits. Populated live RLS/concurrent-database acceptance remains deferred. |
| 3. 4,000-token truncation | INVESTIGATED / no new request | Slots 3 and 4 returned finish_reason=length, completion_tokens=4000 each. Answer contents were 2,626 and 1,724 characters, with reasoning fields of 15,016 and 16,094 characters. The recorded completion cap was exhausted before a complete answer was available. Token allocation within those fields is not separately reported; no hidden-token count is invented. Input usage was 5,943 and 5,952 tokens. The adapter correctly rejected both responses. No automatic cap/model change, JSON repair, partial admission or paid retry was introduced. |
| 4. Missing confirmed facts | ROOT CAUSE CORRECTED / validator preserved | Slot 1 returned no used_confirmed_facts. Historical compact schema required only decision/question/justification, while the deterministic validator requires citations for DRAFT. The compact wire schema now requires the citation field and describes exact source_ref usage. Empty/unknown citations remain invalid for drafts. No citations were fabricated for the rejected historical candidate; it remains rejected. |
| 5. Thirteen fixed items | ACTUAL COVERAGE REVIEWED / quantities provisional | All 13 stems/code lists match the sealed candidate contract. Zero have current activation authority; source supplies codes without respondent-facing labels. Specific product/format/stimulus incompatibilities are recorded per item in FIXED_13_ACTUAL_COVERAGE_REVIEW.md. No item was activated, relabelled LIVE or silently inserted into the pool. |
| 6. Design/EGD/routing/assembly | READINESS VERIFIED AS BLOCKED | Revision 14/BCB remain current. Confirmed pool count 0; candidate dispositions 0; execution-policy events 0. Exact blockers: RD_CONFIRMED_POOL_EMPTY, AR_EGD_APPROVED_EVIDENCE_CATALOGUE_REQUIRED, AR_EGD_EXACT_RELEASE_EXECUTION_POLICY_ADOPTION_REQUIRED. Dynamic assembly requires actual current LIVE confirmed versions and adopted routing/catalogue bindings. It cannot legitimately manufacture an instrument from the preview bank. |
| 7. Five integrated behaviours | TESTS AND PERSISTED-CASE DRIVER PREPARED | Five new tests exercise screen-out, conditional branching, skipping, early completion and normal completion through CustomerQuestionnaireService._transition_route and the actual EGD/release interpreter. These use explicit synthetic authorities and no persisted assessment writes. adaptive_integrated_journeys.py drives the existing SyntheticExecutionService through actual granted cases, verifies exact release/hash, presentations/answers, restore/history and repeatable readback; it refuses missing behaviours, unbound releases or non-synthetic provenance. No valid live plan can be bound until actual questions/policy/run/cases exist, so it has not executed against this assessment. |
| 8. Running implementation | VERIFIED LOADED on existing :8090 | Original process lacked reload and served older code. Restarted the same configured local backend, preserving database/environment and existing security. /health now reports QG-RECONCILIATION-UNKNOWN-OUTCOME/2 with unknown_outcome_guard_loaded=true and budget_reservations_loaded=true. Protected status URL still returns 401 without authentication. Direct owner-bound service readback returns UNKNOWN / unresolved=true / 7 unknowns. Authenticated HTTP status readback is not claimed. |

## Accounting evidence

Fresh durable readback: 10 reserved authorizations, 10 consumed reservations, 10 confirmed attempted dispatches, 7 attempted calls without usage. Reported known usage across the three responses with usage: 17,836 prompt tokens, 10,559 completion tokens, 28,395 total tokens. Unknown usage is not zero. Known-or-conservatively-reserved output allowance is 38,559 tokens. These are execution facts, not a complete bill or an authorization to spend more. remaining_dispatch_authority is deliberately unavailable. Under the current owner limit, all ten attempts remain conservatively consumed; any later plan must account for them within 33 total calls and must not create a fresh 33-call envelope.

The in-memory reservation budget protects each campaign; durable authorization/consent rows and cumulative readback survive process restarts. A crash after reservation remains unresolved and cannot silently free its call. No new global billing system, migration or automatic outcome-clearance mechanism was added. Resolving the seven unknown provider outcomes still requires external provider evidence and a governed reconciliation decision.

## Additional source correction

The O06 membership instruction hardcoded “Do not replace Students with office workers or visitors.” Current revision 14 actually declares Office workers. Removed that assessment-specific instruction in favour of the currently declared segment. No business facts or historical questions changed. Because the compact response schema and O06 intent changed, any future execution needs a newly generated exact preview/consent within reconciled remaining authority; old consumed consent is not revived.

## Verification

- INDEPENDENT_CORRECTIONS_TESTS.log: **173 passed**. Runs use --noconftest for these hermetic tests; no integration database configuration or provider is used by the selected tests. This does not disable live RLS policies or claim populated database acceptance.
- INDEPENDENT_IMPLEMENTATION_AUDIT.json: fresh owner-bound read-only status, exact revision/semantic attributes, full fixed catalogue/code lists, sealed-bank correspondence, historical candidate/schema and content-free provider size/usage evidence.
- RUNNING_BACKEND_CORRECTION_PROOF.json: actual HTTP health and authentication-boundary verification from the restarted backend. Health is a loaded-code probe, not proof of scientific questionnaire adoption.
- CORE_READONLY_STATE.json: actual empty pool, no dispositions/policy and concrete assembly blockers.
- Changed-file whitespace checks pass. New regression files are explicitly visible under the repository's narrow test-file ignore exceptions.

The audit and tests requested no cloud dispatches, consents, question approvals, policy adoption, synthetic database writes or migration. Historical campaign files and security policies remain intact. Server startup resumes existing local application workers; no QG or adaptive-routing request was issued.

## Owner visibility / checkpoint transitions

| Milestone | Previous → current | Owner-visible result and next work |
| --- | --- | --- |
| OR-01 | Source-only restart uncertainty → INFORMATIONAL / loaded backend verified | Existing :8090 serves corrected code; existing database/security retained. Full RLS acceptance remains DEFERRED_BY_OWNER. |
| OR-02 | CRITICAL_FAILURE → REVIEW_AVAILABLE for corrections; cloud recovery BLOCKED | Actual 10/0/7 accounting, historical truncation and rejected candidate evidence available. Await provider records; no redispatch. |
| OR-03 | Pending → READINESS_REVIEW_AVAILABLE / actual design BLOCKED | Whole-pool/selection/compiler tests pass; no actual candidates or scientifically selected design exist. |
| OR-04 | Pending → READINESS_REVIEW_AVAILABLE / adoption BLOCKED | EGD mechanics and authority checks pass; no exact question-bound catalogue or adopted policy exists. |
| OR-05 | Pending → PENDING_ACTUAL_QUESTIONNAIRE | No generated accepted instrument, release/policy IDs, customer URL or actual customer screenshots yet. The intended app remains http://127.0.0.1:8090. |
| OR-06 | Pending → TEST_PREPARATION_REVIEW_AVAILABLE | All five service-hook behaviours pass; persisted driver prepared. Live response persistence, mobile questionnaire, measurements, EE-01 and explanations remain unverified for this assessment. |

CP11 infrastructure remains installed; CP12 remains IN_PROGRESS with 0 confirmed questions; CP13–CP16 and applicable RD-01–RD-14 prerequisites remain pending actual integrated acceptance. No checkpoint is promoted to delivery PASS by these corrections. No report UI redesign was performed.

## Path to the actual deliverable

Provider reconciliation → approve/rebind legitimate fixed reuse and distinct measurement coverage → recompute supplementary slots and remaining dispatch envelope → genuine validated QG → confirmed pool → actual design selection → exact EGD catalogue/policy adoption → persisted development questionnaire → execute granted synthetic journeys and response readback → customer application/manual verification, screenshots and downstream EE-01/explanation checks. Only the provider-dependent activities are paused; the independent work above is complete and reviewable.
