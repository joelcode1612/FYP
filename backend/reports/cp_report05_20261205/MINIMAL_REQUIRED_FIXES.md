# Minimal required fixes — CP15 correction

Audit date: 2026-12-05. This file previously recommended a respondent-time 15-question presentation guard in `CustomerQuestionnaireService.present()`. That recommendation was based on a misreading of the owner requirement and is **withdrawn**.

## Corrected owner requirement

The maximum of 15 applies to the **authoritative confirmed questionnaire pool**, not to each respondent journey:

- count eligible fixed and AI-generated questions together;
- allow fewer than 15 when applicable measurement requirements are satisfied;
- do not force exactly 15;
- preserve the 13 fixed question definitions as catalogue entries without automatically including all of them;
- do not silently truncate or drop required measurements;
- let existing adaptive routing produce shorter, different respondent journeys.

See `CP15_QUESTIONNAIRE_QUANTITY_CONTROL.md` for the implemented control and `CP15_CODEX_HANDOVER.md` for remaining CP12–CP14 dependencies.

## Actually implemented correction

| Finding | Classification | Action taken |
| --- | --- | --- |
| Existing 10/15/20 values were selection targets, not enforced maximums | CONFIRMED | Added an explicit owner maximum of 15 at the authoritative backend boundary |
| A pool over 15 could reach routing/release | FIXED | `confirmed_question_pool.build`, `v7_question_selection.record`, `v7_question_selection.confirm_pool`, `routing_design_context.build_confirmed_pool_context` and `dynamic_cq_release::{build,verify}` now refuse with `CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED` |
| Need an exact conflict rather than silent truncation | FIXED | Refusal detail reports count, fixed/generated split, every question ID and the blocked downstream stages |
| Respondent-time counter / presentation budget | NOT REQUESTED | Explicitly not implemented; existing adaptive routing remains the only journey-length mechanism |

No new schema, provider call, routing engine, EGD-CS generator, consent mechanism or Stage 5 preparation UI was added.

## Previous recommendation status

`CustomerQuestionnaireService.present()` was **not** changed for CP15. A per-respondent cap would contradict the owner decision and is excluded by the CP15 scope freeze.
