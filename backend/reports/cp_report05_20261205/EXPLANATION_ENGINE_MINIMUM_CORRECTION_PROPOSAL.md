# CP16 — Minimum Explanation Engine Correction Proposal

**Original proposal prepared 2026-12-06; superseded by the subsequent explicit implementation approval.** The audit/proposal preparation itself changed no code or evidence. The owner later approved implementation of the minimum correction in the separately supplied `CP16 — Context-Aware Explanation Engine Implementation` directive. Implementation status is appended below and documented in `CP16_IMPLEMENTATION_VERIFICATION_20261206.md`. CP14 remains deferred/inactive; existing participation/concurrency work remains outside this correction. Owner acceptance remains pending.

## Minimum correction

Keep EE-01 as the sole calculation and evidence authority. Add one **version-bound explanation-context assembly step** to the existing explanation path, then strengthen the existing validator/readback; do not replace the engine or create a parallel measurement pipeline.

1. For each released question, assemble a trusted context from existing sources: objective ID, immutable question/version, construct definition and code semantics, confirmed concept facts relevant to that item, current owner expected option code(s) from the authoritative confirmed revision, and the exact EE-01 snapshot/chart values plus funnel/response-state counts. Bind all items to assessment/revision/release/question version/snapshot/context hash. If an expectation cannot be authoritatively resolved for that exact item, mark it missing and do not infer it from old candidates or synthetic answers.
2. Produce a deterministic, non-model comparison record before prose: same code/compatible construct; expected code's saved count; whether it ties for highest frequency; and whether the measurement is even comparable to owner expectation. Distinguish ordinal sentiment direction, substantive neutral/equal/no-preference, explicit “none”, non-substantive cannot-judge/refusal, missing/not-shown, and multi-select overlap. Do not aggregate unlike questions into objective scores. For synthetic source, mark this comparison as test alignment only and prohibit market conclusions.
3. Extend the existing explanation request/output contract with those bound context fields and require the candidate to explain the item meaning, evidence-to-expectation relationship when scientifically comparable, what the result does and does not support, and limitations. A model may phrase interpretation but may not recompute the deterministic comparison or change the measurement values. Preserve the current technical-only mode for synthetic integration QA and do not silently switch it to substantive interpretation.
4. Extend existing validation/read service to reject stale/mismatched expectation, objective, question, construct, snapshot, release or context bindings; require explicit treatment of item-specific negative/neutral/non-substantive categories and the synthetic limitation; and compare all numerical claims with the exact bound evidence. Continue to keep result admission separate from narrative validation.
5. Keep report composition question-version-specific. Render the richer explanation only when the entire binding is valid; otherwise show an explicit unavailable/technical-only state. Retain synthetic/demo and not-report-admissible labels. Do not regenerate or overwrite the historical three technical outputs as part of the correction.

## Expected interpretation for the saved technical cases (diagnostic only)

These are test-alignment illustrations, not market findings:

- **O01 concept interest:** owner expects `NOT_AT_ALL_INTERESTED`. The synthetic distribution gives that code count 2, tied by frequency with `SLIGHTLY_INTERESTED`, `MODERATELY_INTERESTED`, and `EXTREMELY_INTERESTED`; `VERY_INTERESTED` is count 1. This is a mixed simulated ordinal distribution, not a single dominant sentiment and not a demand or purchase estimate.
- **O03 price/charge information needs:** expected `MANDATORY_CHARGES`; each of nine option codes has count 1. The expected code is tied with every option, including `ALL_LISTED` and `NONE_NEEDED`; this does not establish price acceptability or willingness to pay.
- **AO03 perceived access barriers:** expected `PARKING`; its count is 1 while `TRAFFIC`, `TRANSIT`, and `WALK_DIST` each have count 2; `PARKING` ties with `SAFETY` and the explicit `NONE` option at count 1. These synthetic perceptions are not verified site conditions or causal effects.

The system must not use these results to recommend a business change because the respondents are synthetic and report admission is held.

## Architectural impact

- **Contained change:** an adapter/context-builder and expanded typed contract in the current Explanation Engine; reuse existing EE-01 snapshots, question registry, confirmed-pool owner readback, result store, validation and question-card composition.
- **No new measurement engine:** counts, denominators, percentages and bases continue to come only from EE-01. Comparison status is deterministic derived metadata bound to the same context, not an alternative estimate.
- **No automatic authority increase:** a valid explanation remains a candidate; A10/scientific/report admission remains separate. Synthetic input remains non-reportable.
- **No report schema or external-service change expected** if existing JSON result payload can version the added context/fields. If persisted schema rejects the versioned fields, stop and prepare a narrowly scoped migration proposal before applying any schema change.
- **No scope coupling:** CP14 changes stay deferred; existing cross-account participation, respondent lifecycle and concurrency work continues unchanged. Do not add provider calls or regenerate explanations during the correction design/review phase.

## Acceptance evidence for a later implementation decision

Before any future explanation call, verify offline that the assembler picks the current authoritative expectation for all 11 confirmed questions and refuses stale versions; compare deterministic classifications to the three synthetic cases above; verify prompt payload carries concept/objective/construct/expectation separately from measured values; exercise positive/negative/neutral/refusal/missing/multi-select cases using fixtures; and inspect the final report binding/provenance. Any provider execution and evidence replacement requires the separate authority already required by the project. Do not mark owner acceptance complete based on these checks.

## Decision boundary

This document identifies the minimum required architectural addition and its impact. It does not authorize implementation, model execution, report regeneration, admission changes, database writes, CP14 resumption, participation changes or concurrency work.

## Approval and implementation status — 2026-12-06

Implementation proceeded within the later authorization: pure version-bound context assembly and deterministic comparison; offline request/prompt contract and validator; preview-only synthetic demonstration; typed report bindings and scoped report presentation. The approved path does not yet dispatch the candidate prompt or store a new LLM explanation. No historical output, frozen revision-14 questionnaire, release, answer evidence or report admission state was changed. A bounded cloud manifest is prepared separately and awaits explicit call-level approval. Verification results and architectural boundaries are in `CP16_IMPLEMENTATION_VERIFICATION_20261206.md`.
