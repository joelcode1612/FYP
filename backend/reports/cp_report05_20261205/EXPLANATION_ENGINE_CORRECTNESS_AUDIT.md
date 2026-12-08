# CP16 — Explanation Engine Correctness Audit

**Inspection date:** 2026-12-06 (Asia/Kuala_Lumpur)  
**Scope:** Saved CP15/CP16 report evidence in this directory plus read-only source inspection. No explanation was regenerated; no provider/cloud request, database query, evidence mutation or implementation change was made. Owner acceptance remains pending.

## Executive finding

**Overall: PARTIAL.** The three persisted LLM outputs are correct as *synthetic technical QA narratives*: their question/snapshot bindings are correct, saved measurement lines and denominators match the corresponding EE-01/chart evidence, and each is labelled `SYNTHETIC_TECHNICAL_ONLY`, validated, and withheld from report admission. The eight report-visible offline fixtures also keep the synthetic limitation visible and reproduce the saved response lines. The report API and captured rendered report associate these narratives with the right question cards.

They are not research explanations of what the evidence means for the confirmed F&B concept and the entrepreneur's expected answer. That gap is deliberate in the current technical prompt/policy: it instructs the model to explain pipeline consistency, marks question wording and metadata as untrusted, says not to make business-planning implications, and does not place the owner expectation or verified business context in the technical request. The saved Stage 4 expectation readback is empty, although the authoritative current readback separately contains 11 confirmed expected-answer bindings. The output is therefore appropriately restrained for synthetic testing, but insufficient for the broader research-interpretation purpose the user describes.

No evidence of a wrong percentage/count, sentiment inversion, refusal-as-negative inference, objective/question cross-binding, or synthetic-as-genuine market claim was found in these saved outputs. This is a saved-evidence audit, not a fresh database recount or independent re-execution of the LLM.

## Evidence and system trace

- [CORE_FEATURE_CHECKPOINT_REGISTER.md](CORE_FEATURE_CHECKPOINT_REGISTER.md) and [CURRENT_SYSTEM_COMPLETION_AND_DEMONSTRATION_STATUS.md](CURRENT_SYSTEM_COMPLETION_AND_DEMONSTRATION_STATUS.md): current authoritative release, 11 EE-01 snapshots/charts, three bound technical explanations, and synthetic/non-admissible status.
- [CURRENT_EE01_MEASUREMENTS.json](CURRENT_EE01_MEASUREMENTS.json): 11 question-version snapshots. All are `WITHHELD_NOT_AUTHORIZED`, `SYNTHETIC_TEST`, `ISOLATED_TEST`, with `0 <= V <= A <= S <= Q`. Ten submitted automated synthetic questionnaires are separately reported by the API; these are not a human market sample.
- [CURRENT_RESEARCH_REPORT_API_READBACK.json](CURRENT_RESEARCH_REPORT_API_READBACK.json), [CURRENT_REPORT_REVIEW_MATRIX.json](CURRENT_REPORT_REVIEW_MATRIX.json), [CHROME_RENDERED_REPORT_DOM_20261206.txt](CHROME_RENDERED_REPORT_DOM_20261206.txt), [CHROME_EE01_VALUE_COMPARISON_20261206.json](CHROME_EE01_VALUE_COMPARISON_20261206.json): question associations, saved report state, visible explanation cards, and chart comparison (11/11 chart comparisons pass in the saved verification package).
- [current_technical_explanations/EXECUTION_MANIFEST.json](current_technical_explanations/EXECUTION_MANIFEST.json), per-question `*.result.json`, `*.provider-response.json`, and `*.provider-response.http.json`: three actual returned provider responses, persisted candidates, response status and payload hashes. The manifest stores hashes, not the exact serialized request bodies. Consequently, exact byte-for-byte provider input replay is **NOT_VERIFIED**. Builder and prompt code were inspected to establish which fields are constructed and which are omitted.
- [CURRENT_SYSTEM_AUTHORITATIVE_READBACK.json](CURRENT_SYSTEM_AUTHORITATIVE_READBACK.json): confirmed revision 14 and 11 persisted expected codes. `STAGE4_PERSISTED_EXPECTATION_READBACK.json` is an empty array; it is not the latest authoritative owner-expectation source.
- [EXPLANATION_EVIDENCE_COMPARISON.json](EXPLANATION_EVIDENCE_COMPARISON.json): per-item original output, measurement, expected code, discrepancy, interpretation and correction for all 11 report-visible explanations (three LLM; eight offline fixtures).

