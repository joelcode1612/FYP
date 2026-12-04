# EGD-CS evidence completeness — actual revision-51 release

## Verified causes

All 60 terminal states: {'EVIDENCE_INSUFFICIENT': 60}. Confirmed BCB revision 51; exact-offer missing fields from Offer.missing(): ['product', 'portion', 'price', 'service', 'charges'].

Mandatory unavailable original obligations are retained for O03 exact-offer acceptability and O05 independent feature importance. There are no questions mapped to these two obligations. This is a structural research gap, not a provider or submission failure.

Six bounded collection questions are mandatory and all were delivered. The engine correctly allows synthetic incomplete submission while preserving unresolved research evidence.

Supplementary requirements remain mandatory=false. Their questions are EVIDENCE_ONLY; each distinct unresolved item still has declared collection usefulness. Supplementary omission and early sufficiency are disabled in the adopted policy; no implicit burden limit exists.

Actual rule: eligible mandatory evidence first, then stable canonical question ID. No conditional dependencies, screen-out, group exit or burden budget is adopted.

## Why all received 23

Every question has its own evidence target except the approved O02 alternative pair. Stable-ID order chooses e0e50f4d before ea1f7d26. Substantive answers resolve their shared target; no-preference and empty decline leave it unresolved but prohibit another attempt under the approved no-repeat rule. Therefore the omitted question is the same while omission reasons differ. Negative substantive answers are valid evidence, not screen-out.

## Permanent objective evidence

|Objective|Questions|Structural gap|
|---|---:|---|
|O01|7|No unavailable policy requirement; non-substantive responses can leave item evidence unresolved.|
|O02|5|Approved alternative target remains unresolved for no-preference/empty decline; no forced repeat. Question-version EE-01 values remain separate.|
|O03|0|Exact product, portion, price, service and charge stimulus must be complete before exact-offer measurement. See current Offer.missing() above; a spending band is not exact price.|
|O04|3|Confirmed takeaway/delivery preference questions; no manufactured dine-in dependency.|
|O05|2|Relative feature preference/hypothetical appeal does not independently measure feature importance.|
|O06|7|Classification and interest items exist; per-item evidence does not by itself establish valid segment comparisons or population sufficiency.|

The current frozen release has no additional-objective questions or adopted additional evidence obligations. Current Stage 3 AO03 approval must not retroactively change this historical release. Additional-objective execution remains deferred by owner.

## Minimum governed corrections (not applied)

O03: owner supplies only genuinely missing exact-offer fields, then normal confirmed BCB/revision and targeted exact-offer question generation/review are required. No values are invented here.

O05: a separately approved feature-importance specification and question(s) for advance ordering and quick collection are needed; do not reinterpret the existing forced preference item as importance.

Both need a future versioned release. Preserve this historical release, 60 receipts and 24 EE-01 snapshots. No paid generation is authorized.

Do not change EVIDENCE_INSUFFICIENT to NORMAL_COMPLETE merely to demonstrate success. NORMAL_COMPLETE in a symbolic fully specified fixture is distinct from completeness of this real release.

## Actual delivered sequence — substantive example

