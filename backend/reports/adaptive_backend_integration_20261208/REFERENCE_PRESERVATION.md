# Reference adaptive implementation preservation

Source worktree: `C:/Users/Lenovo/AndroidStudioProjects/FYP-adaptive-qg`
Source branch: `adaptive-aware-qg-prototype`
Source commit: `0baec68d4d57dd144553a492ddf5338172518c24`
Preservation time: 2026-12-08
Preservation method: byte-for-byte copy of the current working-tree files, including files that are untracked or have uncommitted modifications in the reference worktree.

This snapshot exists because a normal Git merge does not carry untracked/uncommitted files. It is evidence and rollback material only. It is not an active import path, not a second engine, and not a competing implementation.

## Integration scope from this snapshot

Approved for integration:

- `automated_measurement_planner.py`
- `questionnaire_measurement_plan.py`
- `adaptive_relationship_evaluation.py`
- `targeted_adaptive_recovery.py`
- `derived_applicability_facts.py`
- `adaptive_generation_context.py`
- `adaptive_full_pool_ar.py`
- adaptive-aware QG prompt registration and strict AR prompt registration
- the minimal runtime wiring needed for the existing application QG/AR services to use them

Preserved but not integrated in this phase:

- `adaptive_execution_policy.py` and the `prepare-adaptive` endpoint: P01/P04 projection is explicitly excluded until independent acceptance.
- historical experiment tools and assessment-specific evidence bridges
- prototype-only frontend panels from the earlier UI line
- isolated reconciliation migrations: no database change is authorized by this snapshot

## File inventory (SHA-256)