## Intended architecture and contract

The existing EE-01 Explanation Engine separates measurement from interpretation. EE-01 owns persisted Q/S/A/V counts, option cells, measurement metadata, source fingerprints and snapshot identity. The explanation service binds the question via the selected registry, builds a packet from that snapshot and verified context, and validates/persists a candidate under the same question, snapshot, question version, context hash and registry/ruleset versions. Explanation candidates do not grant admission: the saved rows report `admitted=false`, and admission remains held.

The standard prompt contract (`EE01-EXPLANATION-2-CAND`) describes authorized findings, the question rule/response kind, methodological limitations and cautious planning implications. It prohibits recalculation, unsupported claims, conflating interest with purchasing, and reading withheld/not-shown as zero or negative demand. The separate technical prompt (`EE01-EXPLANATION-SYNTHETIC-TECHNICAL-2`) is narrower: reproduce supplied technical measurements and explain data-flow/test coverage only; synthetic output is never a market finding. The persisted results in this package used the technical prompt.

Validation uses strict schema and deterministic binding checks. The technical validator checks exact `measurement_checks`, extrema/ties, claim/context/snapshot identity, exact funnel and code-value lines, required synthetic limitation, prohibited substantive claims, and disallowed extra numbers/rankings. Persistence attaches each result to the exact snapshot and question. Report composition joins through question/snapshot/context binding; its current readback and captured DOM show the three validated LLM explanations on O01, O03 and AO03 cards, while the other eight cards use offline fixtures. Visible cards retain synthetic/demo and not-report-admissible notices. This protects provenance and association, but does not validate whether the explanation is scientifically insightful or compares a respondent distribution with an owner expectation.

## Measurement and interpretation checks

For the three LLM-bound items, EE-01 reports `Q=11, S=9, A=9, V=9`, zero refused, invalid, skipped and non-substantive answers, one excluded unit and two not-shown units. The chart-bound LLM narratives use V=9 for each option. This is consistent: the 9 is the substantive denominator; excluded/not-shown units are not treated as negative responses. For the separate office-worker classifier snapshot, `Q=11, S=11, A=11, V=10`; one answer is non-substantive, and its fixture states this separately. Across the full snapshot set, refusal/skipped/non-substantive counts remain separate from substantive options. No saved output treats missing, refused, not-shown, excluded or withheld evidence as a negative preference.

The multi-select items O03 and AO03 use per-option counts against V=9. Their option counts are not a mutually exclusive partition and must not be summed as if they were one-choice shares. The LLM outputs list each count/base faithfully; they do not claim that percentages add to 100%. O01 is an ordinal interest scale, so its codes have substantive direction; however, the words “Highest codes” and “Lowest codes” in the technical output mean highest/lowest *frequency*, not highest/lowest interest. The values are correct, but these labels could be mistaken for ordinal intensity and should be renamed in future technical outputs.

## Per-explanation results

Every original output is preserved in the evidence comparison JSON. PASS means correct within the saved synthetic technical task; PARTIAL records the missing research/context interpretation. None of these synthetic outputs is evidence of actual market preferences.

| Question / objective | Kind | Entrepreneur expectation | Persisted distribution relevant to expectation | Result |
|---|---|---|---|---|
| `78d3c3fc…` / O01 | LLM | `NOT_AT_ALL_INTERESTED` | Expected code count 2, tied with slightly, moderately and extremely interested; very interested count 1. | PARTIAL |
| `b6a9e66b…` / O03 | LLM | `MANDATORY_CHARGES` | Every supplied option count is 1, including `ALL_LISTED`, `NONE_NEEDED`, and mandatory charges. | PARTIAL |
| `b2a78522…` / AO03 | LLM | `PARKING` | Parking count 1; traffic, transit and walking distance count 2 each; safety and none count 1. | PARTIAL |
| Other eight released questions | Offline fixture | See JSON per item | Reported mechanically with each item's own codes and V; includes negative, neutral, positive, explicit none, and one non-substantive classifier response. | PARTIAL |

