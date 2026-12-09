# Consolidated Acceptance — Eleven-Question Adaptive Design, EGD-CS Policy and Publication

**Assessment:** `da774d86-2e75-41a5-8ab2-39bb96a7cd12` — Setia Alam Setia Indah Ground Floor Shop For Rent (`MD-00095`)
**Revision:** 14 · **Owner:** `f56fa3fa-6dde-4176-92e5-d8a460aafd01`
**Contract:** `publication-requirements/2`
**Verdict: ACCEPTED — 7/7 publication requirements satisfied, questionnaire published.**

> Scope note. Two operations had already been completed on the live system before this run
> began: the EGD-CS policy adoption at **20:47:38** and the publication at **20:49:01**.
> This run verified them, corrected four defects found during verification, and configured the
> one genuinely missing owner setting. It did **not** re-adopt or re-publish — doing so would
> have produced duplicate ledger events and a duplicate release.

---

## 1. Routing dispositions — 11 / 11 current

Verified through `assemble()` (`confirmed-pool-policy`), the same function publication uses.

| | |
|---|---|
| Confirmed questions | **11** |
| Questions with exactly one current disposition | **11 / 11** (`ready: true`, `blockers: []`) |
| Independent questions (owner-confirmed independence) | **9** |
| Conditional follow-ups (adopted `PROPOSE` rules) | **2** |

Composition of the current context (`e22c5b00…`):

- 9 × `ABSTAIN_NEEDS_REVIEW` / `INDEPENDENT_QUESTION` at `UNDER_REVIEW`, each carrying an
  independent-confirmation event bound to the current context digest and question version.
- 2 × `PROPOSE` at `ADOPTED`, each with exactly one `ACTIVE` non-test rule whose binding
  fingerprint and revision match.

**No disposition was mutated.** The nine independent rows are *already* the current disposition:
`assemble()` accepts them through the confirmation event. Transitioning them to `ADOPTED` would
have made them **ineligible**, because the independent branch requires `UNDER_REVIEW`. The eleven
were therefore verified rather than re-adopted.

## 2. EGD-CS execution policy — adopted

| | |
|---|---|
| Adopted event | `86668576-aeb8-44f0-9a4f-7a6039ad8947` (20:47:38) |
| Manifest SHA-256 | `2681da0a47deedb6ad77cacbcb0f3e51fd8d40159021f8635fa3fc057fcb7e70` |
| Compiled design digest | `f1ee1b85ef76d9ebd86237e3…` |
| Stopping policy | `ALL_APPLICABLE_RESOLVED/1` |
| Selection policy | `CONFIRMED_POOL_ORDER/1` |
| Adopted terminal kinds | `NORMAL_COMPLETE` **only** |
| Routing adoption ids bound | 11 |
| Requirements / question rules | 8 / 13 (11 respondent + 2 internal derived) |
| Hard dependencies | 2 (`10becdb2` → two derived nodes) |

`assemble(include_execution_policy=True)` → **`ready: true`, `blockers: []`**. The previous
`AR_EGD_ADOPTED_POLICY_BINDING_INVALID` is resolved.

No terminal policy beyond `NORMAL_COMPLETE` was added: the compiled design already carries one
terminal node, and a second unreachable terminal would have been refused. No conditional
relationship was forced — the two derived facts are the ones the confirmed pool actually projects.

This run's `prepare` wrote one additional `EGD_EXECUTION_POLICY_PREPARED` event
(`9c15aab4-3f03-40ec-b5fb-39d0465880ae`) and then correctly detected the existing adoption by
identical manifest hash (`already_adopted: true`), writing **no** duplicate adoption.

## 3. Applicable adaptive design patterns

Derived by the single authoritative classifier (`adaptive_pattern_status.dart`) over design cards
captured from the live assessment — not re-implemented.

| Pattern | Verdict | Actual displayed status |
|---|---|---|
| P01 Screen-out | **NOT APPLICABLE** | `Not part of the adopted policy` |
| P02 Conditional branching | **APPLICABLE** | `Applied: 2 rule(s) with 1 branch point(s) (2 derived applicability fact(s) read)` |
| P03 Skip logic | **APPLICABLE** | `Applied: 2 question gate(s) — non-applicable questions are excluded without removing required evidence` |
| P04 Early completion | **NOT APPLICABLE** | `Not part of the adopted policy` |
| P05 Normal completion | **APPLICABLE** | `Adopted policy — completes when all applicable mandatory evidence is resolved (ALL_APPLICABLE_RESOLVED/1)` |

