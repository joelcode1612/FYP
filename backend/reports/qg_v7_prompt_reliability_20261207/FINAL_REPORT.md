# SiteWise QG V7 — Targeted Generation Reliability Investigation and Cloud Validation

Date: 2026-12-07  
Scope: campaign `e85e3a1d-611b-453a-98db-3cfa3800c0aa`, assessment `362eacd4-ff42-4215-b551-e1242535ed7e`  
Constraint honoured: **no cloud calls during investigation; controlled calls only after root-cause analysis and candidate preparation. The active prompt and active workflow were not changed.**

### Terminology correction (CP-01)

The campaign has two different "slot" meanings:
- **Request number** is the campaign accounting number (1–10) stored in `plan.json`, `result.json` and the database receipts.
- **Artifact directory slot** is the per-round dispatch counter used only as a folder name. Because request 6 was held before dispatch, it has no folder: artifact directory `6` holds request 7 (O04 VALIDATION), directory `7` holds request 8 (O05 VALIDATION), and directory `8` holds request 9 (O06 VALIDATION).

The experiment's `low_yield/O05_VALIDATION` case correctly reads artifact directory `7`, whose captured `input.confirmed_facts.objective_id` and `result.json` are both **O05 VALIDATION**. There is no incorrect experimental binding; the ambiguity was in the report's use of "slot". The tables below use **Request number**. No comparison needs to be repeated.

---

## 1. Executive summary

The observed result — 10 requested, 2 persisted, 20% yield — is confirmed by the campaign artefacts and by the persisted database rows. The eight missing slots were **not** eight prompt-failure cases:

| Cause | Request numbers | Exact code | Fixable by prompt? |
|---|---:|---|---|
| Provider timeout / unknown outcome | 4 (1, 2, 9, 10) | `E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN` | No — timeout/concurrency/provider issue |
| Provider stopped at output ceiling | 3 (4, 5, 8) | `PROVIDER_INCOMPLETE_RESPONSE`, `finish_reason=length`, `max_tokens=4000` | Partly — candidate targets output compactness |
| Held before dispatch | 1 (6) | `MISSING_EXACT_OFFER_TERMS` | No — missing exact-offer stimulus |

Automatic recovery never dispatched: `stopped_because = UNRESOLVED_EXECUTION`. The four unknown outcomes put recovery into `RECONCILE_FIRST`, which is a deliberate safety gate, not a prompt weakness.

A narrowly scoped candidate prompt was prepared in an isolated module. A 12-call genuine cloud A/B experiment showed a meaningful improvement on the affected business configuration: initial provider completion and contract validation rose from **1/4 (25%) to 4/4 (100%)**. In the three paired cases where both versions completed, the candidate used fewer completion tokens and shorter final JSON in all three, with no new schema violation. Final post-recovery yield was **not** measured because the experiment did not run recovery rounds.

Owner decision (final, after the comparative evaluation in sections 12–17): **Candidate C adopted on 2026-12-07**. C is prompt B plus the compatible questionnaire-quality improvements from P05. Prompt B remains the immediate rollback and prompt A the historical rollback. No previously approved question was regenerated.

---

## 2. Question-by-question failure investigation

Evidence: `backend/var/legacy_qg_individual/362eacd4-.../e85e3a1d-.../summary.json`, per-slot `request.json`, `result.json`, `provider_response.json`, plus committed receipts in `public.m2_qg_v7_runs` and questions in `public.m2_qg_v7_questions`.

