# CP-R10 — F08 development-specific report UI

Session: `REPORT-MODULE-PRODUCTION-INTEGRATION-V1`
Baseline: `test_V5` = `0457b93522a49a751cca45e8b3c669b60a5c968f` (branch `merge_jed_branch_2`)
Scope: the synthetic Q01 demonstration inside the entrepreneur-facing report.
One Dart file changed; no backend change; no new dependency.

---

## 1. The defect F08 names

`assessment_report_view.dart` built a synthetic Q01 distribution with the
report's own layout — a card head, the shared `ChartSpecView`, and prose — from a
widget parameter `q01Preview`, appended into the questionnaire section beside R03.
That is **synthetic evidence rendered inside an entrepreneur-facing view**.

Two facts defined the exposure at the start of this checkpoint:

1. the parameter is `null` at its one live call site
   (`assessment_workspace_page.dart`, Round 25 removed the mount), so the section
   was already inert in the product; but
2. the *only* thing preventing it was that one caller passing `null`. The widget
   itself rendered whenever `q01Preview != null`:

   ```dart
   if (q01Preview != null) ..._q01PreviewSection(q01Preview!),
   ```

A future caller — a new route, a test harness, a refactor — that handed in a
fixture would draw synthetic bars in a real report with nothing to stop it. The
audit calls this `DEFECT (F08)`; the safe state is not "the caller happens to pass
`null`" but "the widget refuses".

## 2. The boundary that already existed

`synthetic_preview_gate.dart` is a strict three-condition gate:

* **compile time** — `--dart-define=SITEWISE_SYNTHETIC_PREVIEW=true`, default
  `false`, so a normal `jaspr build` compiles the branch out;
* **build environment** — `SITEWISE_BUILD_ENV=development`, and not
  `dart.vm.product`;
* **runtime origin** — the page is served from a local development host
  (`localhost`, `127.0.0.1`, `::1`).

It exposes a pure decision function `syntheticPreviewAllowed({requested,
developmentBuild, productionBuild, host})` and a runtime getter
`syntheticPreviewEnabled`. The report view already imported this module and used
it for the synthetic **explanation** cards; it did not use it for the Q01
**chart** section.

## 3. The correction

**File:** `fyp_jaspr_web/lib/features/assessment/presentation/pages/assessment_report_view.dart`

1. The call site now couples the fixture to the gate:

   ```dart
   if (q01Preview != null && syntheticPreviewEnabled)
     ..._q01PreviewSection(q01Preview!),
   ```

2. The section refuses itself. The first statement of `_q01PreviewSection` is:

   ```dart
   if (!syntheticPreviewEnabled) return const [];
   ```

   so a direct invocation cannot bypass the boundary either. This is the
   difference between a caller convention and an enforced rule.

Both edits keep the existing behaviour — `q01Preview` is `null` in the product, so
nothing new renders — and close the leak a future caller could open. The gate
grants **no** measurement authority: the fixture's chart stays
`SYNTHETIC_PREVIEW_ONLY` with a `HELD` admission block, exactly as before.

## 4. Verification

**Static analysis.**

```
dart analyze lib test
→ No issues found!
```

**New test** `test/synthetic_preview_boundary_test.dart` — 6 tests:

* `syntheticPreviewAllowed` is true only on a local dev origin in an opted-in,
  non-product development build (`localhost`, `127.0.0.1`, `::1`);
* it defaults to closed (no flag, non-dev build, product build each refuse);
* a real hostname is inert even when the flag is present, and a look-alike
  (`localhost.example.com`) is refused;
* every condition is required;
* a source guard: the mount pairs the fixture with `syntheticPreviewEnabled`, and
  the section's first statement is the refusal guard.

**Full suite.**

```
dart test
→ 54 passed (was 48; +6), exit 0
```

This also closes the last outstanding item of CP-R00H (item #25).

## 5. Owner decisions

None. The gate already existed and was already adopted for the explanation cards;
this applies it to the Q01 section. No policy question is raised.

## 6. Verdict

**F08 — PASS (corrected and verified).** The synthetic Q01 demonstration renders
only inside the development boundary, enforced at the section, and every
condition of the boundary is covered by a test. `dart analyze lib test` is clean
and the full Dart suite passes.

## 7. Constraints respected

No new dependency. No production flag flipped. No synthetic data made
report-admissible. The gate remains a *visibility* decision only, never an
admission decision. The eight concurrent QG files are untouched.
