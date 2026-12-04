# CP-QG-SYNC implementation checkpoint

Baseline: actual merge_jed_branch_2 HEAD d2f65bfc71abed45c59502d82408bb9a31a11b4d, dirty local working tree preserved. Cached origin branch still lacks source-pool grouping; no fetch/reset/checkout was used.

## Proven active path

qg_generation_api.generateV7 → POST qg-v7/generate → API handler imports services.legacy_qg_generation.generate. Existing ThreadPoolExecutor/as_completed persists each individual result via qg_v7_store.persist and writes its result.json. The deactivated original V7 generator was not reactivated.

## Database and existing execution evidence

66 run rows,18 question rows. Latest campaign5715b9c4-d4d8-4e20-bf32-43e47a451bd7 requested5: three terminal EXECUTION_FAILED runs with provider HTTP503/PROVIDER_TEMPORARILY_UNAVAILABLE; O03 validation held MISSING_EXACT_OFFER_TERMS; another O03 intent held DISTINCT_MEASUREMENT_INTENT_NOT_DEFINED. Zero persisted questions. Preceding campaignd6a38cb7… persisted2; campaign67f2b31a… persisted5. Sixteen individual results across the latest three campaigns reconcile to committed run IDs and their exact saved question IDs. Rejected/failed output is not converted to a card.

## Corrections

- Bounded read-only synchronization (3-second intervals, at most40 cycles), no additional generate POST or consent mutation; binding and cancellation epoch guards; serialized candidate refresh; final refresh on success/refusal.
- Refresh saved questions control supports externally authorized generation recovery without provider execution.
- Deduplicate incoming candidate identities; update objective question counts; pool/count UI derives from refreshed list; preserve draft intended answers and local selections/deselections.
- Legacy candidate read failure no longer blocks successful V7 reads. If selection read fails, immutable questions remain visible through the stored-question API with selection disabled. If confirmed-pool read fails, candidate cards remain visible with eligibility disabled and no inferred confirmation. On total candidate failure, prior cards remain with a stale-data message and selection disabled.
- Generation-status readback populates progress counts instead of leaving restored completed runs at zero; corrected misleading sequential execution wording.
- Existing BCB source grouping, nested objectives, collapsible pools,footer selectors, compatibility guards and combined selection UI retained.

## Verification and limits

10 targeted frontend tests pass, including intended-answer recovery and a new refresh assertion preserving draft deselection. Analysis has no errors/warnings; four informational brace-style lints remain (two pre-existing). No paid calls/migrations/approval/publication/response writes. Existing execution replay proves persistence reconciliation, not a newly exercised paid execution. Full provider-in-flight browser observation cannot be performed without a new paid call and is not claimed.

Exact DB before rows: DATABASE_BEFORE.json. Artifact reconciliation: EXECUTION_RECONCILIATION.json and RECONCILED_RUNS_AND_QUESTIONS.json. Deployment and browser read-only acceptance to follow.
## Deployed acceptance

Latest Jaspr release build passed and its JavaScript was deployed to backend/var/e2e/frontend. HTTP8090 served bytes exactly match the build: SHA256 e255f4c57f457d5107c9c59cdae145f361873a5e1b1b3564109bf952ac2d0f52.

Signed-in Chrome actual Stage4 reloaded successfully:18 questions, current source pool7, historical source pool11. Clicked Refresh saved questions; no alerts, current pool remained expanded and historical pool collapsed. Owner selection remained10 before/after refresh; last persisted confirmation shown9. These live owner states supersede the earlier seven-confirmation checkpoint; no selection/confirmation action was performed by this verification. Seven visible cards each retained one footer selector. Latest completed generation status restored0 generated/3 dispatched failures.

Final DB readback:18 questions before/after, exact same question-ID set;66 runs. See DATABASE_AFTER.json and DEPLOYMENT_READBACK.json. No generation, consent, approval, publication or respondent mutation was dispatched by this task.

Browser verification covers authoritative reload and read-only refresh, not a fresh in-flight provider campaign. Partial-arrival polling is implemented and guarded but cannot be demonstrated with a new paid execution under current authorization. Candidate-read fallback branches are code-reviewed; the targeted tests exercise notifier stale-card recovery, not every real HTTP failure permutation.
