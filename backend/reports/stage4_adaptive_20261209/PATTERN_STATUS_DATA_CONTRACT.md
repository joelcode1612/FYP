# Adaptive Pattern Status — Authoritative Data Contract (B13)

**Owner of status correctness:** functional verification track
**Owner of layout, styling and presentation:** visual appearance agent (Agent A)
**Derivation module (functional):** `fyp_jaspr_web/lib/features/assessment/application/adaptive_pattern_status.dart`
**Presentation consumer:** `fyp_jaspr_web/lib/features/assessment/presentation/components/adaptive_pattern_rows.dart`
**Backend sources:** `GET …/routing-design/assessments/{id}/designs`, `GET …/execution-contract`

The panel calls `deriveAdaptivePatternStatus(...)` and renders the result. It
composes no status text of its own and decides no status of its own. A wrong
status is a derivation fault, not two places disagreeing.

**Revision 2026-12-10 (CP-04/CP-05/CP-06).** The derivation no longer returns
bare strings. Each pattern returns a semantic state plus a description, and
presentation reads the state. This section exists because the previous contract
allowed a consumer to compare the description to an English phrase — which is
exactly what made `Contract not read` render with the same "done" treatment as
`Adopted`.

---

## 1. Backend response fields this contract depends on

### 1.1 `GET /api/v1/routing-design/assessments/{id}/designs`

Each card keeps its existing fields. `provenance` carries structured transition
evidence on ADDITIONAL / INDEPENDENT_QUESTION cards:

```jsonc
"provenance": {
  "routing_effects": [
    { "question_id": "v7:<target uuid>", "effect": "ADMIT" }   // or WITHHOLD
  ],
  "logical_operator": "ALL",
  "conditions": [
    {
      "fact": "Q_<TOKEN>_C1",
      "kind": "ANSWER_OPTION",              // see the kind table below
      "question_id": "v7:<parent uuid>",    // present only for ANSWER_OPTION / DERIVED_FACT
      "option_index": 1,                    // present only for ANSWER_OPTION
      "code": "TAKEAWAY"                    // the exact runtime-compared code
    }
  ]
}
```

**Condition kinds.** Four are emitted today. The fourth was added after this
document was first written and is recorded here so a consumer does not have to
read the derivation module to learn the vocabulary.

| `kind` | Meaning | Fields that carry its semantics |
|---|---|---|
| `ANSWER_OPTION` | Resolved to the exact answer-option code the runtime compares (`AnswerCondition(parent, CONTAINS, code)`) | `question_id`, `option_index`, `code` |
| `ANSWER_OPTION_UNRESOLVED` | Answer-option shaped, but no codebook was supplied. The fact id is kept verbatim and never guessed | `fact` |
| `DERIVED_FACT` | A governed Boolean projection of one question's codebook. TRUE when any accepted answer code is in `codes` | `question_id`, `derived_fact_id`, `codes`, `operator` |
| `OTHER_FACT` | Not an answer-option fact and not a derived fact (legacy fixed fact) | `fact` |

`DERIVED_FACT` carries:

- `codes` — the set of answer codes that satisfy the fact. The set, not a single
  code, is its answer-condition semantics.
- `derived_fact_id` — the fact's own id, so two facts over the same question stay
  distinguishable.
- `operator` — e.g. `IS_TRUE`. Only an affirmative test may be read as an
  admission condition. `IS_FALSE` and anything unrecognised are **not** read as
  a negative branch: the fact is not "false" for a refusal or a cannot-judge
  answer, so treating it as one would invent a transition the runtime never makes.

Rules:
- Evidence never changes whether a card is `applied`; currentness remains the
  server's `is_current` verdict.
- A card that is not `applied`, is `test_only`, is an independent question, or is
  fixed-core produces no conditional-rule evidence at all.

### 1.2 `GET /api/v1/routing-design/assessments/{id}/execution-contract`

Additive fields, read from the **adoption ledger** (`routing_design_events`):

```jsonc
{
  "ready_set_policy_adopted": true,
  "adopted_terminal_policy_kinds": ["NORMAL_COMPLETE", "SCREEN_OUT"],
  "adopted_stopping_policy_id": "ALL_APPLICABLE_RESOLVED/1",
  "adopted_manifest_sha256": "…",
  "prepared_policy": { "manifest": { "terminal_policies": [ { "kind": "…" } ] } }
}
```

- `adopted_terminal_policy_kinds` is `[]` when nothing is adopted.
  `NORMAL_COMPLETE` is always compiled into a confirmed-pool design; the other
  kinds appear only when an owner adopted a terminal policy of that kind.