| Request number | Objective / purpose | Dispatched? | Actual outcome | Code / evidence | Persisted? | Manual retry eligible? |
|---:|---|---|---|---|---|---|
| 1 | O01 VALIDATION | Yes | Provider timeout, outcome unknown | `E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN`; no HTTP status/body; 31.9 s | No | No — `RECONCILE_FIRST` |
| 2 | O01 EXPLORATION | Yes | Provider timeout, outcome unknown | same; 31.9 s | No | No — `RECONCILE_FIRST` |
| 3 | O02 VALIDATION | Yes | Valid DRAFT | HTTP 200, `finish_reason=stop`, 3,563 completion tokens | Yes — `cbcabc8b...` | No — complete |
| 4 | O02 EXPLORATION | Yes | Truncated JSON | HTTP 200, `finish_reason=length`, 4,000/4,000 tokens; JSON ends mid-field | No | **Yes — `RECOVERABLE`** |
| 5 | O03 EXPLORATION | Yes | Truncated JSON | same; 4,000/4,000 tokens | No | **Yes — `RECOVERABLE`** |
| 6 | O03 VALIDATION | No | Held before dispatch | `MISSING_EXACT_OFFER_TERMS` | No | No — `TERMINAL` |
| 7 | O04 VALIDATION | Yes | Valid DRAFT | HTTP 200, `finish_reason=stop`, 2,389 completion tokens | Yes — `de303846...` | No — complete |
| 8 | O05 VALIDATION | Yes | Truncated JSON | HTTP 200, `finish_reason=length`, 4,000/4,000 tokens | No | **Yes — `RECOVERABLE`** |
| 9 | O06 VALIDATION | Yes | Provider timeout, outcome unknown | `E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN`; 32.1 s | No | No — `RECONCILE_FIRST` |
| 10 | AO03 VALIDATION | Yes | Provider timeout, outcome unknown | `E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN`; 31.9 s | No | No — `RECONCILE_FIRST` |

Database verification found exactly two question rows for this assessment (`cbcabc8b-b20b-5778-ae62-934da9136bc0` and `de303846-ffff-50fb-bfb3-0ae24f09ab69`), both state `APPROVED`. No row was changed by this investigation or experiment.

**Never dispatched vs dispatched but rejected:** slot 6 was never dispatched; slots 1, 2, 9, 10 were dispatched but no usable response was observed; slots 4, 5, 8 were dispatched and the provider produced text that local acceptance rejected as truncated.

---

## 3. Confirmed root causes and evidence

### RC-1 — 30-second provider deadline under nine concurrent calls (4 slots)
The adapter's acceptance deadline is `provider_timeout_seconds() = 30`. The campaign dispatched nine calls concurrently (`actual_concurrency_achieved = 9`). Four calls raised `E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN` after ~32 s with no HTTP status, usage or provider body. This is a transient/unknown-outcome class and is correctly classified `RECONCILE_FIRST`; spending another call without reconciliation is disallowed. **Not a prompt defect.**

### RC-2 — Output ceiling consumed by hidden reasoning before JSON completed (3 slots)
All three incomplete responses had:
- `http_status = 200`
- `finish_reason = length`
- `completion_tokens = 4000`, equal to the adopted `max_tokens = 4000`
- `reasoning_content` of 13,039–16,532 characters before the final JSON
- `content` ending mid-token / mid-field, e.g. `"reference_period": "Not applicable: hypothetical stated choice, not` and `"WW",`

The schema itself was not the direct rejector: these never reached Pydantic validation. The active prompt already says “concise”, but it also carries 5,007 characters of dense constraints and multiple long metadata fields. The candidate narrows only this verified weakness.

### RC-3 — Missing exact-offer stimulus (1 slot)
O03 VALIDATION was held by `request_hold()` because the confirmed exact offer has no price, product, portion, service or charges. This is a business-context limitation. The prompt correctly should not invent those facts.

### Causes explicitly not supported by evidence
No accepted or rejected candidate in this campaign showed: duplicate detection, unnecessary abstention, option-code/label mismatch, invalid selection bounds, schema mismatch after a complete response, validator misrejection, credential/authorization failure, or persistence failure. No prompt instruction ambiguity was shown to cause the four timeouts or the O03 hold.

---

## 4. Automatic recovery effectiveness