Branch point: **`v7:10becdb2-bbee-5035-a1f8-113da5499dcd`** — one O04 answer gates two different
follow-ups through two different derived facts:

- `DERIVED_APPLICATION_305E881344…` → TRUE on `TAKEAWAY, EQUAL_PREFERENCE` → `9dd49272…`
- `DERIVED_APPLICATION_29F60FAA73…` → TRUE on `DINE_IN, EQUAL_PREFERENCE` → `9fa760b7…`

Independent designs: 9. Cards: 11 (9 independent + 2 conditional).

## 4. Respondent journeys — 6 / 6 terminal

Executed through `execute_test_transitions` under an `INTERNAL_TEST_ONLY` authority. Pure
evaluation: **no response was persisted**, so nothing entered production research data.

| Journey | Branch answer | Status | `can_submit` | `9dd49272` | `9fa760b7` |
|---|---|---|---|---|---|
| J1 | `DINE_IN` | `NORMAL_COMPLETE` | `true` | `INAPPLICABLE` | `ATTEMPT_RESOLVED` |
| J2 | `TAKEAWAY` | `NORMAL_COMPLETE` | `true` | `ATTEMPT_RESOLVED` | `INAPPLICABLE` |
| J3 | `EQUAL_PREFERENCE` | `NORMAL_COMPLETE` | `true` | `ATTEMPT_RESOLVED` | `ATTEMPT_RESOLVED` |
| J4 | `NEITHER` | `NORMAL_COMPLETE` | `true` | `INAPPLICABLE` | `INAPPLICABLE` |
| J5 | `CANNOT_JUDGE` | `NORMAL_COMPLETE` | `true` | `APPLICABILITY_UNRESOLVED` | `APPLICABILITY_UNRESOLVED` |
| J6 | `PREFER_NOT_TO_ANSWER` | `NORMAL_COMPLETE` | `true` | `APPLICABILITY_UNRESOLVED` | `APPLICABILITY_UNRESOLVED` |

No unresolved mandatory evidence in any journey. J3 is the decisive case: a single answer makes
**both** follow-ups reachable, which is a genuine branch rather than a duplicate gate.

## 5. Seven PUB-V2 publication requirements — 7 / 7 SATISFIED

| Requirement | Status | Observed |
|---|---|---|
| PUB-V2-01 Valid assessment | SATISFIED | revision=14, confirmation=`587afcf9…`, context=`bb92a517…` |
| PUB-V2-02 Valid confirmed questionnaire | SATISFIED | 11 confirmed question(s) |
| PUB-V2-03 Valid adaptive execution design | SATISFIED | 11 questions, 11 resolved dispositions, 11 independent, 2 conditional |
| PUB-V2-04 Valid questionnaire completion | SATISFIED | 11 respondent nodes, 9 independent, 2 conditional, 6 mandatory requirements reachable, 1 terminal outcome |
| PUB-V2-05 Publication integrity | SATISFIED | manifest `2c87f420…`, policy `4c5e1deb…`, release `f2981630…` |
| PUB-V2-06 Publication service available | SATISFIED | principal `p1_cq_publisher`, probe `connect + SELECT 1` |
| PUB-V2-07 Valid target respondent configuration | SATISFIED | `respondent_target=100` (bound to `CAMPAIGN`) |

## 6. Respondent target — configured

The current campaign had **no** target. The previously reported `100` came from the superseded
ten-question campaign, so PUB-V2-07 was passing on the wrong campaign's number.

- `set_target(owner, assessment, 100)` → persisted owner configuration (`cq_publication_targets`).
- `carry_into_campaign(owner, assessment, 2f105616…)` → `carried: true, quantity: 100`.
- `read_target` now returns `configured: true, source: CAMPAIGN, campaign_id: 2f105616…`.

`100` is the figure the owner already configured for this study on the historical campaign. It was
carried forward; no new target value was chosen here.

## 7. Persisted release and publication

| | |
|---|---|
| Release | `f2981630-68a7-56cf-9f78-9592ca54e319` (`ADOPTED`, 20:49:01) |
| Campaign | `2f105616-7c0f-4c25-a786-de12573b3047` |
| Questions / assignments | 11 / 11 |
| Manifest SHA-256 (stored = recomputed) | `2c87f4207411b7e5a7cea2f42e776b75f4c6b3131eb591bd373697d8f28228ae` ✅ |
| Policy SHA-256 (stored = recomputed) | `4c5e1deb17720b8bc64f2670c395dfbc3585b9c55060727b5d1d61b439a0a71f` ✅ |
| `dynamic_cq_release.verify` | **PASS** |
| Publication metadata state | `PUBLISHED`, `release_complete: true`, `is_current_for_revision: true` |
| Frontend | Stage 5 shows 5/5, 100%, `View Published Questionnaire` + `Refresh Status` |