|Order|Question|Objective|Selected answer|State|
|---|---|---|---|
|1|v7:297484c7-426f-55bd-b37a-2dfe4fb8ff10|O01|SU|ANSWERED_SUBSTANTIVE|
|2|v7:44241339-71e4-546c-8c24-9fbd4a3c8fdf|O02|BRK_LIGHT|ANSWERED_SUBSTANTIVE|
|3|v7:632d1281-0f24-547c-a67e-44f1a82482c0|O04|TAKE|ANSWERED_SUBSTANTIVE|
|4|v7:758df7f1-4bf1-53f2-a6c0-8763d47b1162|O06|NN|ANSWERED_SUBSTANTIVE|
|5|v7:97588e61-ef1d-562d-a805-d1fe8cbe45c9|O05|NEITHER|ANSWERED_SUBSTANTIVE|
|6|v7:f0d440a7-5912-5da9-9d06-9c30b873639b|O06|NOT_STUDENT|ANSWERED_SUBSTANTIVE|
|7|v7:0f767905-a193-5735-8b98-a08188c4a0f3|O06|VI|ANSWERED_SUBSTANTIVE|
|8|v7:15bbdf1f-cf0c-5ec0-8ba2-6078bbdd0d53|O01|NONE|ANSWERED_SUBSTANTIVE|
|9|v7:24bfb5d4-7555-546c-93d0-4b5632598edf|O04|NO_PREFERENCE|ANSWERED_SUBSTANTIVE|
|10|v7:2b114100-ecc1-5695-9c96-6299921021ec|O02|NONE|ANSWERED_NON_SUBSTANTIVE|
|11|v7:2b99c938-b289-5af4-93f9-7400004f9dbf|O04|PRIORITISE_DELIVERY|ANSWERED_SUBSTANTIVE|
|12|v7:42374237-bf57-55f2-86bf-1927347928de|O06|N|ANSWERED_SUBSTANTIVE|
|13|v7:4ce6bf30-c414-562c-a23c-46ca329515f3|O06|NAND|ANSWERED_SUBSTANTIVE|
|14|v7:94d18123-0d9e-57fa-83fd-1dc6e79e7b1a|O01|VI|ANSWERED_SUBSTANTIVE|
|15|v7:994e05f0-c304-51cf-9da4-085a8ebfc50c|O02|['BREAKFAST_LIGHT']|ANSWERED_SUBSTANTIVE|
|16|v7:ac2e0b21-9bf7-5ec4-bdd7-9d4df779ceed|O06|YES_STUDENT|ANSWERED_SUBSTANTIVE|
|17|v7:b33a12a0-3727-5fd6-af75-77e669564d08|O01|SI|ANSWERED_SUBSTANTIVE|
|18|v7:b528e4c7-7a1f-5ed7-b02a-d90d6b3cdd1a|O01|BCS|ANSWERED_SUBSTANTIVE|
|19|v7:b9f0eedb-492f-5776-87c6-1a75c85482f5|O01|SU|ANSWERED_SUBSTANTIVE|
|20|v7:c880e755-6762-547e-b787-3b0bd65d9745|O05|ACTIVITY|ANSWERED_SUBSTANTIVE|
|21|v7:cc7c8927-98fd-59b3-bce2-0d03aca7e9ce|O01|TAKE|ANSWERED_SUBSTANTIVE|
|22|v7:e0e50f4d-022d-5a86-a74c-182f68641380|O02|OTHER_BEVERAGES|ANSWERED_SUBSTANTIVE|
|23|v7:fdd4b1b6-5889-57ae-a63a-1cd6f5a3f5b5|O06|WORK|ANSWERED_SUBSTANTIVE|

Full wording, options, versions, per-answer evidence, eligibility, next selections, omissions and terminal receipts are in the four COMPLETE_TRACE.json files; CSVs provide readable sequence tables.

## Mobile implementation inspection

Mounted component: fyp_mobile_app/lib/features/assessment/presentation/cq_session_page.dart → cqViewModelProvider(sessionId) → CqViewModel → ApiCustomerQuestionnaireRepository → existing CQ APIs.

CqViewModel._presentNext reads server next_slot_id and calls repository.present; it does not advance through a fixed local array. question reads the server presentation slot. answer/submit preserve request IDs and revision bindings.

Potential confirmed UI defect: previousAnsweredSlot scans manifest routing order rather than actual adaptive presentation order. This can navigate to a different previously answered question under mandatory-first/stable-ID selection. Requires minimal backend delivered-order readback and client navigation correction, not a routing-policy change.

ADB currently lists no connected device, so no fresh physical-phone acceptance screenshot is claimed. Existing 60 normal runtime traces are actual persisted server execution, not a new mobile test.

Question-based report remains deployed with 24 offline explanation fixtures, 23 distributions and explicit limitations. Objective measurement/explanation redesign is deferred.