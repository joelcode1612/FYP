# Fixed-question activation and avoiding unnecessary QG

Status: INSPECTED / NO_ACTIVATION_PERFORMED. The thirteen definitions are existing wording and codebooks, not thirteen approved live questions. No repository approval flag or historical row was edited to claim otherwise.

## Existing authority mechanisms and their limits

1. cq_successor/preview_catalogue.py and its governed JSON explicitly declare PREVIEW_ONLY_NON_AUTHORITATIVE and NONE_GRANTED_BY_THIS_DOCUMENT. Population of placeholders is deterministic display, not scientific review, activation or respondent routing.
2. The separate existing project1/question_bank.py and migrations/m2/20261118_01_question_bank.sql define immutable item versions and lifecycle events. The folded APPROVED state requires scientific review and owner approval by different actors. Snapshot completeness and equivalence receipts are separate checks. This bank is lab-scoped, and the current Direct-QG V2 path intentionally uses bank=None; it is not already a working preview-activation bridge.
3. Assessment question review, selection and confirmation are separate. A reusable version still needs an exact assessment/confirmation/BCB binding and measurement applicability. Registry overlap hints alone are not equivalence authority.
4. Production release/fielding/measurement authority is another contract. A FIELDING event cannot retrospectively approve question wording, and question approval cannot authorize fielding. This task authorizes neither.

## Integration blocker — approval alone would not activate these items

confirmed_question_pool.build does not silently append preview items to its accepted V7 questions. build_confirmed_pool_context requires confirmed v7_question bodies. dynamic_cq_release.build further requires execution_mode=LIVE, and verify requires v7: identities. Therefore an approved bank item cannot simply be relabelled LIVE or given a fake V7 generation run to enter EGD-CS.

The legitimate integration proposal is to reuse an existing immutable approved bank version, retaining its item/version ID, wording/codebook digest, review/approval receipts, assessment binding and explicit REUSED_APPROVED_FIXED provenance. Extend the existing pool/source adapter and dynamic-release validator to recognize that authority alongside LIVE generated versions; use the same TransitionDesign/EGD-CS engine. Add tests for missing approval, wrong owner/context, version drift, unsupported format and mixed canonical order. Do not create a parallel question bank or fabricate provider metadata. No such authority or integration is asserted deployed by this review.

If the current approved bank lacks an appropriate item, the existing two-actor review/versioning mechanism is a candidate path for a separately authorized reuse approval; its current lab scope cannot be upgraded to production by an application flag. Assessment applicability and exact stimulus still need review. No database seed/import or approval event is authorized here.

## Per-definition review and possible paid-request reduction

| Fixed definition | Present use | Activation/reuse prerequisite and limit |
| --- | --- | --- |
| Q01 area affiliation | Potential eligibility/context item | Review affiliation/qualification semantics, exclusivity, area stimulus and population; not automatically target-segment verification or negative-demand screen-out |
| Q02 presence frequency | Geographic/exposure context | Scientific frequency policy; not a substitute for concept interest or segment membership |
| Q03 journey origin | Hypothetical origin context | Authoritative origin construct/source and exact consent/scope; not actual journey tracking |
| Q04 existing café use | Behavioural history qualifier | Review reference period, existing-use construct and follow-up dependencies; not switching intention |
| Q05 concept visit likelihood | Possible O01/O06-related evidence | Approve concept stimulus/time horizon and actual equivalence; general concept interest and first-three-month visit likelihood are not automatically identical |
| Q06 product-category interest | Possible O02-related evidence | Validate confirmed menu/options and construct. Multi-category interest is not necessarily most-preferred product choice |
| Q07 exact-offer acceptance | O03 validation candidate | Exact price/product/quantity/fulfilment/charges must exist. Revision 14 lacks exact-offer validation readiness; cannot activate by substitution or replace O03 exploration with it |
| Q08 past occasions | Existing-use follow-up | Approve source and Q04 applicability; not a direct substitute for current concept preference |
| Q09 hypothetical occasions | Planned-occasion context | Review neutral alternatives, source and applicability; no inferred actual purchases |
| Q10 feature importance | Possible O05-related evidence | Approved feature bank, feature versions, matrix/item representation and G06 policy are missing prerequisites |
| Q11 service format | Possible O04-related evidence | Confirm allowed service formats and current owner scope; do not present formats the business has not declared |
| Q12 travel mode | Accessibility context/support | Approve transport construct/codebook and denominator; travel mode alone is not perceived access difficulty or specific barriers |
| Q13 expected price | Optional reference-price context | Defined item and price-band authority; expectation is not exact-offer acceptability or willingness to pay |

All thirteen currently have no activation authority. The review preserves their explicit BLOCKED_MEASUREMENT/BLOCKED_SOURCE/BLOCKED_OWNER/scientific/G06 states. Several have useful possible roles; none is proven an approved substitute merely by sharing an objective label.

## Recommendation and generation savings

Review reusable items before paying. Generate only uncovered, distinct measurement intents after an approved equivalence/applicability matrix exists. Each legitimately reused planned item can remove one initial provider request and up to two recovery slots, followed by a freshly reviewed consent hash. Do not count thirteen free reusable items or thirteen avoided requests today: verified immediate savings are **0**, because authority and pool integration are missing. Avoid replacing adequate reviewed fixed questions with paid paraphrases.

AO01/AO03 direct constructs are not supplied by the fixed-bank overlap list. AO01 needs comparative choice, with alternative identification as supporting evidence; AO03 needs perceived accessibility and, if barriers are required, an explicit barrier item. Q04/Q12 cannot be promoted to those direct outcomes. O06 same-session segment/interest linkage needs actual membership and interest evidence; geography alone does not prove it.

The revised generation proposal therefore lists uncovered intents and marks fixed reuse unresolved. Final quantities must be recomputed after fixed-version approval/integration, not frozen prematurely. Any new approval, import, grant, migration or fielding step remains separately controlled.
