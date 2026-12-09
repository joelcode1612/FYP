# SiteWise Stage 4 — final design reference

Open `stage4.html` with `stage4.css` and `stage4.js` in the same directory. No server is required. The selector above the SiteWise header is an offline preview aid, not a proposed production feature. The default view expands all three sections, matching the selected completed example.

**Do not deploy the fixture script.** All numerical data, state transitions and controls in the preview are illustrative. This is a visual implementation reference, not a live application or a replacement for Jaspr. The reference uses reported Setia Alam revision 14 counts, not the user's current live assessment. Unavailable question wording and historical provenance are explicitly omitted. The reference does not claim to resolve customer-side fielding or the EGD-CS unresolved-applicability journeys.

## Integration target

Remote reference: `joelcode1612/FYP`, `merge_jed_branch_2`, commit `1ebb28814ad68a8b899e4ca745938da25c5979e6` (`fix:adaptive design ui_v3 add dialog`). Reconcile with the latest local and remote commits before implementation. No repository changes have been made by generating these files.

Reuse the existing `stage_four_question_development.dart`, `stage4_adaptive_routing_panel.dart`, `stage4_section_status.dart`, `stage4_adaptive_routing_notifier.dart`, `stage4_adaptive_routing_api.dart` and `sitewise_stage4_question_development.css`. The reference CSS is standalone; adapt scoped rules and existing theme tokens rather than replacing the application's global styles. Keep existing research objective selection, QG controls, expected responses, recovery, candidate cards and per-candidate decisions; the question section here demonstrates the unified confirmed-list presentation only. The completion checklist is illustrative; retain the actual readiness checklist and server gate.

## Existing authoritative sources

Paths relative to `/api/v1/routing-design/assessments/{assessment_id}`:

| Existing response | Purpose |
|---|---|
| GET `/confirmed-pool-input` | Current context, `reuse_existing_results`, confirmed count, outdated results |
| GET `/confirmed-pool-execution` | Exact disclosure, `ready_for_consent`, manifest hash; execution scope only |
| GET `/candidates` | Current review and adoption actions |
| GET `/designs` | Supporting design cards; not completion authority |
| GET `/confirmed-pool-policy` | `ready=true`, empty blockers, current valid bindings |
| GET `/execution-contract` | Current EGD-CS adoption, manifest, mode, blockers, pattern evidence |
| GET `/execution-policy/draft` | Exact policy and evidence review |

Retain the existing consent/grant and execution operations, individual candidate decisions, and EGD-CS preview/prepare/adopt operations. Do not add new endpoints, new status enums, or automatic provider calls. Do not treat a preview refusal to repeat current AR results as a completion blocker. The backend's unconditionally appended fresh-consent code is scoped to a new dispatch, not adoption completion. Preserve legitimate fresh authorization when required. Derive completion from current bindings and authoritative successful readback; never use simulated values from `stage4.js`. A supporting read error must not erase independent current completion. A failed authoritative read must not display cached completion as verified. Keep the existing server-authoritative Continue gate separate from the section indicators.

The design is based on the previously inspected source and the supplied acceptance report. Responsive and fixture behaviour tests cover only the offline reference, not integration into the real app or production build.