- `qg_recovery.classify()` correctly marked slots 4, 5 and 8 as `RECOVERABLE` (`CORRECTABLE_VALIDATION` with feedback “The previous response was truncated. Keep the candidate compact.”), slots 1, 2, 9 and 10 as `RECONCILE_FIRST`, and slot 6 as `TERMINAL`.
- `next_round()` stopped the campaign before Round 1 because `unresolved=True` from the four unknown outcomes: `stopped_because = UNRESOLVED_EXECUTION`. Round 1 and Round 2 had consent slots available (27 planned calls, 9 used) but **zero dispatches**.
- Therefore the three retry-eligible slots were never actually retried. “3 eligible” is a classification result, not evidence that recovery worked.

Mechanism review:
- Recovery does include the previous rejection reason for listed codes (`legacy_qg_generation.prepare_requests` appends `Correction required by the previous attempt: ...`), previous saved questions for duplicate prevention (`prior_question_measurements`), measurement constraints and confirmed BCB facts.
- It is not merely a repeat of the original prompt when a listed code is present.
- However, for validator codes outside `_CORRECTABLE_VALIDATION` it emits a generic sentence that does **not** quote the actual code (observed with `QG_UNSOURCED_AMOUNT` in campaign `48f5a8c3`). Supplying exact codes for every failure would require a small `qg_recovery.py` change, not a prompt change.
- Across all stored campaigns, recovery rounds were frequently skipped for `ASSESSMENT_BINDING_CHANGED`; only two campaigns executed Round 1, and neither reached Round 2. There is no evidence in the current artefact set that Round 2 ever provided corrective feedback to the provider.

---

## 5. Exact difference between the three prompts

All three prompt versions remain in the registry; after the comparative evaluation the executed pathway uses C.

| | Registry key | Version | SHA-256 | Instruction chars | Status |
|---|---|---|---|---:|---|
| A — original | `QG_FIXED_OPTION_COMPACT` | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2` | `f423d63676093945564e879a48c2300c7e9bf03c09c6187b3f0a7b4bceeae6c5` | 5,007 | historical rollback |
| B — reliability | `QG_FIXED_OPTION_COMPACT_RELIABILITY_1` | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1` | `f04e7a07b32a42b13ff7317f7f345db5f97c6ac91f998d45eebb9f9eb8dd98f8` | 5,598 | immediate rollback |
| C — P05-compatible quality | `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1` | `QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1` | `5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30` | 7,118 | active |

Both execution services (`legacy_qg_generation.py`, `qg_v7_execution.py`) resolve the same adopted key. Because each fingerprint changed, old consent slots remain bound to their original prompt and cannot be reused; the next dispatch requires a fresh exact-bound manifest and consent.

B was the original A instructions plus this appended text only:

> OUTPUT RELIABILITY: Emit the complete JSON object immediately. Do not emit a preface, commentary, or reasoning outside the schema. Work internally only as much as needed, then return the object. Keep justification, limitations, construct, population and interpretation short: one or two sentences each, target 25 words each. Do not repeat confirmed facts or the question text in metadata. If the answer would exceed the output budget, shorten prose before omitting any required field; a truncated object is rejected. Never relax a measurement, source-bound or abstention rule to save space.

Files:
- `backend/src/sitewise/project1/prompts.py` — registry and both amendments.
- `backend/src/sitewise/project1/qg_prompt_v7_candidate.py` — B compatibility view.
- `backend/src/sitewise/project1/qg_v7_prompt_p05_candidate.py` — C tooling view.
- `backend/tools/qg_v7_prompt_reliability_experiment.py` — controlled A/B runner.
- `backend/tools/qg_v7_prompt_comparison_abc.py` — bounded A/B/C runner.
- `PROMPT_COMPARISON.md` and `prompt_diff.json` — exact diffs and compatibility review.

No research-objective catalogue, adaptive routing, EGD-CS, measurement architecture, validation contract, approval state or published questionnaire was changed.

---

## 6. Genuine cloud LLM experiment

