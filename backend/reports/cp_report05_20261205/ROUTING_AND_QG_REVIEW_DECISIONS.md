# Routing, fixed reuse and revised QG budget — review package

Everything in this package is preparation. Paid execution, SQL application, role creation, grants, policy adoption, synthetic persistence, production fielding and report admission remain on HOLD.

## 1. Exact routing SQL and restricted runtime access

The complete routing SQL is backend/migrations/proposed/20261129_02_routing_design_candidates.sql, SHA256 259f1bc7a1ce27b087a8a4748ae8039d92c899481ae3177f64e207281cc664f4. CP11_ROUTING_MIGRATION_PROPOSAL.md explains full definitions, foreign keys, constraints, impact and rollback.

| Missing table | Responsibility |
| --- | --- |
| project1.routing_design_candidates | Candidate provenance, exact bindings, validation and review/adoption state |
| project1.routing_design_rules | Adopted version-bound operational rules, fingerprints and successor history |
| project1.routing_design_events | Append-only review, catalogue and execution-policy events |

The current database has neither project1 schema nor sitewise_e2e. The SQL's conditional grants/policies are skipped when that role is absent. Installing tables alone therefore does not provide restricted runtime access. No fallback to an administrator is acceptable.

The separate exact role/membership proposal is ROUTING_RUNTIME_ACCESS_PROPOSAL.sql. If separately approved, it creates the migration's intended sitewise_e2e as a restricted NOLOGIN privilege group, plus a separate restricted NOINHERIT connector (initially NOLOGIN), with only that membership. The existing routing migration can then grant its explicitly reviewed schema/table privileges to the group. Password and login activation must be private and separately controlled. Existing EE-01/explanation connectors and read-only defaults remain untouched.

Backend routing transactions need a routing-specific explicit DSN and fixed SET LOCAL ROLE sitewise_e2e, login/effective-role checks and commit/rollback reset. The authenticated API must retain its owner/current-M2 binding checks through the existing separate restricted M2 session. This targeted dependency wiring is not claimed implemented or deployed. It must not change the global application session or introduce superuser runtime access.

The existing migration's role policies use USING(true)/WITH CHECK(true); owner isolation remains an application boundary, not newly proved database row isolation. This limitation is disclosed for approval. Deferred broader RLS hardening stays deferred. Creating roles, applying the SQL and adding any grant are separate approvals; this document executes none.

## 2. Can fixed questions reduce paid generation?

Yes, approved, version-compatible reuse can avoid generation. Today there are zero proven activated substitutes. The thirteen preview definitions lack authority and the active EGD/dynamic path accepts only reviewed LIVE V7 sources. FIXED_QUESTION_ACTIVATION_AND_REUSE_REVIEW.md gives the per-item matrix and the existing scientific-review/owner-approval versioning mechanism.

Do not flip thirteen approval flags, claim lab review grants production authority, label fixed wording as model output or fabricate generation runs. Prepare an approved-bank-to-existing-pool source adapter with explicit REUSED_APPROVED_FIXED provenance, exact review receipts and assessment bindings. Extend the existing validator/adapter, not the routing engine or a parallel bank. Then reduce only genuinely equivalent uncovered intents and reissue a new exact consent manifest. Registry overlap is not sufficient equivalence proof.

Q07 remains unavailable without complete exact-offer terms. Q04 existing use is not AO01 switching choice; Q12 travel mode is not AO03 perceived-barrier measurement. Q05/Q06/Q10/Q11 need actual construct/codebook/stimulus review before replacing planned requests. Keep all original unavailable states honest.

## 3. Existing CP-QG-13B

CP13B_CURRENT_COMPATIBILITY_REVIEW.md documents the current metadata and the revised existing migration/rollback. It resolves the proposal's consent-v2 incompatibilities without adding another authority mechanism. Deployed blockers are still present because no migration is applied. Additional approval is not re-created, converted to a registry decision or copied from another assessment.

## 4. Revised generation quantities and recovery

QG_REVISED_EXECUTION_PROPOSAL.json supersedes the six-request consent offer for review. It is explicitly NOT an execution consent, and its final generation quantity remains unbound until the fixed-reuse decision and schema/cap readiness are settled.

