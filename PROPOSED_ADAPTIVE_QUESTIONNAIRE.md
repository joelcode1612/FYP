# Proposed Adaptive Questionnaire — Review Draft

**Bound context:** MD-01755, BCB `e734416b-728f-565b-a487-4012a1303bfc`, confirmed revision 14.  
**Status:** Design only. No new questions generated, confirmed, released or fielded.  
**Maximum:** 15 distinct confirmed questions. Current frozen release has 11; this draft has 11 reused versions, one proposed O05 follow-up, and one O03 validation slot that is blocked until an exact offer is supplied (13 total once complete).

## Reuse and immutability

The 11 reused rows are marked with their current immutable revision-14 question ID/version; they reuse the exact stems, options, response-code meanings and owner expectations in [ACTUAL_PUBLISHED_QUESTIONNAIRE.md](backend/reports/cp_report05_20261205/ACTUAL_PUBLISHED_QUESTIONNAIRE.md). Proposed Q08 (O03) and Q12 (O05) are new-version slots, not existing items. Do not edit the reused versions. The revision-14 release `889cb1ae-4628-5365-b968-6db9aa35f96d` remains frozen. A successor release would use new immutable question versions only for newly reviewed items and would retain revision 14's BCB/confirmation binding if the current selection mechanism verifies that path.

| Order | ID / current version | Objective and construct | Existing exact stem (see linked source for exact options) | Routing |
|---|---|---|---|---|
| Q01 | `v7:f32d2f67-...` / `d6c957f1...` | O06 exploration; self-reported office-work grouping, not qualification | “Which option best describes your current work situation? Select one. This question is about you only, not about the proposed café.” | Always ask; never screen out on this answer |
| Q02 | `v7:78d3c3fc-...` / `9256eaa6...` | O01 validation; base-concept interest | “Thinking about the planned café in Kota Damansara offering takeaway and delivery of other beverages, cakes and desserts, bread and pastries, and snacks, how interested would you be in this café concept? Select one.” | Always ask |
| Q03 | `v7:4849fd63-...` / `f90c9e18...` | O02 validation; most-preferred broad product category | “At the proposed café, which one of these product categories would you most prefer for a social visit? Select one.” | Always ask |
| Q04 | `v7:0ff44e7c-...` / `aff59347...` | O04 validation; stated takeaway/delivery preference | “For a social visit to the proposed café, which of these service modes would you mainly choose? Select one.” | Always ask; no invented service branch |
| Q05 | `v7:70352098-...` / `bf4d37e5...` | O05 validation; importance of the combined confirmed feature | “If you visited the proposed café for a social visit, how important would it be that you can order in advance and collect quickly?” | Always ask; drives only Q12's proposed optional detail |
| Q06 | `v7:86ff52ce-...` / `54c772cd...` | O06 validation; interest in enhanced concept | “How interested would you be in a proposed café offering takeaway and delivery of other beverages, cakes and desserts, bread and pastries, and snacks, with advance ordering and quick collection, in Kota Damansara?” | Always ask; analyze with Q01 only as same-session self-reported segmentation |
| Q07 | `v7:b6a9e66b-...` / `fd2a4ca2...` | O03 exploration; price/charge information needed, not price acceptance | “Before you judge whether the proposed café offers good value, which price or mandatory-charge information would you need to see? Select all that apply.” | Always ask; retain as exploratory only |
| Q08 | New version required; **blocked** | O03 validation; acceptability of an exact named offer | Draft structure only: “For [named item and portion] at RM[exact price], with [exact mandatory-charge/tax/fee terms] for [specified confirmed service], how acceptable is that offer to you?” | Do not generate/confirm/release until owner provides the exact offer and expected answer; placeholders are not respondent wording |
| Q09 | `v7:b8d27cd5-...` / `c15b7c03...` | AO01 exploration; usual alternative for a social visit | “For a social visit, which of the following would you normally use as your main alternative, if any? Select one.” | `NO_USUAL_ALTERNATIVE` routes Q10 out as not applicable; a non-substantive answer leaves applicability unresolved |
| Q10 | `v7:fff75dd7-...` / `267482e0...` | AO01 validation; stated choice versus own usual alternative | “For a social visit, would you choose the proposed café described here or your usual alternative for that occasion? Select one.” | Ask only if Q09 identified an existing alternative; never interpret Q09 refusal as no alternative |
| Q11 | `v7:912aed5c-...` / `97c72902...` | AO03 validation; perceived ease of reaching The Strand | “How easy or difficult would it be for you to reach the proposed café at Kota Damansara The Strand for a social visit? Select one.” | Always ask; independent of Q04 service preference |
| Q12 | New version required; proposed O05 exploration | Supplemental decomposition of the two confirmed feature components | “Of the two features already described—advance ordering and quick collection—which part, if either, would matter more to you for a social visit?” Options: `ADVANCE_ORDERING` (Advance ordering); `QUICK_COLLECTION` (Quick collection); `BOTH_EQUALLY` (Both equally); `NEITHER` (Neither); `CANNOT_JUDGE` (Cannot judge); `PREFER_NOT_TO_ANSWER` (Prefer not to answer). | Proposed follow-up only after Q05=`VERY_IMPORTANT` or `EXTREMELY_IMPORTANT`; cutoff requires review. It is not a new permanent objective and has no fabricated owner expectation. |
| Q13 | `v7:b2a78522-...` / `de4a94f1...` | AO03 exploration; perceived travel barriers | “Thinking about travelling to the proposed café at Kota Damansara The Strand, which of the following, if any, might discourage you from visiting? Select all that apply.” | Always ask. Barrier perceptions are not verified conditions. |