The supported *technical* expectation comparisons are descriptive only. They are not real respondents and cannot show whether a market agrees with the entrepreneur. For O01, the expected negative-interest code is one of four most frequent categories in this synthetic fixture; the distribution is mixed across the ordinal scale, not a single prevailing attitude. For O03, the expected mandatory-charge code is indistinguishable by frequency from each other listed option, including the mutually exclusive all-listed and none-needed codes. For AO03, the expected parking concern is not among the most frequent listed concerns in the synthetic fixture; it ties at one with safety and the explicit neutral `NONE` option. A future authorized, genuine finding should explain those meanings and say the synthetic comparison cannot validate owner expectations. Do not recommend menu, price, channel or site changes from this sample.

## Findings by audit dimension

| Dimension | Status | Finding |
|---|---|---|
| EE-01 calculation and denominators | PASS (saved evidence) | Persisted values satisfy the funnel ordering; all three LLM code/count/base/percentage lines equal the bound saved technical measurement checks and visible chart evidence. No fresh recount performed. |
| Objective/question/construct association | PASS for card binding; PARTIAL for explanation content | API and report attach three results to the right O01/O03/AO03 question/version/snapshot. The narrative does not name or explain the objective/construct in business terms. |
| Owner expectation availability | PARTIAL | Eleven confirmed codes exist in the latest authoritative readback, but the saved Stage 4 expectation file is empty and no code appears in the explanation requests/candidates. |
| Negative/neutral/positive interpretation | PARTIAL | The offline and LLM narratives do not invert these categories; technical prompt avoids substantive classification. They also do not explain item-specific direction, especially the O01 ordinal scale and AO03 `NONE`. |
| Refusal/missing evidence | PASS (saved evidence) | No refusals in the three LLM items; counts are separate. Other saved output separates classifier non-substantive response; no absent value is used as a negative. |
| Claim scope and synthetic provenance | PASS | The output, API admission state, report summary and rendered card identify technical/synthetic status and withhold market claims. |
| Research explanation quality | PARTIAL | Outputs echo measurements/test pipeline status rather than relating findings to confirmed concept/objectives/owner expectations. This is a limitation of technical-mode design, not an accidental calculation or association error. |
| Exact LLM input replay | NOT_VERIFIED | Exact serialized bodies are not saved; only request payload hashes are in the manifest. Source construction confirms technical request fields and omissions. |
| Rendering/report composition | PASS for saved evidence | Captured DOM and API readback show matching stored result IDs and synthetic labels. Separate CP15 destination/progress UI discrepancies remain documented in the checkpoint; no evidence shows they changed these explanation bodies. |

## Scope and limitations

“Existing generated explanations” here includes the three persisted external LLM candidates plus the eight report-visible deterministic offline technical fixtures. The report includes 11 measured question items. This audit used the frozen saved verification package, not fresh cloud/database requests. It does not establish independently that saved synthetic answers correspond to genuine respondents; source provenance explicitly says they are generated/synthetic. Owner acceptance remains **PENDING** and is not being marked complete.

## Post-approval implementation and verification addendum — 2026-12-06

The separate owner approval in the CP16 implementation directive authorizes a version-bound context adapter, deterministic expectation comparison, a context-aware prompt/output candidate contract and synthetic-only report demonstration. The historical results above remain immutable; none was regenerated or overwritten. Implementation evidence and verification status are in `CP16_IMPLEMENTATION_VERIFICATION_20261206.md` and `CP16_UI_BEFORE_AFTER_AND_TEST_EVIDENCE_20261206.md`.

The implementation adds exact assessment/revision/BCB/release/question/snapshot bindings, deterministic expected-code comparisons based only on saved EE-01 values, a versioned request with explicit six-section output contract, fail-closed context output validation, and a synthetic offline demo that remains unadmitted. The report UI adds typed binding checks, clear expectation/findings/interpretation/limitation sections, and tie-safe leading-answer wording. The new candidate prompt has not been dispatched; no paid call, report-store write, release mutation, or production admission change occurred.

Verification: six isolated backend pure tests passed; the four requested Dart report suites passed (55 tests); focused Dart analysis passed; and the release Jaspr build succeeded. Package-wide Dart analysis still reports pre-existing diagnostics outside the scoped files. The live Chrome report was read-only and confirmed as the pre-change runtime; shared services were not restarted, so a post-change live DOM render is **NOT_VERIFIED**. No fresh database recount or genuine model execution was performed. Owner acceptance remains **PENDING**; CP14 remains deferred/inactive.
