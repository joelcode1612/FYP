# Answer-option label contract — frontend → backend

Status: **open request, presentation only.** No backend change is required for
the UI to work; this records what the frontend consumes today and the one field
that would remove its last guess.

Owner of this file: frontend (Stage 4 Adaptive Design presentation).
Recipient: the adaptive/functional track.

## What the frontend already does

`AdaptiveDesignCards` renders a conditional follow-up from
`designs[].provenance.conditions`, which the backend resolves per condition:

```json
{"fact": "Q06_ANSWER", "kind": "ANSWER_OPTION",
 "question_id": "v7:<row id>", "option_index": 0, "code": "ACCEPT"}
```

For `kind == "ANSWER_OPTION"` it turns `question_id` + `code` into a sentence:

> Withheld when «No» of *Do you accept this offer?* — … is not asked.

Both human-readable parts are read from `designs[].question_details`, which is
the only authoritative source for them:

```json
{"question_id": "v7:<row id>", "wording": "…", "question_version": "…",
 "options": [{"code": "YES", "label": "Yes", "exclusive": false}]}
```

The lookup is built across **every** design in the response, not just the card
being rendered, because the gating question normally belongs to a different
design than the one it gates. No label is composed, translated or truncated.

## The one gap

`question_details` is only populated for the questions listed in each card's own
`questions` array (`project1_routing_design.py`, the `question_details`
assignment). A condition can name a source question that no card lists — for
example an un-routed question, or a question outside the confirmed pool slice
that produced designs.

In that case the frontend cannot resolve the label and states so explicitly:

> Withheld when «option C2 (label not recorded)» of v7:9f2c… — … is not asked.

That is honest, but it is the only place the presentation still shows a machine
identifier to the owner.

## Requested (optional) field

Either of these closes it, and neither changes routing semantics:

1. **On the condition** — add the resolved label alongside the code, so the
   evidence carries its own display text:

   ```json
   {"fact": "Q06_ANSWER", "kind": "ANSWER_OPTION",
    "question_id": "v7:<row id>", "option_index": 0, "code": "ACCEPT",
    "question_wording": "Do you accept this offer?",
    "option_label": "Yes, I accept"}
   ```

2. **Or on the response** — add a top-level `questions` map for every question
   referenced by any condition, in the same shape as `question_details`, so the
   frontend's existing lookup finds it without per-card population.

Option 1 is preferred: the label then travels with the evidence that needs it,
and a condition can never be displayed against a question whose wording has
drifted out of the payload.

## Explicitly not requested

- **Question numbers.** `question_id` carries no pool position, so the frontend
  shows the wording rather than inventing a `Q01` ordering. Optional and
  deferred; no schema change is wanted for it.
- **Blocker gap classification.** `assemble()` reports
  `RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED` with `available`, and the
  frontend reconstructs awaiting-review / awaiting-adoption / outdated from
  `/candidates`. Deferred — no new backend requirement is sought for a
  presentation distinction.

## Frontend behaviour that must not regress

- An unresolved condition (`kind == "ANSWER_OPTION_UNRESOLVED"`) is reported as
  unresolved, never as an option.
- A card with no resolved condition renders no conditional row at all.
- A code with no recorded label renders `option <code> (label not recorded)`
  and is never presented as though the code were the label.
