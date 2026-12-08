# P0 concurrency and write-barrier findings — 2026-12-06

Status: `INVESTIGATED_READ_ONLY`, `CONCURRENCY_SAFETY_NOT_VERIFIED`, `CORRECTION_NOT_APPLIED`.

No data, policy, grant, function, backend process or transaction was modified. No live concurrent respondent write test was run. RLS and all existing protections were preserved.

## Evidence reviewed

- Preserved failures:
  - `current_respondent_traces/kota14-01.failure.json`
  - `current_respondent_traces/kota14-02.failure.json`
  - `current_respondent_traces/kota14-03.failure.json`
  - `current_respondent_traces/kota14-04.failure.json`
  - `current_respondent_traces/kota14-05.failure.json`
  - `current_respondent_traces/kota14-06.failure.json`
- Prepared correction: `backend/migrations/cp12/20261125_02_barrier_gate.sql` (DD-116, explicitly marked `CANDIDATE`)
- Rollback reference: `backend/migrations/cp12/20261125_02_barrier_gate_down.sql`
- Live read-only function and trigger inspection on `Final_Location_Analysis` at port 5432, executed in `BEGIN READ ONLY` / `ROLLBACK`.
- Read-only integrity results: `P0_INTEGRITY_VERIFICATION_RESULTS_20261206_031216.json`

## Preserved failure classification

| Failure file | Failure | Interpretation |
| --- | --- | --- |
| `kota14-01.failure.json` | `40P01 deadlock detected` in `cp12.write_barrier()` | Two writers acquired per-UUID advisory keys in opposite effective order. |
| `kota14-02.failure.json` | `40P01 deadlock detected` | Three-writer cycle over the same two UUID keys. |
| `kota14-05.failure.json` | `40P01 deadlock detected` | Two-writer cycle. |
| `kota14-06.failure.json` | `40P01 deadlock detected` | Two-writer cycle. |
| `kota14-03.failure.json` | `25006 cannot execute SELECT FOR UPDATE in a read-only transaction` | Harness/read-only principal mismatch, not a write-barrier deadlock. |
| `kota14-04.failure.json` | `25006 cannot execute SELECT FOR UPDATE in a read-only transaction` | Same harness/read-only principal mismatch. |

The deadlock `CONTEXT` is `SELECT pg_advisory_xact_lock(hashtextextended(v,12))` in `cp12.write_barrier()` line 6, reached while inserting `cq_routing_decisions`.

The two advisory keys in the cycles decode to:

- `831292626710804813` = question ID `v7:0ff44e7c-2182-58ff-86f6-f92ba53a1008`
- `8509179236722632685` = question ID `v7:f32d2f67-da5e-5236-84b6-5917abe58578`

Both IDs are present in the preserved release/manifest routing payloads. This is a real writer-to-writer cycle between different UUIDs used by concurrent respondent journeys, not a missing answer or an ownership violation.

## Live function state

The live `cp12.write_barrier()` body is the legacy/deadlock-prone form:

```sql
data := lower(coalesce(to_jsonb(OLD)::text,'') || coalesce(to_jsonb(NEW)::text,''));
FOR v IN SELECT DISTINCT x[1]
         FROM regexp_matches(data, '([0-9a-f]{8}-...)', 'g') x
         ORDER BY 1 LOOP
  PERFORM pg_advisory_xact_lock(hashtextextended(v,12));
  ...
END LOOP;
```

Observed properties:

- No leading `cp12.gate_key()` acquisition.
- Per-UUID locks are taken with exclusive `pg_advisory_xact_lock`.
- `ORDER BY 1` sorts UUIDs within one row only. It does not establish a total order across all rows touched by one transaction, so two transactions can still acquire different keys in opposite order.
- `cp12.gate_key()` exists, but the live `write_barrier()`, `reserve(uuid,uuid,text)` and `remove_draft(uuid,uuid,text)` bodies do not use it.
- `cp12.gate_key()` returns `hashtextextended('cp12.write-gate/1', 12)`.
- `60` enabled, non-internal `cp12_barrier` triggers exist.
- `cp12.operations` contains `2` rows in phase `COMPLETE`.

The prepared DD-116 migration would install a shared gate first, retain per-UUID locks in shared mode, and make the discard coordinator take the gate exclusively before its own keys. That is the correct lock-order shape for this defect. It was **not applied**.

## Why the prepared correction was not applied

`backend/migrations/cp12/20261125_02_barrier_gate.sql` is marked `CANDIDATE` and has guards that do not match the shared development database:

- Its post-state assertion expects `92` `cp12_barrier` triggers; live count is `60`.
- Its post-state assertion expects `cp12.operations` to contain `0` rows; live count is `2` (`COMPLETE`).
- It is designed for an authorised isolated target with `project1.cp12_migration_target` and `project1.cp12_migration_receipt` set.
- Applying it to the shared development database would be a schema/function write and would require coordination before any backend reload.

No “minimal correction” was fabricated around those guards because that would change a protected concurrency mechanism without a matching rehearsal and owner/Codex coordination.

## Conclusion

- Existing serial demonstration does **not** prove concurrent safety.
- The preserved `40P01` failures are explained by the live lock-order defect and are not attributed to respondent data, ownership, RLS or answer persistence.
- Functional integrity checks in `P0_INTEGRITY_VERIFICATION_RESULTS_20261206_031216.json` remain valid for the sequential synthetic evidence.
- Concurrency acceptance remains `BLOCKED_BY_OWNER_AND_COORDINATION`.
- Comprehensive RLS/security acceptance remains `DEFERRED_BY_OWNER`, not PASS.

## Required next decision

Owner authorization is required to adapt the DD-116 correction to the current shared-database shape, rehearse it in an isolated target with a target/receipt guard, preserve the two `COMPLETE` operation rows, verify the expected trigger count, and only then coordinate a controlled application and backend reload with Codex. After that, a bounded concurrent test can use separately authorized sessions; serialization must not be cited as proof of concurrency safety.
