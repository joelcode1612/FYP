# Revised 45-dispatch authorization — actual execution and delivery constraint

The owner revised the cumulative QG ceiling to 45 with 30 historical consumptions retained, acknowledged the specific AO03 timeout 1b70c4f7-22f9-4734-912f-d84e16e1ee0f, and retained the 11-slot target and architecture freeze. No subsequent unknown outcome is included automatically.

## Review performed before new dispatch

All ten persisted versions were reviewed through the existing irreversible candidate-decision workflow. REVISED_45_CANDIDATE_REVIEW.json records the exact per-version reasons. Existing O02 comparative product preference was approved and preserved. Other versions were rejected for source/projection mismatch, nonresponse classification, descending ordinal coding, incorrect O06 construct, or AO01 comparison wording stronger than the actual question. No stored question or historical receipt was rewritten.

The resulting outstanding plan contained ten existing slots, not a regeneration of the already valid O02 slot. The new acknowledgement named exactly eight old timeout authorizations: the original seven plus the newly authorized AO03 timeout. After recording in the same consent-v2 JSON store, the hold was released only for these named outputs. The cumulative ceiling travels with the exact owner/revision/confirmation/BCB acknowledgement; old 33-scope records remain historical. Preview and the same Budget use the remaining durable allowance, and the existing assessment-row transaction lock checks cumulative consumption before consent spend.

## Actual subsequent calls and outputs

1. Campaign 5342bd47-7260-41f5-82bc-d8ff90e6c27d: preview authorized at most 15 further calls for ten outstanding slots; ten calls consumed and seven candidate versions persisted. The bounded recovery round was refused because not every failed purpose had an available pre-granted slot within the truncated remaining envelope. Existing results were preserved; no extra authority was manufactured.
2. Existing O02 plus these outputs were reviewed before further calls. Three unresolved slots were O03 exploration, O05 importance and AO01 alternative identification. Fresh existing consent preview was capped at five remaining calls for those three slots. The already supported 8,000-output-token option was selected to address observed truncation; provider/model and existing 30-second timeout were unchanged. No new token-control architecture was introduced.
3. Campaign ea029042-25e1-454b-972f-416e5cb377be: three calls consumed; O03 rejected by admission schema length, O05 and AO01 locally timed out. No further automatic round ran because new unknown outcomes remain RECONCILE_FIRST. No new unknown outcome was acknowledged on the owner's behalf.

**Final consumption: 43 of 45; at most two dispatches remain.** All 30 earlier consumed dispatches remain consumed. There are 17 persisted candidate versions: six approved for development, eleven rejected. Eight historical timeout receipts are acknowledged unavailable; two new local timeout receipts remain blocking. No confirmed complete pool or released questionnaire exists.

## Actual retained valid content

REVISED_45_APPROVED_QUESTIONS.md contains exact genuine stems/options, versions and code classifications for:

- O01 concept interest — 78d3c3fc-342f-5e4c-aceb-e13b951c19ec.
- O02 product preference — 4849fd63-0072-5ab8-a7e3-1a885dbc668d (preserved from the earlier campaign).
- O04 service preference — 0ff44e7c-2182-58ff-86f6-f92ba53a1008.
- O06 concept interest — 86ff52ce-581b-563c-8362-0b6881ac7159. Internal code tokens are opaque; ascending respondent-facing labels are the reviewed meanings, and no label is inferred from a token such as NEITHER.
- O06 self-reported office-worker membership — f32d2f67-da5e-5236-84b6-5917abe58578.
- AO03 perceived ease/difficulty — 912aed5c-117f-592c-be56-23dbb064d2c5.

O06's exact versions now link through the existing linkage helper without the obsolete hardcoded OFFICE_WORKER/VISITOR fixture vocabulary. Metadata is pinned to the actual membership codebook, no imaginary BOTH/visitor group is created, membership remains self-reported and downstream evidence remains pending. REVISED_45_LINKAGE_READINESS.json records this.

## Five outstanding slots

| Slot | Exact outstanding issue |
| --- | --- |
| O03 EXPLORATION | One complete output was rejected by a false positive on a statement denying optimal-price inference. A later complete output exceeded the 500-character admission limit for denominator prose. Both actual provider outputs remain captured; neither was fabricated or silently admitted. |
| O05 VALIDATION | Original complete candidate had incompatible descending order; later attempts truncated/timed out. Current new timeout authorization 0b69ca58-9976-40f3-aae1-485d7b7d664d has no captured provider ID/body or usage. |
| AO01 EXPLORATION | Earlier version misclassified uncertainty/refusal. Latest local response envelope was incomplete, but its entire content JSON was recoverable exactly from captured bytes; provider execution independently verified. No eligible revalidation admission path exists for this failed run. |
| AO01 VALIDATION | Complete actual output available, but immutable stored denominator projection includes codes explicitly excluded in the provider specification. Existing interpretation-only correction guard refuses denominator changes. |
| AO03 EXPLORATION | Captured versions have contradictory denominator/nonresponse statements requiring an explicitly reviewed corrected version; no scientifically incompatible version approved. |