```text
e88bc74ccc5137debad3a3194d5761f55f71037d80e1d10659235176a68a52c3  backend/migrations/proposed/20261208_01_adaptive_prompt_version_length.sql
be1f48a10ca9b9e959d5d9b0510cb508c855c2b452430de980686828417a23b5  backend/migrations/proposed/20261208_01_adaptive_prompt_version_length_rollback.sql
fdaa82c2ff2a38b038eb4709ac8271fab4eb6b0d0f3b637ed269c7c817a60cb8  backend/migrations/proposed/20261208_02_fyp_assessment_schema_reconciliation.sql
3317de6fc4939d832233f0bc3b86d156ca3b6a6a4dca1bb526be15e213104bc0  backend/src/sitewise/api/v1/project1_routing_design.py
57901112379af575602f3c286cd5be1cab421f402e200b3c56d3675819eed4df  backend/src/sitewise/core/config.py
aa3ad2fd3aa9d957f8ca460e91daf6b4a4d70f91be0b9372dde8895738b54c5d  backend/src/sitewise/project1/adaptive_aware_ar_experiment.py
84821471ecbf8bf24934c418e7bfe7a373be5d924e8fa9c6887b890aca8ff0b2  backend/src/sitewise/project1/adaptive_aware_qg_experiment.py
c12683e90972bf50806b8505346e7099dadcb508b7f0623ea3236c7eaf4704ce  backend/src/sitewise/project1/adaptive_execution_policy.py
048567dde2b70924e79b2a581e72999abbc0d99c4c74707f8e0b7a02d0ea4b02  backend/src/sitewise/project1/adaptive_relationship_evaluation.py
e0441eb433d5c962b3c26dbc3af3ebfbffe7570b26b937624b3dd19bc83342d1  backend/src/sitewise/project1/automated_measurement_planner.py
f8ae39d9bc3a82b95ec4f19f6a459def0fd1cbe8e7e25c43f40942887dbbbce5  backend/src/sitewise/project1/derived_applicability_facts.py
5c32b2a316fdf910cf4543bbf916bf267c707633dd90840252a5691184c3acc0  backend/src/sitewise/project1/prompts.py
21f40a847bc309683d3cd8552656fe5eb6489a5adcb4e465d96d8ff9cf9e48bc  backend/src/sitewise/project1/questionnaire_measurement_plan.py
45997eaff9317d0467fb8162c34233e1223916ff23cf8bb6aef8fcb7b6d5c45a  backend/src/sitewise/project1/routing_design_cloud.py
192cc09039b14ba59261743f2376ff13fc0a7cebc9f7e7b2e6addee5d6ea250b  backend/src/sitewise/project1/routing_design_context.py
a3ef4a5bc14245874baa1c83137dc7fc43b8de74228bccd0af08e7090ed79077  backend/src/sitewise/project1/routing_design_contract.py
e29470075dd7ef298833d13a4687e08b986e520023bee22612044a3419693c98  backend/src/sitewise/project1/routing_design_engine.py
86e171d2b28021ba909763303983afe656d17d66d642bfe10b0e3eee393a4b1c  backend/src/sitewise/project1/routing_design_prompt.py
0d6199588f0749f47a32fa78e4736c37fd08a93f688ebc004623472492581dbf  backend/src/sitewise/project1/targeted_adaptive_recovery.py
a5aa83b45c26df7bc93036ad04e14da8c6e996585c36393249765135436be90f  backend/src/sitewise/services/adaptive_ar_evidence_import.py
3a06ffc18a77cd5c0f4b399c6aa80fe0289cdae871d2742e0559e9d5dd9fe0f3  backend/src/sitewise/services/adaptive_full_pool_ar.py
da1af7dad2bb6e7a94d0b7db77d259ef7b58d4e859295bdcd20d89dc202db064  backend/src/sitewise/services/adaptive_generation_context.py
afdf9e118c7f7064b5dc45804d56650331380ae201b2114b09fa2e7225cb31d0  backend/src/sitewise/services/confirmed_routing_policy.py
2a47cea96ee92ba57270c150792b35c204a4ef1167183d7c3150044f22d4ab73  backend/src/sitewise/services/customer_questionnaire_service.py
64963e5647862032024c6f1fb02637953ad9789a9c49ddcec7714b5b8095a1cb  backend/src/sitewise/services/legacy_qg_generation.py
66952159210ab8b826195daae482dbb7f72e19204c1ce2ac87245c705ddc3983  backend/src/sitewise/services/qg_generation_status.py
6985b42b3557b0a8df5587c55c760c47e920365151e40d0cbde1c9dde9285f55  backend/src/sitewise/services/qg_v7_execution.py
e171155f6b7f8b3a141b70df3dc697bbb61cdff1a700fa66e2264a7ddee602c3  backend/src/sitewise/services/routing_pool_integration.py
3c24aa7a8307cd52dd05109182afb81fee1f71ca1f362b999eff261b6e208943  backend/tests/project1/test_adaptive_ar_evidence_import.py
75ef66af832d695c3b08e8ba6703901d9b3c77633470ffd1cd83e4558fd67052  backend/tests/project1/test_adaptive_full_pool_ar.py
cb292d496fc713a6fa7565f6b14433aa3103791b9ad976e512fb433ec7e944cf  backend/tests/project1/test_adaptive_generation_context.py
4880b5132e41ac75560e658ab618c94ebd130de9fa626b8fa80a1aab5508484e  backend/tests/project1/test_adaptive_prompt_registry.py
7b250ac9a1ff6f58350ea3eb7290e43791692f016ef0e2f0a65e03a40d7d7438  backend/tests/project1/test_governed_derived_facts_compiler.py
8a33547f0cf2436260c185e9f6896a9a439c00a1c1d655bd1ef5e01570e9e0fe  fyp_jaspr_web/lib/features/assessment/data/routing_design_api.dart
ba9e46718e5c2c45edbedd47635247a01667f9876ef385e15000c2180d7a986d  fyp_jaspr_web/lib/features/assessment/presentation/components/adaptive_assessment_panels.dart
d4aabf7f43f335dd9b083bcb7dcfd4c6c60e22abf7068fcd81ffe5f562cb3ca6  fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart.reference
04cc22f6d183f39ebf168ecd84436b8eec61fb4dc64f0be71769d672c40ad3cf  fyp_jaspr_web/lib/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart
aa75d848a2e12c4667f561d70d6afe2ab088097bfc746b2087883fdcc479d094  fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart.reference
c1dae9fb219499160f39be6d6d87499912afda0863119377abbea9b96f0face7  fyp_jaspr_web/test/adaptive_pattern_status_test.dart
775f8157b793506d48c82736188171a16c18b04473a719c9829445e32b269d2e  fyp_jaspr_web/web/adaptive_panels.css
```

