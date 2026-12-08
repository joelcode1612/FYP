# CP16 — Explanation Engine Root Cause Analysis

**Status:** Root cause isolated by read-only source and saved-evidence inspection. No implementation or saved evidence changed.

## Primary cause

The observed gap is principally a **design/scope limitation in the active technical explanation path**, not an EE-01 arithmetic defect. The three saved LLM runs use `EE01-EXPLANATION-SYNTHETIC-TECHNICAL-2`. Its system prompt confines interpretation to persisted measurements, says the question and measurement metadata are untrusted data, limits implications to test coverage/data flow/measurement consistency, and prohibits business recommendations. `explanation_technical.bind()` adds the chart's counts/options/ties, synthetic scope and mandatory limitation. It does not add the owner-confirmed expected option or concept facts to the technical interpretation structure. The base technical request intentionally overrides normal findings and permitted claims with `TECH:<snapshot>` and includes no owner expectation. Thus the model was instructed and equipped to produce a technical echo, not a concept- and expectation-aware research explanation.

There is also a **context preparation/readback inconsistency**: `STAGE4_PERSISTED_EXPECTATION_READBACK.json` is empty, whereas `CURRENT_SYSTEM_AUTHORITATIVE_READBACK.json` has the confirmed revision-14 owner expectations for all 11 questions. The 11 approved-pool candidates also show empty expectation fields and `selection_confirmed=false` in that artifact, but that is a stale/history selection readback, not the current authority. The current authoritative readback is the source of truth. The report explanation builder does not bind this source into the stored narrative context. This is a missing input/binding in the explanation architecture, not evidence that the latest confirmed owner expectations were absent from the system entirely.

## Root-cause table

| Candidate cause | Status | Evidence and conclusion |
|---|---|---|
| Incorrect EE-01 calculations | NOT FOUND / PASS on saved comparison | `CURRENT_EE01_MEASUREMENTS.json` values, technical candidate checks, API readback and saved 11/11 rendered chart comparison agree. Q/S/A/V ordering and denominators are coherent. An independent database recount was not part of this audit. |
| Incorrect measurement interpretation | PARTIAL | No saved wrong direction/count claim. The LLM avoids substantive meanings by design. Technical “Highest/Lowest codes” are frequency extrema and could confuse ordinal response intensity; rename these labels. Multi-select bases are used per option without summing. |
| Missing business context | CONFIRMED DESIGN LIMITATION | The technical input is measurement/test centric; it does not carry a structured confirmed F&B concept/business-context object. Current prompt explicitly excludes business planning. |
| Missing expected-answer bindings | CONFIRMED INPUT GAP | Confirmed codes exist in current authoritative readback, but `STAGE4_PERSISTED_EXPECTATION_READBACK.json` is empty and no expected code is in the saved explanation candidate or technical request structure. The manifest's body hash cannot prove exact transmitted fields. |
| Incorrect prompt instructions | No accidental prompt defect; INTENTIONAL SCOPE MISMATCH | The technical prompt is coherent with synthetic QA, but it cannot meet a research-explanation objective requiring context and expectation comparison. The standard prompt has more interpretive scope, but it still needs a trusted, version-bound expectation/context source before such comparison. |
| Incorrect LLM input construction | CONFIRMED FOR RICH INTERPRETATION; PARTIAL replay | `_packet()` contains the question binding and limited diagnostics; the technical branch calls `bind()` with `ChartSpec` values. `build_request()` then substitutes technical evidence and a single technical claim. Neither adds owner expectations or complete confirmed concept/decision context. Exact request JSON is not stored, only the manifest payload hash; replay is NOT_VERIFIED. |
| Insufficient output validation | PARTIAL LIMITATION, not numeric failure | Technical validator checks schema, exact values, tie sets, identities, required limitation, unsupported numerals and prohibited substantive claims. It does not validate a semantic expected-answer comparison, ordinal polarity in prose, or objective fit because those are outside this output contract. |
| Incorrect persisted explanation associations | NOT FOUND / PASS | API and DOM result IDs are attached to the matching question, snapshot/context and version. The verified result IDs bind O01, O03 and AO03 respectively. No cross-question attachment found. |
| Report composition/frontend rendering error | NOT FOUND for explanation text / PASS | Saved API and captured DOM display the same persisted candidate text, source label and result ID on each matching chart. Offline fixtures are labelled offline/no LLM. Report-wide route/progress discrepancies are separately recorded and did not alter narrative association. |
| Synthetic results shown as genuine findings | NOT FOUND / PASS | Persisted rows have `admitted=false`, `REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE`, and `SYNTHETIC_TECHNICAL_ONLY`. UI says Demo Mode/Sample Questionnaire Data and Not report-admissible; summary says synthetic technical testing only. |

## Why this is not an EE-01 arithmetic issue

For each LLM-bound item, the saved snapshot reports Q=11, S=9, A=9 and V=9, with zero refused, invalid, skipped or non-substantive responses and 2 not-shown units. Its output repeats the chart-bound numbers and valid denominator. O03 and AO03 are multi-select; option rows are counts of respondents per selected option, not exclusive shares. The output does not say those rows sum to the denominator. O01 is ordinal, and the output's frequencies are accurate; it simply declines to explain the semantic direction of each interest level. `Q/S/A/V` therefore do not explain the missing relation to the owner expectation.

## Design limitation versus defect

The technical LLM outputs are internally valid for the authorized synthetic test task. Their omission of market inference is correct and protects against falsely marketing simulated data. The problem is that these technical QA narratives are the only three persisted LLM explanation results in the report and do not fulfill the richer explanatory purpose implied by CP16. Calling them incorrect market explanations would overstate the finding: they expressly disclaim being market interpretations. Calling the research explanation complete would also overstate it: no context/expectation comparison exists.

## Most likely cause chain

1. The execution chose the dedicated synthetic technical prompt, not the standard authorized-finding interpretation path.
2. The technical adapter bound only EE-01 measurement values/ties and a technical claim reference.
3. Expected-answer data remained on the separate Stage 4/confirmed-pool readback; the relevant local expectation artifact is empty and no cross-stage context builder joined current authority to the question snapshot.
4. Validators correctly enforced technical fidelity and provenance but had no required schema fields or rules for owner-expectation compatibility, research objective relevance or semantic interpretation.
5. The report faithfully rendered the validated technical output, so frontend rendering did not introduce the gap.

## Post-approval implementation status — 2026-12-06

The approved correction now addresses the missing context/expectation join in a contained adapter and report-only synthetic demonstration path. It fixes the no-op evidence-hash predicate, binds the expectation to current confirmed assignment/question SHA, uses an explicit deterministic comparison, and adds a versioned prompt/output contract plus fail-closed structural, binding, comparison, numerical and synthetic-provenance checks. The new request is prepared offline only; it is not yet wired to provider dispatch or persisted validated-explanation storage. A paid call and final production Explanation Engine result remain pending an explicit call-level approval. Existing historical explanations were not changed. See `CP16_IMPLEMENTATION_VERIFICATION_20261206.md` for scope, evidence and remaining gaps.

## Evidence limitation

The manifest includes per-request `payload_sha256`; the archived directory contains provider responses and resulting records but not the exact serialized provider input. Source inspection shows the construction path but cannot prove each historical provider request byte-for-byte. Treat any claim about the exact sent payload as **NOT_VERIFIED**, and do not regenerate output to fill the gap during this audit.