| Objective | Proposed no-reuse quantity | Measurement role |
| --- | ---: | --- |
| O01 | 1 | Concept interest |
| O02 | 1 | Product preference |
| O03 | 1 | Price-information exploration only; exact-price validation remains held |
| O04 | 1 | Service preference |
| O05 | 1 | Experience preference |
| O06 | 2 | Declared-target self-reported membership support plus interest, linked in the same session |
| AO01 | 2 | AO01-I01 alternative identification support plus AO01-I02 comparative choice core |
| AO03 | 2 | AO03-I01 perceived accessibility plus AO03-I02 specific perceived barriers |
| Total before approved reuse | 11 | Proposed distinct intent slots, not a guarantee of valid unique output or research sufficiency |

This is a bounded proposal, not a mandate to generate eleven regardless of reuse. O06 interest must be reviewed against O01: reuse a genuinely equivalent interest version with explicit mapping rather than pay for a paraphrase. Use the actual BCB target segment, never a hardcoded unrelated group. Supporting classification cannot be counted as core switching/interest evidence. Further optional AO explorations are omitted from this bounded proposal; additional coverage would need its own justification and approval.

The existing architecture permits at most two recovery rounds after initial: 11 initial calls, maximum 33 dispatches (three per unresolved slot), no transport retry, maximum 11 new unique questions, 4,000 output tokens/call, 64,000 input bytes/call and a proposed concurrency ceiling of 6. Recovery buys only remaining shortfall, not extra questions. Any held/invalid request must stay held; no fake padding. Current schema-safe dispatch readiness is **0**, because the live database cannot accept consent-v2. This is stronger than the old six-executable/two-held preview.

All five routing behaviours still require actual scientifically valid predicates and terminal policies. These quantities do not imply a valid screen-out item or early-completion rule. Do not interpret low interest as qualification failure merely to make a demonstration work. O03 exact-offer and verified-segment limitations remain separate research evidence gaps.

## 5. Cost estimate and proposed monetary maximum

Provider source checked 5 December 2026: https://tokenharbor.ai/models/deepseek-v4.1-flash-1017 and its official comparison article https://tokenharbor.ai/blog/deepseek-v4-1-flash-1017-vs-v4-1-flash-benchmarks-speed-and-api-cost . The model page shows a promotional rate and a higher standard rate. Planning uses the conservative standard **USD 0.30/million uncached input tokens and USD 1.20/million output tokens**, with no free-allowance, cache or off-peak discount assumed. Rates/account billing must be reverified before consent.

| Quantity / assumption | USD estimate |
| --- | ---: |
| Initial 11 calls at assumed 12,000 input + 2,000 output tokens each | 0.066 |
| All 33 calls at that same assumed size | 0.198 |
| Planning envelope: all 33 at 65,536 input + 4,000 output tokens each | 0.80720640 |
| Proposed campaign monetary maximum for separate owner review | **1.00** |
| Currently authorized paid spend | **0.00** |

The 12,000/2,000 token figures are planning assumptions, not measured model usage. The envelope is not a verified billing upper bound: UTF-8 bytes are not an audited provider-token bound, and framing/reasoning/rate/account charges need confirmation. Do not present the estimate as a guaranteed invoice.

The current backend has **no hard USD budget guard**. Its spending_limit_enforced field means call/output-token accounting. Therefore the revised proposal sets monetary enforcement to NOT_IMPLEMENTED and execution remains held. A USD 1 proposal is not permission to spend it.

Before any paid consent, extend the existing campaign budget path (not a second execution engine) to reserve a conservative monetary maximum atomically before each concurrent dispatch, include pricing/cap terms in the exact manifest and consent digest, account for input plus billed output/reasoning, reconcile actual usage, count ambiguous failed requests conservatively, persist reservations across restart, and refuse unknown rates/usage or reservations exceeding the remaining cap. Provider-side key limits may be added if verified, but cannot be assumed. Re-prepare the runtime manifest after fixed reuse, CP13B verification and monetary enforcement; an obsolete hash cannot authorize the revised plan.

## Major-milestone status

- Exact routing SQL and absent-role consequence: reviewed; supplemental runtime proposal prepared; none applied.
- Fixed authority/reuse: mechanism and integration gaps investigated; no activation or guaranteed paid savings claimed.
- CP13B: current deployed shape verified, existing proposals updated, 27 focused source/emitter/readiness tests pass. PostgreSQL migration/rollback validation remains pending separate authorization.
- Revised QG plan: quantities, recoveries, rate sources, estimates and proposed USD maximum recorded; NOT_READY_FOR_PAID_CONSENT.
- CP13–CP16 actual question/policy/release/measurement/explanation acceptance remains open. Questionnaire-based seven-section report is unchanged.
