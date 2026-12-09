# Adaptive Pattern Status — Authoritative Data Contract (B13)

**Owner of status correctness:** functional verification track
**Owner of layout, styling and presentation:** visual appearance agent (Agent A)
**Derivation module (functional):** `fyp_jaspr_web/lib/features/assessment/application/adaptive_pattern_status.dart`
**Backend sources:** `GET …/routing-design/assessments/{id}/designs`, `GET …/execution-contract`

The panel calls `deriveAdaptivePatternStatus(...)` and renders the returned strings
verbatim. It composes no status text of its own. A wrong status is a derivation
fault, not two places disagreeing.

---

## 1. Backend response fields this contract depends on

### 1.1 `GET /api/v1/routing-design/assessments/{id}/designs`

Each card keeps its existing fields. `provenance` now additionally carries
structured transition evidence on ADDITIONAL / INDEPENDENT_QUESTION cards:

```jsonc
"provenance": {
  "routing_effects": [
    { "question_id": "v7:<uuid>", "effect": "ADMIT" }   // or WITHHOLD
  ],
  "logical_operator": "ALL",
  "conditions": [
    {
      "fact": "Q_<TOKEN>_C1",
      "kind": "ANSWER_OPTION",              // ANSWER_OPTION | ANSWER_OPTION_UNRESOLVED | OTHER_FACT
      "question_id": "v7:<parent uuid>",    // present only for ANSWER_OPTION
      "option_index": 1,                    // present only for ANSWER_OPTION
      "code": "TAKEAWAY"                    // the exact runtime-compared code
    }
  ]
}
```

Rules:
- `ANSWER_OPTION` means the condition was resolved to the exact answer-option
  code the runtime compares (`AnswerCondition(parent, CONTAINS, code)`).
- `ANSWER_OPTION_UNRESOLVED` means answer-option shaped but no codebook was
  supplied — the fact id is kept verbatim; never guessed.
- `OTHER_FACT` means not an answer-option fact (legacy fixed fact or governed
  derived Boolean fact).
- Evidence never changes whether a card is `applied`; currentness remains the
  server's `is_current` verdict.

### 1.2 `GET /api/v1/routing-design/assessments/{id}/execution-contract`

New additive fields, read from the **adoption ledger** (`routing_design_events`):

```jsonc
{
  "ready_set_policy_adopted": true,
  "adopted_terminal_policy_kinds": ["NORMAL_COMPLETE", "SCREEN_OUT"],
  "adopted_stopping_policy_id": "ALL_APPLICABLE_RESOLVED/1",
  "adopted_manifest_sha256": "…"
}
```

- `adopted_terminal_policy_kinds` is `[]` when nothing is adopted.
  `NORMAL_COMPLETE` is always compiled into a confirmed-pool design; the other
  kinds appear only when an owner adopted a terminal policy of that kind.
- A **prepared** manifest is never adoption evidence. `preparedPolicy` is used
  only to render "Prepared — not adopted".

---

## 2. Status semantics (authoritative)

| Pattern | Evidence required for a positive status | Never inferred from |
|---|---|---|
| P01 Screen-out | `adopted_terminal_policy_kinds` contains `SCREEN_OUT` | prepared manifest, runtime capability, question wording |
| P02 Conditional branching | ≥1 applied conditional rule **and** ≥1 branch point: one parent question's answer options gating ≥2 different downstream questions | applied-card counts, independent questions, test-only or stale cards |
| P03 Skip logic | ≥1 applied conditional rule (each is an exclusion gate: gated question not asked when the predicate fails) | generic applied-design totals |
| P04 Early completion | `adopted_terminal_policy_kinds` contains `EARLY_COMPLETE` | prepared manifest, engine branch existence |
| P05 Normal completion | adopted policy with `NORMAL_COMPLETE` + `adopted_stopping_policy_id` | `wholePoolReady` alone (that reads "Pool fully dispositioned — execution policy not yet adopted") |

Additional rules:
- Confirmed independent questions are counted separately
  (`independentConfirmedCount`) and are **never** conditional rules.
- A failed contract read yields `Contract not read` for P01/P04/P05 — never
  "not adopted", which the panel cannot stand behind.
- Stale rules (`applied: false`) and TEST ONLY cards never produce evidence.

---

## 3. Strings the UI may receive (stable wording)

| Situation | String |
|---|---|
| Adopted terminal | `Adopted terminal policy for this questionnaire` |
| Prepared only | `Prepared — not adopted` |
| Adopted, kind absent | `Not part of the adopted policy` |
| Pool ready, no adoption | `Validated pool ready — terminal policy not adopted` |
| Nothing recorded | `Not present in this design yet` |
| Contract unreadable | `Contract not read` |
| No designs at all | `No design recorded` |
| Rules but no branch | `Applied: N exclusion rule(s); no answer-option branch point — …` |
| Branch present | `Applied: N rule(s) with M answer-option branch point(s)` |
| Skip gates | `Applied: N question gate(s) — non-applicable questions are excluded without removing required evidence` |
| P05 adopted | `Adopted policy — completes when all applicable mandatory evidence is resolved (STOPPING_ID)` |
| P05 pool only | `Pool fully dispositioned — execution policy not yet adopted` |
| P05 capability | `Supported capability; pool not fully dispositioned yet` |

Rows additionally rendered when applicable: `Confirmed independent questions`,
`Branch parents`.

---

## 4. Coordination rules (shared files)

- `stage4_adaptive_routing_panel.dart` — functional track owns
  `_patternStatus`'s body and its import; visual agent owns everything else in
  the file. Do not rewrite the whole file; edit in place.
- `adaptive_pattern_status.dart` — functional track only.
- `stage_four_question_development.dart` — visual agent only (functional track
  does not edit it).
- If the visual agent needs a new row or different label, change the derivation
  module's returned fields, not the panel's composition.
