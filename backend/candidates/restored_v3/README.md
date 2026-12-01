# Restored V3 correction candidate

LATEST: owner authorized the development migration; it passed DB checks, then was rolled back after two frontend regression failures. Application candidate source is archived and withdrawn. Read IMPLEMENTATION_CHECKPOINT.md and ROLLBACK_RESULTS.json first. Do not rerun migration or runtime-guard scripts automatically; the decision table no longer exists. The following introductory description records the original offline extraction checkpoint.

Not imported by the application. Not registered or activated. No database changes.

- `reference_engine.cjs`: exact deterministic functions extracted from the owner's HTML; caller-supplied evidence only.
- `SOURCE_MAP.json`: source file and function/definition hashes and locations.
- `test_reference_engine.py`: eight synthetic business-rule regression cases.
- `test_source_parity.cjs`: 192 original-script/extracted-engine comparison scenarios; requires the owner's file at the source-map path.
- `DECISIONS_MIGRATION_REVIEW.sql`: unexecuted proposal; ends ROLLBACK.
- `IMPLEMENTATION_CHECKPOINT.md`: differences, existing source-schema mapping, limitations and approval boundary.

Run from this directory with Node installed: `python -m unittest test_reference_engine.py` and `node test_source_parity.cjs`. No database, server, browser, localStorage or LLM provider is used. No embedded demonstration inventory is in the engine. The supplied HTML remains a reference file outside this runtime candidate.

Original DEMO packet identifiers and simulated coverage output are deliberately retained for source parity. They must never be presented as a production BCB registration, real questionnaire coverage, saved owner decisions or accepted research measurements. Approval/rejection persistence and the production service port are not yet implemented.

Required approvals: owner review before isolated migration execution; separate approval before instrument registration/activation or production release. Existing M2V2 and BDJ records remain under their historical contracts.