## Frontend prototype status: RETIRED (2026-12-10, CP-02)

The four preserved frontend components in this snapshot are **retired**. They are
retained as evidence and rollback material only. They are not an implementation
target, not a repair target, and not an import path.

Retired files (byte-for-byte unchanged; see the SHA-256 inventory above):

- `fyp_jaspr_web/lib/features/assessment/presentation/components/adaptive_assessment_panels.dart`
- `fyp_jaspr_web/lib/features/assessment/presentation/components/customer_questionnaire_step5.dart.reference`
- `fyp_jaspr_web/lib/features/assessment/presentation/components/stage4_adaptive_routing_panel.dart`
- `fyp_jaspr_web/lib/features/assessment/presentation/components/stage_four_question_development.dart.reference`

Integrity is asserted by `fyp_jaspr_web/test/adaptive_pattern_semantics_test.dart`
(TC-21), which recomputes these four digests on every test run.

### Why they are retired

**1. The live implementation supersedes them.** The adaptive Stage 4/Stage 5
capability was rebuilt in `fyp_jaspr_web/` on the current architecture:
`application/adaptive_pattern_status.dart` (authoritative P01–P05 derivation),
`application/adaptive_recovery_status.dart` (recovery classification),
`presentation/components/adaptive_routing_card.dart`,
`adaptive_design_cards.dart`, `adaptive_preparation_panel_v2.dart`, and
`application/stage4_adaptive_routing_notifier.dart`. The live
`customer_questionnaire_step5.dart` is 3,283 lines against the prototype's 1,472
and already carries the adaptive routing card; `adaptive_assessment_panels.dart`
has no live counterpart because its five panels were replaced, not ported.

**2. The prototype depends on a backend contract that was never integrated.**
Both prototype call sites read `execution_contract.adaptive_patterns`:

- `customer_questionnaire_step5.dart:212`
- `stage4_adaptive_routing_panel.dart:404`

`execution_contract_readiness`
(`backend/src/sitewise/services/confirmed_routing_policy.py:307-346`) emits
`adopted_terminal_policy_kinds`, `ready_set_policy_adopted`,
`adopted_stopping_policy_id` and `prepared_policy` — and no `adaptive_patterns`
key. The module that computed that array, `adaptive_execution_policy.py`, is
recorded above as preserved but not integrated. Consequently the prototype's
P01–P05 section renders `Adaptive pattern status has not been read.`
permanently, in both Stage 4 and Stage 5. Repairing it would require
re-deriving the five statuses a second time, which
`backend/reports/stage4_adaptive_20261209/PATTERN_STATUS_DATA_CONTRACT.md`
forbids.

**3. The prototype's Stage 4 metrics mix units.**

- "Confirmed" was `RoutingDesignSummary.adoptedInForce + confirmedIndependentCount`
  — adopted *rules* plus confirmed *questions*, presented as one question count.
- "Validated rules" was `designs.where((d) => d.applied).length`, which includes
  fixed-core and independent cards, not only conditional rules.
- `lengthLabel` was hard-coded to `null` in Stage 4, and in Stage 5 was set to
  the composed document's *total* count under the label "Applicable
  questionnaire length", which is only true when no rule excludes a question.

### What was verified before retiring

- No active entrypoint imports or mounts the preserved components:
  `grep -rn "adaptive_assessment_panels" fyp_jaspr_web/lib` returns nothing, and
  the live component directory contains no file of that name.
- Every capability the prototype displayed has a live equivalent, with one
  documented exception that the prototype did not solve either: the Adaptive
  Routing recovery plan. The prototype's `recoveryDetail` renders **QG
  generation** recovery (`stage_four_question_development.dart:397`), not the AR
  evaluation's `recovery_path`. That gap is now addressed by
  `adaptive_recovery_status.dart` in the live tree.

