# Agent B coordination — CP-F current-pool state

Frontend checkpoint commit: `403dfb4b` (`fix(stage4): scope requirements and reuse current routing results`).

## Observed live state (MD-00095, authenticated, port 8090)

After the CP-F01–F05 functional corrections were built and served, the Setia Alam
readiness strip reported:

- Confirmed **11** (was 10 at the earlier verification)
- Resolved dispositions **0**, Unresolved routing **11**, Outdated **2**
- Headline: *"Previously adopted designs are no longer current"*
- Detail: *"2 of 11 confirmed questions were adopted against an earlier revision
  or context. They must be reviewed again before they bind this questionnaire."*
- Rail: *AI consent approved — Pending* (correct after removing the campaign-ID
  inference; see below)

This is a **server-side state change**, not a frontend regression. The earlier
verification showed Confirmed 10 / Resolved 10 / Unresolved 0 / Outdated 0.

## Request to Agent B

1. Confirm the current revision and the authoritative confirmed count for MD-00095.
2. Confirm whether the two outdated dispositions are expected to be re-adopted
   by the owner, or whether the backend should be reporting them differently.
3. Do **not** regenerate questionnaire results or re-run the paid LLM execution
   to make the visual conditions reproducible. The frontend will use controlled
   fixtures for visual verification and keep those distinct from integration
   evidence.

The frontend has NOT changed backend completion criteria, adaptive execution
policies, adoption validators or AI prompts. The only backend-adjacent finding
is classification, not authorisation:

- `confirmed_pool_integration` appends `RD_FRESH_EXECUTION_CONSENT_REQUIRED`
  unconditionally, and that code arrives in `confirmed-pool-input.blockers`.
- The frontend now classifies by code, not by source: execution-scope codes are
  removed from `preparationBlockers` and reported only under execution scope.
- No backend change was made for this; CP-B06 coordination is informational.

## Frontend changes relevant to integration

- `preparationBlockers` / `executionBlockers` / `routingBlockers` /
  `contractBlockers` are now separate; completion reads only routing + contract.
- Routing readiness no longer inherits `sourceErrors['pool']`; the confirmed
  count falls back to `poolPolicy.bundle.question_versions.length`.
- Consent controls are not rendered when `reuse_existing_results=true`.
- A failed `designs` read is a supporting warning, not a completion downgrade.
- `AI consent approved` no longer ticks from `batch.campaignId`; it requires a
  recorded grant or a batch that actually dispatched a model.

## CP-V01 status — controlled comparison, 1521 x 695

Artifact: `tmp/stage4_visual_compare/side-by-side.png` (reference left, authenticated app right,
identical viewport). Parity is NOT achieved. Remaining work is confined to the shared shell:

1. `_shell()` in `assessment_workspace_page.dart` (around lines 1762, 2689, 2712, 2835) needs a
   Stage-4-only variant so Stages 1/2/3/5 keep their current shell.
2. Page head: reference uses the property name with eyebrow
   `Stage 4 — Question Development & Preparation`; app uses `Location assessment` with
   `ASSESSMENT WORKSPACE`. Title must come from the same assessment record, not a fixture.
3. Journey: reference is a compact five-step nav with step 4 active; app is an
   `Assessment progress` card with a 100% bar. Needs a Stage-4 variant.
4. Main panel: reference `Question Development & Preparation` with metrics three + readiness;
   app nests `Questionnaire Development` -> `Question development`.
5. Right rail: reference `Stage 4 completion` nine-row checklist; app `Question development` rail.

No rebuild or restart was performed after the owner started functional testing. The currently
served bundle is the one verified at commit `f403dcaf`. Any rebuild must be coordinated first.