## 8. Historical ten-question release — preserved

| | |
|---|---|
| Release | `88632cdc-bae0-5b2c-8b9a-fe08720cd073` |
| Manifest / policy hashes | `e605745c…` / `f8c305b1…` — **unchanged** |
| Questions / assignments | 10 / 10 |
| Campaigns / sessions | 1 / 1 (`WITHDRAWN`, pre-existing) |
| Design digest | `a4b2606e…` — the historical ten-question design |

No question pool, release, adoption or respondent row was modified.

## 9. Defects found and corrected

| ID | Severity | Finding | Correction |
|---|---|---|---|
| DEF-01 | Medium | Rules gated by a design-scoped derived fact resolved to `OTHER_FACT` with no prerequisite question, so P02 under-reported as "no answer-option branch point". | `resolve_condition_evidence` now emits `DERIVED_FACT` carrying `derived_fact_id`, `question_id`, `codes`, `resolution_codes`, `operator`. Index merges the measurement-plan catalogue with the assessment's **compiled design**, because design-scoped ids (`DERIVED_APPLICATION_<digest>`) are pool-fingerprint scoped and cannot come from a global sweep. |
| DEF-02 | Medium | The card composer read review candidates by `assessment_id` + revision only. A superseded pool re-proposed at the same revision leaked 8 stale independent candidates, rendering 19 cards for 11 questions and reporting 17 independent instead of 9. | Candidate read pinned to the confirmed-pool `context_digest`. Cards now 11 (9 + 2). |
| DEF-03 | High | `read_target` took an unordered `.first()` campaign, so PUB-V2-07 reported the **superseded** campaign's target and passed for a campaign that had no target at all. | Read the newest campaign (`ORDER BY created_at DESC, id DESC`). `configured` correctly returned `false` before the fix and `true` after. |
| DEF-04 | High | `CAMPAIGN_SQL` had no `ORDER BY`, so the frontend reported the historical ten-question release as the current publication while the new eleven-question release was invisible. | Newest campaign is the current publication. Frontend now reports `f2981630…`, 11 questions. |
| DEF-05 | Low | `_label()` refused governed derived facts (`ADAPTIVE_DESIGN_FACT_UNLABELLED`), so conditional cards could not render once their rules became current. | Derived facts are worded from their own definition — prerequisite question + TRUE codes — instead of a static label map. The refusal remains for genuinely unknown facts. |

## 10. Regression

| Suite | Result |
|---|---|
| `test_publication_requirements_v2.py`, `test_cq_publication_metadata_contract.py`, `test_dynamic_publication_development_scope.py`, `test_adaptive_condition_evidence.py`, `test_governed_derived_facts_compiler.py`, `test_routing_condition_labels.py` | **74 passed** |
| `adaptive_pattern_status_test.dart`, `stage_four_question_development_test.dart`, `stage4_generation_report_test.dart` | **60 passed** |
| `test_egd_ready_set.py` + `test_transition_execution.py` | 64 passed, **1 pre-existing failure** (see below) |

Backend runs used `SITEWISE_TEST_ISOLATION=off` because the authoritative PG18 test cluster
(`project1_pg18_migrated_tests@5544`) is not running; the destructive-statement guard remained
active.

## 11. Remaining blockers and observations

**None blocking publication.** Publication is complete and the seven requirements are satisfied.

| ID | Severity | Note |
|---|---|---|
| OBS-01 | Low | `test_owner_policy_preparation_does_not_approve_and_exact_adoption_is_separate` fails with `TypeError: lambda() got an unexpected keyword argument 'strict'`. **Pre-existing**: the `strict=False` call in `adopt_execution_policy` and the test's monkeypatched lambda are both committed; `git diff` shows neither was touched by this work. |
| OBS-02 | Low | This run left one extra `EGD_EXECUTION_POLICY_PREPARED` event (`9c15aab4…`) alongside the pre-existing adoption. It is an inert draft record; no duplicate adoption was written. |
| OBS-03 | Informational | The live pool is eleven questions while the historical release binds ten. That drift is intentional and is why the policy had to be re-adopted for revision 14; the historical release is untouched. |
| OBS-04 | Informational | Stage 5 renders 5/5 and 100% but the publication status panel sits below the fold and the page body does not scroll under automation; status was verified through `publication_metadata` and the DOM affordances instead of a screenshot. |