- A **prepared** manifest is never adoption evidence. It is used only to
  distinguish `Prepared — not adopted` from `Not present in this design yet`.
- **This route does not return `adaptive_patterns`.** No backend module computes
  a server-side pattern array; the array belonged to the excluded
  `adaptive_execution_policy.py` prototype. A client that reads
  `execution_contract.adaptive_patterns` will always get null. The five statuses
  are derived client-side, below.

### 1.3 Routing effect semantics (`provenance.routing_effects[].effect`)

`backend/src/sitewise/project1/routing_design_contract.py` defines
`EFFECTS = {'ADMIT', 'WITHHOLD'}`. The confirmed-design validator
(`routing_design_contract.py:475`) currently requires exactly one effect per
design and pins it to `ADMIT`, so a *confirmed* design cannot carry `WITHHOLD`
today. The frontend must not rely on that invariant holding:

| Stored value | Parsed as | P03 treatment |
|---|---|---|
| `ADMIT` | `RoutingEffect.admit` | Counted as an exclusion gate |
| `WITHHOLD` | `RoutingEffect.withhold` | **Not** counted. It hides a question when the predicate holds — the inverse of an exclusion gate |
| missing / empty / unrecognised | `RoutingEffect.unknown` | **Not** counted, and reported verbatim |

An unreadable effect is never absorbed into `ADMIT`. If no rule carries the
semantics P03 claims, P03 reports `unknown` with the reason rather than
asserting skip logic.

---

## 2. Status semantics (authoritative)

| Pattern | Evidence required for a positive status | Never inferred from |
|---|---|---|
| P01 Screen-out | `adopted_terminal_policy_kinds` contains `SCREEN_OUT` | prepared manifest, runtime capability, question wording |
| P02 Conditional branching | ≥1 applied conditional rule **and** ≥1 branch point: one parent question's distinct conditions gating ≥2 different downstream questions | applied-card counts, independent questions, test-only or stale cards |
| P03 Skip logic | ≥1 applied conditional rule whose routing effect is `ADMIT` | generic applied-design totals, `WITHHOLD` rules, unreadable effects |
| P04 Early completion | `adopted_terminal_policy_kinds` contains `EARLY_COMPLETE` | prepared manifest, engine branch existence |
| P05 Normal completion | adopted policy with `NORMAL_COMPLETE` + `adopted_stopping_policy_id` | `wholePoolReady` alone |

Additional rules:
- Confirmed independent questions are counted separately
  (`independentConfirmedCount`) and are **never** conditional rules.
- P02 is polarity-agnostic: a withholding rule still makes one answer lead
  somewhere a different answer does not, so branching counts every applied rule.
  P03 is the claim that depends on the effect.
- A failed contract read yields `unavailable` for P01/P04/P05 — never
  "not adopted", which the panel cannot stand behind.
- Stale rules (`applied: false`) and TEST ONLY cards never produce evidence.

---

## 3. The semantic model

`deriveAdaptivePatternStatus(...)` returns an `AdaptivePatternStatus` whose five
pattern fields are `AdaptivePatternStateView` — a **semantic state** plus a
**description**:

```dart
class AdaptivePatternStateView {
  final AdaptivePatternState state;   // authoritative for presentation
  final String description;           // for the reader only
}
```

### 3.1 States

| State | Means | Typical description |
|---|---|---|
| `adopted` | Named in the adoption ledger | `Adopted terminal policy for this questionnaire` |
| `applied` | Evidenced by the design cards | `Applied: N question gate(s) — …` |
| `prepared` | Present in a prepared manifest, not adopted | `Prepared — not adopted` |
| `validated` | A validated pool is ready; no terminal policy adopted | `Validated pool ready — terminal policy not adopted` |
| `notPresent` | Absent from the current design | `Not present in this design yet` |
| `notConfigured` | A policy is adopted, but it does not include this pattern | `Not part of the adopted policy` |
| `unavailable` | The evidence could not be read | `Contract not read` |
| `supportedOnly` | Runtime supports the pattern; this questionnaire does not use it | `Supported capability; pool not fully dispositioned yet` |
| `unknown` | Evidence exists that this build cannot classify | `Applied rules do not establish skip logic: …` |

### 3.2 Semantic state versus display text

**Display text must not determine application state.** No consumer may use
`startsWith()`, an exact English phrase, or any other text comparison to decide a
colour, chip or icon. The presentation layer maps the state through
`adaptivePatternTone(AdaptivePatternState)`, which switches exhaustively, so:

- a new state cannot silently inherit a "done" treatment;
- rewording a description cannot change a colour;
- an unknown state cannot default to completed.