Question IDs are shortened above for readability; the exact full IDs, hashes, wording, options, expected responses and semantics live in the linked frozen source. Before any review/confirmation, expand and verify each complete ID/version against the live confirmed pool. No text change to Q01–Q07, Q09–Q11 or Q13 is proposed.

## Existing response options and saved hypotheses

The exact response options for each reused item are the option lists under each matching section in `ACTUAL_PUBLISHED_QUESTIONNAIRE.md`. Preserve its substantive/non-substantive distinctions, including `NO_PREFERENCE` versus `NONE_OF_THESE`, `EITHER_EQUALLY`, the ordinal polarity of the interest/importance/accessibility scales, and exclusive multi-select codes such as `ALL_LISTED`, `NONE_NEEDED` and barrier `NONE`.

Retain the entrepreneur's existing saved expectations exactly: O01 `NOT_AT_ALL_INTERESTED`; O02 `SNACKS`; O03 exploration `MANDATORY_CHARGES`; O04 `EITHER_EQUALLY`; O05 `NOT_AT_ALL_IMPORTANT`; O06 exploration `NOT_OFFICE_WORKER` and validation `VERY_UNINTERESTED`; AO01 exploration `EXISTING_CAFE` and validation `NO_USUAL_ALTERNATIVE`; AO03 exploration `PARKING` and validation `VERY_DIFFICULT`. These are hypotheses, not answer targets. Q08 requires a new owner expectation only after an exact offer exists. Q12 has no owner expectation and must not receive one by inference.

## EGD-CS routing and completion proposal

| Condition | Effect | Evidence meaning |
|---|---|---|
| Q09=`NO_USUAL_ALTERNATIVE` | Q10 not shown; record a version-bound not-applicable route for Q10/AO01 comparison | No usual alternative to compare; not zero interest or refusal |
| Q09 is an existing outlet | Q10 becomes applicable and mandatory for AO01 comparison | Compare only with the respondent's own stated alternative |
| Q09 non-substantive/refused | Do not route Q10 as resolved/N/A; leave AO01 applicability/evidence unresolved under existing policy | No refusal-to-negative conversion; CP14 changes remain inactive |
| Q05=`VERY_IMPORTANT` or `EXTREMELY_IMPORTANT` | Q12 becomes applicable as a supplemental follow-up | Proposed cutoff to be reviewed; Q05 itself remains the mandatory O05 measure |
| Q05=`NOT_AT_ALL_IMPORTANT`, `SLIGHTLY_IMPORTANT` or `MODERATELY_IMPORTANT` | Q12 routed out under the proposed cutoff | Q05 response remains the evidence; no O05 obligation is dropped |
| Q05 non-substantive/refused | No Q12 inference; Q05 remains unresolved | Do not classify missing evidence as low importance |
| All mandatory, applicable O01–O06/AO01/AO03 evidence resolved; no applicable supplemental item remains | Existing EGD-CS may return evidence-sufficient early completion | Only after Q08 exists and is answered; complete every applicable obligation first |
| All mandatory evidence plus each applicable routed item answered | Normal completion | No inference of sample validity, business viability, or customer demand |

Do not configure a respondent qualification screen-out in this successor yet. O06's office-worker item is a grouping measure, and no independent sampling restriction has been justified. Do not branch AO03 based on O04; perceived barriers remain useful for either confirmed service mode. Do not branch service preference into unconfirmed order methods.

## Pre-publication gate

The proposed set is **not publishable now**. Q08/O03 validation is absent; Q12 wording/cutoff is unreviewed; AO01 conditional evidence and AO03 measurement catalogue must be reviewed against the exact new versions; the exact whole-pool Adaptive Routing disposition, EGD-CS catalogue/policy and owner adoption are not prepared for this successor. The current release and its human pretest are preserved. No cloud request or new respondent session is part of this draft.