Twelve genuine TokenHarbor calls were made through the governed adapter using the configured server credential. Each pair used the same captured `source_data`, output schema, provider, model (`deepseek-v4.1-flash-1017`), temperature 0, `max_tokens=4000`, JSON-schema mode and 30-second timeout. Verification before dispatch confirmed identical user-message and schema hashes in every A/B pair; only the system instruction differed. No question was persisted and no decision was changed.

| Case | A outcome | A completion tokens | A reasoning chars | B outcome | B completion tokens | B reasoning chars | Contract validation |
|---|---|---:|---:|---|---:|---:|---|
| low_yield/O02_VALIDATION | timeout | — | — | complete | 3,247 | 12,270 | B valid; A not run to validation |
| low_yield/O02_EXPLORATION | timeout | — | — | complete | 2,822 | 10,444 | B valid |
| low_yield/O03_EXPLORATION | timeout | — | — | complete | 2,706 | 8,395 | B valid |
| low_yield/O05_VALIDATION | complete | 2,952 | 8,605 | complete | 1,516 | 4,041 | both valid |
| second_config/O01_VALIDATION | complete | 3,483 | 9,986 | complete | 3,126 | 12,032 | both `QG_CITED_FACT_NOT_CONFIRMED` |
| second_config/O06_EXPLORATION | complete | 3,743 | 13,392 | complete | 1,124 | 1,992 | both `QG_CITED_FACT_NOT_CONFIRMED` |

In the three pairs where A completed, B used fewer completion tokens and produced shorter final JSON in all three. In the primary configuration, B completed and validated 4/4 while A completed and validated 1/4. Three A calls timed out even when run sequentially, confirming provider latency variability independent of the original nine-way concurrency.

The `QG_CITED_FACT_NOT_CONFIRMED` results on the second configuration affected **both** versions equally and are attributed to the harness reconstructing facts from the current database while replaying an older captured prompt payload. They are reported, not excluded. They are not evidence of a candidate regression, but they do mean the second configuration contributes no positive validation evidence.

Raw evidence: `backend/reports/qg_v7_prompt_reliability_20261207/` (`experiment.json`, per-case directories with provider responses and results).

---

## 7. Before-and-after yield; initial vs recovery

| Metric | Observed campaign (original, live workflow) | Controlled replay A | Controlled replay B |
|---|---:|---:|---:|
| Requested | 10 | 6 | 6 |
| Authorised/dispatched | 9 | 6 | 6 |
| Provider responses usable | 2 | 3 | 6 |
| Contract-validated | 2 | 1 | 4 |
| Persisted | 2 | 0 (by design) | 0 (by design) |
| **Initial generation yield** | **20%** | **16.7% validated (25% on primary cases)** | **66.7% validated (100% on primary cases)** |
| Round 1 recovery yield | 0 dispatches — blocked | not run | not run |
| Round 2 recovery yield | 0 dispatches — blocked | not run | not run |
| Final yield | 20% | not measured | not measured |

Initial generation is reported independently. The candidate’s improvement is an **initial generation** result on the affected configuration; it is not presented as proof that recovery improved.

---

## 8. Acceptance criteria

| Target | Result |
|---|---|
| Initial generation yield ≥80% | Met on affected configuration in controlled replay (4/4 = 100%); not met overall if the two second-config harness artefacts are counted (4/6 = 66.7%). |
| Final yield ≥90% after recovery | **Not demonstrated** — no recovery rounds in the experiment or original campaign. |
| Complete output schema compliance | All 6 B responses passed provider schema; 4/6 passed full project validation. No B response was truncated. |
| No accepted duplicates | No duplicate code was emitted or accepted in the experiment. |
| No accepted measurement violations | No accepted B question violated a measurement rule in the primary cases; second-config cases were rejected by both versions. |
| No unsupported business assumptions | Candidate contains no new factual content or authority; it cannot relax source binding. |
| No regression in existing questionnaire validation | Validation contract, workflow logic, question rows and published questionnaires were not changed; only the prompt key/fingerprint bound to new consent slots changed. |

---

