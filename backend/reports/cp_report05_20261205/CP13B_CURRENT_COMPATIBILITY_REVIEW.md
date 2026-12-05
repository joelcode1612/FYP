# Existing CP-QG-13B — current compatibility review

This extends the existing CP-QG-13B implementation and migration. It does not replace them or introduce another QG authority mechanism. No migration, consent, grant or paid request was applied.

## Verified current target and blockers

The owner-run CP13B_CURRENT_SCHEMA.json reads Final_Location_Analysis:5432 as p1_m2_runtime in a READ ONLY transaction. Latest current/confirmed revision remains 14. It verifies:

- Consent objective CHECK allows only O01–O06; registry_authority_id is non-nullable. Additional-objective execution cannot reuse a fabricated registry authority.
- Authorization authority CHECK supports the registry-consent path, not the Restored V3 approval path needed by AO01/AO03.
- Consent JSON CHECK permits only qg-v7-execution-consent/1.
- Exact call-shape CHECK has no round/purpose/ordinal fields, while the current emitter uses consent version 2 and those slots.
- No CP13B authority/finding functions are installed.

The repository's existing legacy m2_qg_v7_authority_guard source also pins new authorizations to version 1. The applying operator must capture and compare the actual deployed trigger function definition before replacing it; the parameterized preflight now includes function definitions for that purpose. Do not overwrite an unexpected locally changed guard.

Therefore the former ready_for_consent flag was incomplete: the issue is not confined to additional objectives. Even a permanent v2 slot must remain held against these deployed CHECKs. The backend's existing qg_v7_execution objective_execution_blockers now checks common version/slot/authority compatibility for permanent objectives as well as additional authority requirements. This is a read-only readiness guard, not a schema mutation or substitute for complete PostgreSQL validation.

## Existing proposal corrected before approval

Exact files:

- backend/migrations/proposed/20261204_01_additional_qg_execution.sql
- backend/migrations/proposed/20261204_01_additional_qg_execution_rollback.sql

Current SHA256 values are recorded in CURRENT_REVIEW_PACKAGE_HASHES.json. They supersede the older proposed hashes df34b78309aa4683d38b4b0df861a1e55908a5fa9af53a74d512dd727d389a6f and e2a716d707fe3cbad36f5f063102a729076d92173cb964cafc13d1d0dc6e5131. No deployed historical migration was changed.

The revised existing proposal retains its Restored V3 decision foreign keys, actual approval/intent bindings, original BDJ authority path, approval-currentness checks and immutable history. It additionally:

1. Preserves historical version-1 consent while permitting the current version-2 format.
2. Requires exact version-2 round, purpose and ordinal descriptors; validates allowed recovery rounds, matching top-level round/recovery indicators, and rejects missing slot metadata.
3. Extends exact call JSON equality to those fields, preserving base binding and additional-objective approval/intent fields. Extra call keys do not silently widen consent.
4. Preserves all existing m2_qg_v7_authority_guard joins, owner/current confirmation/BCB checks, expiry and consumption restrictions, while requiring authorization version to match its real consent version (only v1/v2).
5. Requires an additional authorization's approval and consent version to match the actual consent. No registry approval is invented for an additional objective.
6. Makes rollback refuse not only additional execution evidence/AO04–AO07 approval evidence but also any persisted version-2 consent. It restores original version-1 constraints/guard only when that rollback is safe. Never delete evidence to make rollback possible.

It changes constraints, adds nullable approval FKs and functions/triggers, but adds no runtime grant, SECURITY DEFINER function, approval record, backfill or historical question. Existing owner RLS policies and permissions remain in place. The applying operator must verify exact current constraints/function definitions, make a backup/checkpoint, verify target/hash, apply transactionally with existing timeouts and test permanent plus AO01/AO03 consent/authorization paths before any provider dispatch. An unexpected partial deployment stops application rather than skipping failures.

## Tests and explicit limits

27 hermetic tests pass: the existing 15 CP13B intent/provenance cases, 9 captures of the actual v2 consent emitter for O01/AO01/AO03 across all three rounds, and 3 deployed-readiness guard regressions. Tests verify the actual emitted slot/approval shape and prevent the inspected v1 schema from being advertised as ready. The capture tests stop before SQL execution and call no provider.

The existing PostgreSQL fixture tests were prepared for the current v2 purpose/slot and envelope fields, but were NOT executed: their disposable-schema migrations/writes need separate authorization. These unit tests are not evidence that revised SQL has been parsed/applied successfully by PostgreSQL or that rollback/reapplication passed on this desktop. Historical CP13B isolated results under another assessment/version remain historical and are not reused as current acceptance.

Status: REVISED_PROPOSAL_PREPARED / SOURCE_TESTS_PASS / POSTGRES_MIGRATION_VALIDATION_PENDING / NOT_APPLIED. The AO01/AO03 deployed blockers remain until an exact approved migration is applied and verified.