Tone mapping (`adaptive_pattern_status.dart` → CSS class in
`adaptive_pattern_rows.dart`):

| State | Tone | CSS class | Meaning |
|---|---|---|---|
| `adopted`, `applied` | `done` | `is-done` (blue) | Claim stands on authoritative evidence |
| `prepared`, `unavailable`, `unknown` | `attention` | `is-warn` (amber) | Not in force, or the claim cannot be made |
| `validated`, `notPresent`, `notConfigured`, `supportedOnly` | `muted` | `is-muted` (grey) | Nothing to report |

`is-done` is never applied to a pattern the system merely supports. `prepared`
is deliberately amber: it is the state most likely to be misread as adopted.

---

## 4. Descriptions the UI may receive

Wording is **not** load-bearing — it is recorded so reviewers can recognise a
sentence and confirm it still matches its state. A change of wording is a
presentation change, not a contract change.

| Situation | Description | State |
|---|---|---|
| Adopted terminal | `Adopted terminal policy for this questionnaire` | `adopted` |
| Prepared only | `Prepared — not adopted` | `prepared` |
| Adopted, kind absent | `Not part of the adopted policy` | `notConfigured` |
| Pool ready, no adoption | `Validated pool ready — terminal policy not adopted` | `validated` |
| Nothing recorded | `Not present in this design yet` | `notPresent` |
| Contract unreadable | `Contract not read` | `unavailable` |
| No designs at all | `No design recorded` | `notPresent` |
| Rules, no branch | `Applied: N exclusion rule(s); no branch point — no single prerequisite question differentiates two downstream questions` | `applied` |
| Branch present | `Applied: N rule(s) with M branch point(s)` | `applied` |
| Skip gates | `Applied: N question gate(s) — non-applicable questions are excluded without removing required evidence` | `applied` |
| Skip gates with non-ADMIT rules | `… (K withholding rule(s) not counted here)` | `applied` |
| Rules that do not establish skip logic | `Applied rules do not establish skip logic: …` | `unknown` |
| P05 adopted | `Adopted policy — completes when all applicable mandatory evidence is resolved (STOPPING_ID)` | `adopted` |
| P05 pool only | `Pool fully dispositioned — execution policy not yet adopted` | `validated` |
| P05 capability | `Supported capability; pool not fully dispositioned yet` | `supportedOnly` |

Rows additionally rendered when applicable: `Confirmed independent questions`,
`Branch parents`. Both are rendered with the `applied` state so they carry the
`is-done` treatment without becoming pattern claims of their own.

---

## 5. Authoritative source per pattern

| Pattern | Authoritative field | Read from | Failure mode |
|---|---|---|---|
| P01 | `adopted_terminal_policy_kinds` contains `SCREEN_OUT` | `execution-contract` (adoption ledger) | `unavailable` |
| P02 | `designs[].provenance.conditions` + `routing_effects` on applied conditional cards | `designs` | `notPresent` when no design or no rule |
| P03 | The same rules, restricted to `effect == ADMIT` | `designs` | `unknown` when no rule carries that semantics |
| P04 | `adopted_terminal_policy_kinds` contains `EARLY_COMPLETE` | `execution-contract` (adoption ledger) | `unavailable` |
| P05 | `ready_set_policy_adopted` + `NORMAL_COMPLETE` + `adopted_stopping_policy_id` | `execution-contract` (adoption ledger) | `unavailable` |

---

## 6. Coordination rules (shared files)

- `adaptive_pattern_status.dart` — functional track only. Status vocabulary,
  effect parsing and tone mapping live here.
- `adaptive_pattern_rows.dart` — owns the row composition and the tone→CSS-class
  mapping. Extracted from the panel so a render test drives the same path the UI
  uses; it must not add a status rule of its own.
- `stage4_adaptive_routing_panel.dart` — functional track owns `_patternStatus`'s
  body, `_recovery` and their imports; visual agent owns everything else in the
  file. Do not rewrite the whole file; edit in place.
- `stage_four_question_development.dart` — visual agent only (functional track
  does not edit it).
- If the visual agent needs a new row or different label, change the derivation
  module's returned fields, not the panel's composition.

---

## 7. Related contract

Adaptive Routing recovery disclosure is a separate read-only surface, documented
in `fyp_jaspr_web/lib/features/assessment/application/adaptive_recovery_status.dart`.
It reads `recovery_required`, `recovery_path`, `outdated_result_count` and
`adaptive_execution_state.outdated[].category` from
`GET …/confirmed-pool-input`. It is not a pattern status and must not be merged
into P01–P05: a recovery requirement is a property of the last AR evaluation,
not of the questionnaire design.