Two further provider requests cannot fill five outstanding slots if each request can produce at most one candidate. No fresh 45-call envelope, extra spend or presumed waiver is authorized or created.

## New provider evidence and holds

- O05: authorization 0b69ca58-9976-40f3-aae1-485d7b7d664d, local timeout completed at 16:27:28 Malaysia time on 5 December. Outcome/cost remain unknown.
- AO01: authorization 6085fe71-8f13-4a52-8d02-edf51b7cb29f, local timeout completed at 16:27:52. Recovered provider ID chatcmpl-ff55b268e16349b7a9da9f14d3edba7d. Documented read-only provider verification returned found=true/ok=true, matching model, measured tokens_out=5455 and timestamp 08:27:49 UTC. This proves execution, not free billing. No generation request was made to obtain this metadata.
- The captured AO01 content is a complete JSON candidate even though the outer response envelope is truncated. It was recovered with JSONDecoder.raw_decode from the exact recorded content value, not by adding delimiters, completing strings or asking an LLM. Original bytes SHA256 45543c2bc7a85e38db26b4608b570ac81d68e605ea7ebeec6edd86b71f36f806; zero fabricated bytes. Evidence: REVISED_45_CAPTURED_CONTENT_RECOVERY.json and REVISED_45_PROVIDER_METADATA.json.

Original timeout receipts remain untouched. These two new local holds are not covered by the earlier eight-output acknowledgement. In particular, the now-known-executed AO01 request is not falsely classified as failed, successful-question or uncharged.

## Minimal source corrections and verification

- Existing consent/preview/Budget inherit the authorized 45 cumulative ceiling while retaining all prior consumption; durable reservation enforces it under the existing assessment row lock. Ordinary UI requests cannot obtain an independent 45-call budget.
- Existing feedback path now also accepts the concrete prior validation findings at the start of a bounded continuation; no additional recovery loop/service was created.
- Existing negation classifier now recognizes the specific denial “No selection implies … an optimal price”; positive optimum-price claims and claims after contrast clauses still fail. The earlier rejection was a server false positive, not authorization to infer an optimal price.
- The compact denominator field had inadvertently lost the parent's maxLength=500 when it was made required. This correction introduced a wire/admission mismatch and caused a subsequent rejection. The 500-character wire limit is restored and explicitly regression-tested. No longer denominator is accepted by weakening admission.
- Existing segment-interest linkage reads the reviewed purposes and exact codebooks instead of requiring a historical fixture's codes. It does not introduce a measurement engine or infer membership.
- **39 focused tests pass**, recorded in REVISED_45_TESTS.log. Existing cumulative-cap, retained unknown-output, wrong-owner/digest, reservation, recovery-purpose and schema tests remain in use. No research/schema migration or security-policy change was made.

## Exact frozen-architecture constraint / owner decision

The existing append-only live-question revision workflow permits MEASUREMENT_INTERPRETATION only. Its database guard requires denominator/codebook metadata to remain unchanged. It cannot legitimately create a corrected denominator version or admit revalidated content from a failed/unknown run while preserving the original receipt. Rewriting old rows, claiming a failed run was VALID or weakening the guard to make a pool appear complete is not permitted and was not done.

To complete all outstanding slots within the remaining two calls, the required owner decision is an explicit, narrowly scoped exception allowing the existing **guarded append-only correction/revalidation contract** to handle already captured genuine outputs and deterministic metadata corrections. Any such extension must retain parent question/run/auth/response hashes, original wording/options and receipts, distinguish corrected metadata from provider-authored content, require fresh validation and development review, and preserve consumed authority. This is not implemented by this audit and must not become an unbounded override. The exact permitted contract must be reviewed before changing its existing guard.

Separately, the new O05 unknown outcome needs provider reconciliation or an explicitly named owner abandonment decision; no future outcomes are automatically included. An alternative based entirely on new provider generation would require a further explicit execution-limit decision (at least five slots require candidates versus two calls remaining), with no guarantee of success. No such limit increase is assumed or requested as a routine step.

## Checkpoints and owner visibility

OR-01: same PostgreSQL Final_Location_Analysis:5432 and backend :8090; loaded source supports 33/45 scoped ceilings; security unchanged, RLS acceptance deferred. OR-02: full review of ten earlier candidates, actual revised previews, six approved candidates and new provider evidence REVIEW_AVAILABLE; remaining admission/unknown-output failures CRITICAL_FAILURE. OR-03/04: full-pool design/catalogue/routing adoption remain blocked by five missing valid slots. OR-05: no final questionnaire/policy IDs, customer answering URL or actual customer questionnaire screenshots are claimed. OR-06: focused tests and exact O06 linkage verified; actual persisted respondent journeys and EE-01/explanation acceptance remain pending.

CP12 remains IN_PROGRESS; CP13–CP16 are not complete. No additional routing/EGD cloud request was spent on a partial pool that would become stale when the required slots are added. No report redesign, new objective, fixed-question architecture or additional recovery service was introduced. The functional questionnaire has not been delivered.