## 9. Interim decision (superseded by the final decision in section 15)

**Provisionally adopted at that stage.** The owner provisionally accepted the experimental improvement; the reliability prompt B became the active prompt for both generation and consent-slot binding. A was retained unchanged for rollback. The later A/B/C comparison superseded this interim choice with C.

Rationale: on the affected business configuration the candidate changed initial-generation outcome from 1/4 valid to 4/4 valid without a single schema truncation, and it reduced output length in every paired completion. The improvement is targeted at a verified failure mode (output ceiling reached before JSON completion) and does not weaken validation.

Do **not** treat this as proof that all remaining QG failures are solved. The four timeouts, the O03 exact-offer hold, the missing Round-2 evidence and the second-config harness limitation remain.

---

## 9A. Provider timeout and concurrency decision (CP-04)

Inspected parameters: `provider_timeout_seconds() = 30`, `provider_max_tokens() = 4000`, `MAX_CONCURRENCY = 10` with 9 concurrent calls in the affected campaign, and `automatic_retries = False`.

Evidence:
- Campaign timeouts: 4 calls ended at 31.9–32.1 s with no HTTP status; 3 truncated calls reached the 4,000-token ceiling in 27.7–28.4 s; 2 successful calls took 18.1–25.1 s. The 30 s deadline was tight but not the sole cause of the shortfall.
- Controlled A/B was **sequential** (no nine-way concurrency) and still produced 3 timeouts on prompt A (30.8–44.4 s) while prompt B produced 0 timeouts and finished in 9.2–24.0 s. This isolates a prompt/output-verbosity effect without changing provider settings.
- Unknown outcomes are not silently retried: `qg_generation_status.read()` marks them `unresolved`, `qg_recovery.next_round()` stops with `UNRESOLVED_EXECUTION`, and an owner acknowledgement plus reconciliation is required before further spend. Single-use consent and budget reservations remain charged, so duplicate execution protection is preserved.

Decision: **do not change timeout or concurrency in this adoption.** The candidate prompt alone removed the observed timeouts in the controlled sample; changing 30 s and concurrency together would confound effects and is not justified before submission. If a later isolated change is needed, change only the per-call timeout (e.g. 30 → 45 s) with a separate paired run; keep `automatic_retries=False`, single-use consent, budget reservation and reconciliation unchanged.

---

## 10. Remaining limitations / future work

1. If latency remains a problem after adoption, evaluate one execution parameter at a time (preferably timeout alone) in a separate paired run. Do not combine a timeout change with a concurrency or output-ceiling change.
2. Add the exact rejection code to every recovery feedback message, including codes outside `_CORRECTABLE_VALIDATION`.
3. Investigate why recovery rounds are repeatedly skipped for `ASSESSMENT_BINDING_CHANGED`; no Round-2 corrective evidence exists.
4. Repair the second-config replay harness so full project validation uses the exact historical facts projection.
5. Repeat the A/B with more paired cases and an explicit recovery round before claiming a ≥90% final-yield target.

---

## 11. Rollback

To roll back from adopted C to the immediate prior prompt, set `PROMPT_KEY` in both `backend/src/sitewise/services/legacy_qg_generation.py` and `backend/src/sitewise/services/qg_v7_execution.py` to `QG_FIXED_OPTION_COMPACT_RELIABILITY_1`. To roll back further to the original, use `QG_FIXED_OPTION_COMPACT`. No data migration is needed: historical consent slots remain bound to their own fingerprints, and new slots must be prepared against whichever key is active.

The prompts remain registered as `QG_FIXED_OPTION_COMPACT` (`f423d636...`), `QG_FIXED_OPTION_COMPACT_RELIABILITY_1` (`f04e7a07...`) and `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1` (`5d3f3fb2...`). The two helper modules are compatibility/tooling views only.

---

## 12. Comparative A/B/C evaluation — scope and conditions

This section records the additional mandatory comparison that kept the investigation open after the interim B adoption. It compares:

- **A** — original active prompt.
- **B** — reliability candidate adopted earlier.
- **C** — B plus only the P05 questionnaire-quality guidance compatible with the individual `CompactFixedOptionCandidate` contract.

The bounded cloud run made **12 genuine TokenHarbor calls**: four captured cases × three prompt versions. Version order was rotated to reduce position bias (`A→B→C`, `B→C→A`, `C→A→B`, `C→B→A`). All arms used the same provider, model (`deepseek-v4.1-flash-1017`), temperature 0, `max_tokens=4000`, JSON-schema mode, 30-second timeout, output schema and user message. Per case, the A/B/C `user_message_sha256` values are identical and only `system_message_sha256` differs, so Adaptive Routing inputs and business facts were not altered. No question was persisted.

Instruction-level review and exact text differences are in `PROMPT_COMPARISON.md` and `prompt_diff.json`. P05's multi-question batch schema, `objectives` status rows, `segment_linkage`, O06 GAP state, P05 code-list field names and batch quota were not ported.

## 13. Comparative technical metrics (12 genuine calls)

| Metric | A original | B reliability | C P05 quality |
|---|---:|---:|---:|
| Provider attempts | 4 | 4 | 4 |
| Complete provider responses | 2/4 (50%) | 2/4 (50%) | **4/4 (100%)** |
| Contract-validated questions | 1/4 (25%) | 1/4 (25%) | **3/4 (75%)** |
| `finish_reason=length` / truncated | 2 | 1 | **0** |
| Timeout / unknown outcome | 0 | 1 | **0** |
| Production-validation rejection | 1 | 1 | 1 |
| Mean duration (s) | 23.56 | 23.08 | **17.73** |
| Mean completion tokens (complete calls) | 3,431.5 | 2,813.5 | **2,508.0** |
| Mean reasoning chars (complete calls) | 12,074.5 | 9,119.0 | **8,700.8** |
| Mean final JSON chars (complete calls) | 2,951.5 | 2,483.5 | **2,439.2** |

The single production-validation rejection in each arm was the same second-configuration harness limitation, `QG_CITED_FACT_NOT_CONFIRMED`, caused by replaying an older captured payload against the current facts projection. It is reported, not excluded. On the three low-yield cases alone, A and B each completed/validated **1/3**, while C completed/validated **3/3** with no truncation. Recovery rounds were not dispatched, so no recovery-yield claim is made from this experiment.

Raw evidence: `comparison_abc/comparison.json` and per-call provider responses/results.

## 14. Actual generated question comparison

`QUESTION_COMPARISON.md` contains all twelve actual results with objective, purpose, stem, complete option list, response format, construct, population, denominator, source refs, interpretation, limitations, validation result and rejection reason. `No usable response` is recorded where the provider failed.

Key findings:

- C produced usable, validated questions for O02 VALIDATION, O02 EXPLORATION and O05 VALIDATION. It kept abstention/uncertainty/refusal semantically separate (`NO_PREFERENCE`, `NOT_SURE`, `PREFER_NOT_TO_ANSWER`), whereas A and B used fewer non-substantive distinctions.
- B's one valid O05 question was sound but lacked an explicit refusal option and used `NONE_OF_THESE` ambiguously as “no dominant feature”.
- A's one valid O02 question was grounded and neutral but placed `NO_PREFERENCE` inside the substantive denominator without separate uncertainty/refusal options.
- For the second configuration's O01 case, all three versions emitted complete JSON but all were hard-rejected with `QG_CITED_FACT_NOT_CONFIRMED`. C's stem was closest to the P05 requirement (“stated interest”), but no O01 result contributes positive validation evidence.

## 15. Questionnaire quality rubric

`RUBRIC_SCORES.md` scores every case with the owner-specified weights: objective alignment 20%, construct correctness 15%, clarity/readability 15%, option quality 15%, grounding 10%, neutrality 10%, non-redundancy 5%, denominator consistency 5%, and validation/exploration alignment 5%. Each dimension is scored 0–5. Provider failures have no question to score; a production-validator rejection is a hard reject and receives 0 overall.

