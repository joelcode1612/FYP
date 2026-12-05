# A/B/C run reconciliation - no reapplication

## Live read-only reconciliation at 11:25 Malaysia time

Owner-run ABC_READONLY_VERIFICATION.json now confirms Final_Location_Analysis:5432 with transaction_read_only=on. A roles and memberships are absent. All three B tables and its migration ledger are absent. C has no restored-decision columns or CP13B functions and retains all three consent-version/slot/authority blockers. Routing configuration is absent. Therefore none of A/B/C is installed; no successful migration would be repeated by a subsequent explicitly initiated, guarded application attempt. No automatic retry was performed.

Existing dump is 10,945,571,181 bytes, stable during verification, with readable TOC and private configuration copy present. This corroborates the recorded hashing MemoryError after backup checks; it does not constitute a restore rehearsal. The corrected --apply runner takes a fresh full backup and hashes it in bounded memory, so another application attempt can still take considerable time and disk space. It now reports backup progress rather than appearing silent.

## Subsequent result inspected after owner reply

The application report subsequently updated at 08:08:35 Malaysia time with status BLOCKED, MemoryError, applied_scopes=[], private_configuration_written=false, and authority_guard_review_required=false. A private .env.before backup copy now exists. In the original runner that copy is created only after pg_dump exits successfully and TOC verification passes; the next operation allocates the entire dump via read_bytes for hashing, before A/B/C are entered. This establishes a backup-hashing memory failure before migration dispatch according to the runner's recorded control flow. No migration commits are reported. A separate live catalog read is still required to exclude changes from other actors.

The available ABC_READONLY_VERIFICATION.json is still the older 08:03:04 host-blocked result, not a fresh successful normal-terminal verification. Do not treat it as live database evidence or reapply migrations. Use only cp_abc_verify_readonly.py to reconcile actual state. Streaming hashing is already corrected in source; no approved SQL hash changed.

Inspected 5 December 2026. No migration, role provisioning, process termination or configuration write was performed during this inspection.

## Verified observations

- ABC_INFRASTRUCTURE_RESULT.json last modification was 07:21:46 Malaysia time. It records the earlier execution-host socket error 10013, not the later normal-terminal run. Its empty applied_scopes list cannot prove the later run made no changes.
- Later dump 20261204T233155Z.dump was observed at 7,116,574,720 bytes and then 9,238,556,672 bytes. Another immediate check showed 9,239,248,896 bytes. An active writer was observed; process disappearance was not established. CIM process inspection was denied, and limited process enumeration is inconclusive.
- pg_restore --list returned 0. The TOC is readable; this does not prove all compressed data blocks are complete or that pg_dump exited successfully.
- No matching private .env.before copy was present during inspection. Current application settings contain no routing DSN, expected database or expected port. This establishes configuration is absent at that observation, not the database's role/table state.
- All four reviewed SQL hashes still match exactly.
- A fresh read-only database attempt was blocked before authentication by Windows socket error 10013. No live role/table/schema findings can be claimed from that attempt.

## Actual status

| Operation | Evidence-calibrated status |
| --- | --- |
| Backup | Active file growth observed; completion unverified, no successful pg_dump exit receipt |
| A roles/membership | UNKNOWN until live read-only catalog verification; no new durable commit receipt available |
| B tables/receipt | UNKNOWN until live read-only catalog verification; do not rerun |
| C v2 compatibility | UNKNOWN until live read-only constraint/function verification; do not rerun |
| Connector configuration | Absent in inspected settings |
| Restricted access / API acceptance | Not verified |
| Paid execution, adoption, synthetic persistence, publication, fielding | Not performed by this investigation and remain unauthorized |

The old runner sequences A/B/C after backup verification. Active dump growth and absent post-backup configuration copy suggest backup is still the current operation; this is an inference, not a substitute for database verification.

## Reporting defects and corrections

Original runner printed only after main returned. pg_dump was a blocking captured subprocess without progress. Intermediate state was not durably written before backup, so a terminated process could leave an old result JSON that looks current. Worse, SHA-256 used dump.read_bytes(), allocating the entire multi-gigabyte backup in memory. This is a verified memory-risk defect; no evidence currently proves memory exhaustion caused this run's behavior.

Source corrected: streaming 1 MiB hash reads; UTC timestamped flush-to-terminal progress; atomic result checkpoints before operations and after commits; backup byte/elapsed heartbeat every 15 seconds; bounded backup/TOC subprocess waits; subprocess cleanup on interruption; sanitized failure stack frames and SQL object diagnostics; reporting/engine-cleanup failure handling. No SQL hashes changed. Three focused local safety tests pass; this is not live migration acceptance.

These corrections do not retrofit the already-running Python process. Do not start another --apply process. Do not delete or overwrite the current dump, terminate a writer blindly or assume its readable TOC means completion.

## Next read-only operation

In another normal PowerShell terminal at the existing FYP root:

```powershell
.\backend\.venv\Scripts\python.exe backend\tools\cp_abc_verify_readonly.py
```

This writes ABC_READONLY_VERIFICATION.json, preserves the application report, checks backup metadata/TOC without restoring, sanitizes routing configuration and connects with default_transaction_read_only=on. It reads A roles/attributes/memberships, B table/RLS presence and receipts, and C constraints/columns/functions and version blockers. It performs no DDL, grants, migrations, evidence writes or LLM calls. Reconcile its timestamped results before deciding whether any operation needs recovery. No automatic reapplication is authorized by this diagnostic.
