# Explanation Engine Integration Plan

**Status:** Design proposal; implementation and model execution are not authorized by this plan. Existing EE-01 snapshots and the three saved technical explanations remain authoritative historical evidence. No output is regenerated or overwritten.

## Current state and gap

The correctness audit found the three saved AI explanations technically aligned to their exact questions, EE-01 snapshots and numerical values. Eight offline technical fixtures also preserve correct question/snapshot bindings. No numerical or question-association defect was identified. The current prompt deliberately limits these outputs to synthetic technical QA, however, and prohibits business interpretation. The three saved owner expectations are not joined to those explanation payloads, and the exact provider request bodies are not archived (only hashes); exact input replay is therefore `NOT_VERIFIED`. All outputs remain synthetic/test-only and report-withheld.

The minimum correction is to enrich the existing explanation path with a trusted, version-bound business and expectation context while retaining EE-01 as the only measurement authority. Relevant current code surfaces identified in the audit are:

- `backend/src/sitewise/services/ee01_explanation_service.py` — current question/evidence packet assembly.
- `backend/src/sitewise/project1/explanation_technical.py`, `explanation_prompt.py`, `explanation_contracts.py`, and `explanation_execution.py` — technical prompt, typed request/output contract, and execution.
- `backend/src/sitewise/services/explanation_read_service.py` and `explanation_registry_binding.py` — read validation and exact registry binding.
- `backend/src/sitewise/services/report_composition.py` — question-specific report rendering.

## Proposed data flow

1. **Resolve trusted context.** For each exact released question version, join objective ID, construct/response semantics, confirmed concept facts relevant to that item, owner expected code(s) from the current authoritative revision, and the exact EE-01 snapshot/chart and response-state values. Bind every field to assessment, revision, confirmation, release/manifest, question version, snapshot fingerprint and context hash. Missing or stale owner expectation means no expectation-based interpretation.
2. **Calculate comparison deterministically.** Before prose, derive whether expectation and response use the same code/compatible construct, the expected code count, whether it ties for most frequent, relevant denominators, and whether the expectation is comparable at all. Preserve item semantics: ordinal direction, substantive neutral/equal/no-preference, explicit none, non-substantive refusal/cannot-judge, missing/not-shown, and multi-select overlap. Do not aggregate unlike questions into an objective score.
3. **Generate bounded prose.** Extend the existing typed request/output contract so a model can describe the construct and evidence, explain the deterministic comparison, and state what the result cannot support. The model must not recalculate values, change the expected code, claim causation, or interpret synthetic results as market evidence. Keep the current technical-only mode intact for synthetic QA; do not silently switch it to substantive research prose.
4. **Validate and read back.** Reject mismatched objective, question, version, concept, expectation, snapshot, release, manifest or context hash. Check all numerical claims against the same EE-01 evidence. Require explicit treatment of relevant neutral/negative/non-substantive categories and source limitations. Narrative validity remains separate from scientific/report admission.
5. **Compose reports by question version.** Render an enriched explanation only when all bindings and validation pass; otherwise render an explicit unavailable or technical-only state. Preserve not-report-admissible/synthetic labels. Keep historical explanations unchanged.

## Semantic guardrails

- EE-01 remains the sole source of counts, denominators, percentages and response states. Deterministic comparison metadata is bound derivation, not an alternate measurement pipeline.
- Compare an expected code only with an equivalent code in a compatible construct. For ordinal questions, describe distribution/direction without assuming equal intervals. For multi-select items, explain overlapping selections and exclusive options. For explicit `NONE`, neutral/equal and nonresponse codes, preserve their saved meaning.
- A saved expectation is a hypothesis, never an answer target. Do not tune routing or response handling to produce agreement.
- Preserve provenance: synthetic fixture, controlled human cognitive pretest, and any future customer data remain distinct. The revision-14 cognitive pretest is not customer evidence. Synthetic AI outputs cannot support business recommendations or customer report admission.
- O03's saved `MANDATORY_CHARGES` expectation applies only to the exploratory information-needs question. Do not attach it to a future exact-offer acceptance question. A new owner expectation is needed for an approved exact priced offer.
- The example expectation comparisons in `EXPLANATION_ENGINE_MINIMUM_CORRECTION_PROPOSAL.md` are diagnostic alignment examples only, not market findings.

## Acceptance evidence for a separately authorized implementation

Use existing hermetic/offline fixtures to verify current authoritative expectation resolution for all 11 questions; reject a stale question version or missing expectation; validate positive, negative, neutral, refusal, missing, multi-select and tied-frequency cases; check prompt fields versus measured values; and verify report rendering remains bound to the correct question and provenance. If an existing persisted payload/schema cannot accept a versioned context, stop and prepare a separate schema proposal before migration. Do not make provider calls, database writes, report regeneration/admission changes, CP14 changes, or participation/concurrency changes under this preparation plan.