| Version | Mean over four cases | Mean on non-rejected questions |
|---|---:|---:|
| A | 21.25 | 85.00 |
| B | 21.75 | 87.00 |
| **C** | **72.00** | **96.00** |

C's three non-rejected questions scored 96 each. The only zero for C was the shared harness hard reject, not a C-specific quality failure.

## 16. Production adoption verification

`PRODUCTION_ADOPTION_TEST.md` and `production_adoption_test.json` record **PASS** for the candidate-C adoption checks:

- registry/fingerprint and integrity manifest;
- adopted prompt consistency in both execution services;
- consent-slot descriptor binding to C's version and fingerprint;
- production input construction and prompt-message hashes matching the cloud evidence in all four cases;
- real production validator accepting the three genuine C outputs;
- question-pool projection with denominator and non-substantive code arrays for expected-response selection;
- duplicate detection (same question duplicates, distinct O02/O05 question does not);
- recovery classification unchanged (`RECOVERABLE` for correctable validation, `RECONCILE_FIRST` for unknown outcome);
- a full `legacy_qg_generation.generate` replay using C, with receipt prompt version/hash and local readback;
- Adaptive Routing input parity: identical user-message hashes across A/B/C.

No assessment database row was written, no new provider call was made in this verification, and the isolated PostgreSQL test cluster was unavailable, so a live post-adoption campaign was not executed. These limits are explicit rather than hidden.

## 17. Final adoption decision

**C is adopted** as the active QG V7 prompt in both `legacy_qg_generation.py` and `qg_v7_execution.py`. The evidence justifies adoption over both A and B: C eliminated provider truncation in the bounded run, doubled complete/validated results, reduced latency and output length, scored highest on the questionnaire-quality rubric, and passed the production-pathway verification without changing schema, validation, persistence or Adaptive Routing inputs.

Rollback order:
1. Immediate rollback: `QG_FIXED_OPTION_COMPACT_RELIABILITY_1` (B).
2. Historical rollback: `QG_FIXED_OPTION_COMPACT` (A).

This decision does **not** claim that final yield after recovery is ≥90%, that the shared harness limitation is fixed, or that timeouts can never recur. Timeout and concurrency remain unchanged and must be evaluated one parameter at a time in a separate run if needed. The O03 `MISSING_EXACT_OFFER_TERMS` hold and all source-bound/abstention rules remain in force.

## 18. Focused regression evidence

Backend focused suite:

```text
SITEWISE_TEST_ISOLATION=off .venv/Scripts/python.exe -m pytest
  tests/project1/test_qg_prompt_adoption.py
  tests/project1/test_qg_fixed_options.py
  tests/test_qg_recovery.py
  tests/test_qg_budget_reservations.py -q
=> 115 passed, 5 failed
```

The five failures are all in `tests/project1/test_qg_fixed_options.py`: `QG_KNOWN_LEADING_WORDING` (two cases), `QG_FREE_TEXT_REQUESTED`, `QG_OPTION_REQUIRES_FREE_TEXT` and `QG_DOUBLE_BARRELLED_WORDING`. `git diff` confirms neither `qg_fixed_options.py` nor that test file was changed in this work. They are pre-existing validator wording gaps, not prompt-adoption regressions; changing the validator was outside the authorized scope.

Web focused suite:

```text
cd fyp_jaspr_web && dart test
  test/stage4_generation_report_test.dart
  test/core_routing_test.dart
  test/m2_guided_declaration_test.dart
=> 25 passed
```

The Stage 4 test now explicitly verifies that an initial partial campaign is `Partial`, a blocked recovery round is `Blocked`, a never-entered later round is `Not executed`, and no unexecuted round is shown as successful. Two stale admin-route assertions in `core_routing_test.dart` were corrected to the current `/admin/agents → /admin/users` navigation mapping; no application route changed.
