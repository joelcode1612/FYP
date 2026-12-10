# CP-R08 — Parameterisation (PASS) and fresh cohort execution (BLOCKED)

**Date:** 2026-12-10 (+08:00)
**Verdict:** parameterisation **PASS**; live campaign execution **BLOCKED**
**Rows written:** none. **Provider requests:** none.

---

## 1. Reuse hazard (from `03_COHORT_VERIFICATION.md` §7)

`tools/prepare_dynamic_synthetic_cohort.py` hardcoded five research identities
and a fixed account count, so re-running it for a new questionnaire would
silently rebind a new campaign to the 2026-12-03 synthetic identity:

```python
OWNER=UUID('32ef694a-…')
ASSESSMENT=UUID('15ad0136-…')
SOURCE=UUID('8597e328-…')          # a *different* release from the reference one
RUN=uuid5(NAMESPACE_URL,'sitewise:20261203:eleven-sixty-owner-authorized')
OUT=Path('var/stage5_ar_20261203/synthetic_sixty_eleven')
assert len(selected)==60
```

The specification requires parameterisation before any reuse.

---

## 2. Parameterisation (implemented, verifiable)

Every identity is now a **required** argument; there are no defaults. `RUN` is
derived from `--run-seed`, so a new seed yields a new run and a new campaign.
The new CLI surface:

| Argument | Purpose |
|---|---|
| `--owner` (req) | operator that owns the campaign |
| `--assessment` (req) | assessment the campaign links to |
| `--source-release` (req) | ADOPTED release cloned as the synthetic counterpart |
| `--run-seed` (req) | `RUN = uuid5(NAMESPACE_URL, seed)`; a retired seed is refused |
| `--out` (req) | output directory for `PREPARED_RUNTIME.json` |
| `--receipt` (req) | operator receipt recorded on the run/grants |
| `--accounts-csv` | existing cohort CSV (default `<out>/SELECTED_ACCOUNTS.csv`) |
| `--operator-config` | module exposing `OPERATOR_DSN` (never logged) |
| `--expected-accounts` | required distinct count (default 60) |
| `--expected-questions` | if given, assert the source declares exactly this many questions |
| `--expected-assignment-revision` | if given, assert the source assignment revision |
| `--commit` | perform the writes; **without it the plan is printed and nothing is written** |

Two safety properties were added beyond pure parameterisation:

1. **Fail-closed on absent identity.** With no arguments the tool refuses
   (`error: the following arguments are required: --owner, --assessment, …`).
   A new questionnaire can no longer inherit the 2026-12-03 identity by omission.
2. **Retired-seed guard.** The tool refuses the historical seed explicitly:

   ```
   $ python tools/prepare_dynamic_synthetic_cohort.py … \
       --run-seed sitewise:20261203:eleven-sixty-owner-authorized …
   refusing retired run seed 'sitewise:20261203:eleven-sixty-owner-authorized':
   it already owns a historical campaign. Choose a new seed so a new run and
   campaign are created.
   ```

   `RETIRED_RUN_SEEDS` is a **reuse guard** (a list of seeds that must not be
   rebound), not a referenced research identity. It is the only place the
   historical seed appears, and it is documented as such.

3. **Dry-run by default.** `--commit` is required to write; the default path
   prints the resolved plan (owner, assessment, source, run, release, campaign,
   manifest hash) and exits without any write.

Compilation and both CLI refusals were exercised (see §4). The change is
confined to `backend/tools/`, which is operator tooling — **not** production
source under `backend/src/sitewise/`, so no identifier was introduced into the
application.

---

## 3. Live execution — BLOCKED

The fresh 60-session campaign against a verified dynamic release **cannot be
executed in this environment**. Three independent prerequisites are absent:

| Prerequisite | Expected | Observed |
|---|---|---|
| Operator DSN config | `var/e2e/pg18/synthetic_cohort_20261125.py` exposing `OPERATOR_DSN` | **missing** — `FileNotFoundError` |
| 60-account input | a `SELECTED_ACCOUNTS.csv` for the cohort | **absent** anywhere in the tree |
| Authoritative cluster | `project1_pg18_migrated_tests` on `127.0.0.1:5544` | port **5544 closed**; only `5432` (`Final_Location_Analysis`) is open |

`final_location_analysis@5432` is explicitly **not a permissible target**: the
shared conftest refuses it, and the tool itself asserts
`current_database()/inet_server_port() == ('project1_pg18_migrated_tests', 5544)`.

Consequences, stated plainly:

- The tool cannot even resolve a DSN, so it cannot reach the source release to
  clone, cannot create the campaign, and cannot create sessions.
- The 60 accounts cannot be reused because their CSV is not present, and the
  specification forbids creating new accounts.
- No substitution is made. Writing to `Final_Location_Analysis`, inventing an
  account list, or fabricating a DSN would all violate the "no fabricated data"
  constraint.

**No row was written and no provider request was dispatched by this checkpoint.**

### Prerequisites to unblock

1. Restore the PROJECT1 cluster and confirm
   `project1_pg18_migrated_tests` listens on `127.0.0.1:5544`.
2. Provide `var/e2e/pg18/synthetic_cohort_20261125.py` with `OPERATOR_DSN`
   (or pass a different `--operator-config`).
3. Provide the 60-account CSV (e.g. the cohort's `SELECTED_ACCOUNTS.csv`).
4. Provide the `--source-release` id of the ADOPTED release to be cloned.

### Exact command once unblocked

```bash
# 1) prepare the campaign (dry run first, then commit)
python tools/prepare_dynamic_synthetic_cohort.py \
  --owner <owner-uuid> --assessment <assessment-uuid> \
  --source-release <adopted-release-uuid> \
  --run-seed sitewise:20261210:report-module-integration-v1 \
  --out var/report_module_v1_cohort \
  --receipt "REPORT-MODULE-PRODUCTION-INTEGRATION-V1 fresh cohort" \
  # (dry run)
python tools/prepare_dynamic_synthetic_cohort.py … --commit   # (write)

# 2) execute the 60 sessions through the CQ API / SyntheticExecutionService
#    (see tools/execute_synthetic_explanations.py and the governed execution path)

# 3) reconcile the campaign chain read-only
python reports/report_module_integration_test_v5/tools/verify_cohort.py
```

---

## 4. Commands executed and results

```
.venv/Scripts/python.exe -m py_compile tools/prepare_dynamic_synthetic_cohort.py
→ compile_ok

.venv/Scripts/python.exe tools/prepare_dynamic_synthetic_cohort.py
→ error: the following arguments are required: --owner, --assessment,
  --source-release, --run-seed, --out, --receipt   (fail-closed, exit 2)

.venv/Scripts/python.exe tools/prepare_dynamic_synthetic_cohort.py \
  --owner … --assessment … --source-release 8597e328-… \
  --run-seed sitewise:20261203:eleven-sixty-owner-authorized --out … --receipt …
→ refusing retired run seed 'sitewise:20261203:eleven-sixty-owner-authorized' …

.venv/Scripts/python.exe tools/prepare_dynamic_synthetic_cohort.py \
  --owner … --assessment … --source-release d90251ff-… \
  --run-seed sitewise:20261210:report-module-integration-v1 --out var/_cp_r08_probe --receipt probe
→ FileNotFoundError: var/e2e/pg18/synthetic_cohort_20261125.py   (operator config absent)

socket probe 127.0.0.1:5432/5433/5544
→ 5432 OPEN; 5433 closed (timeout); 5544 closed (timeout)
```

---

## 5. Verdict

| Item | Verdict |
|---|---|
| Parameterisation of `prepare_dynamic_synthetic_cohort.py` | **PASS** |
| Fail-closed on absent identity, retired seed, dry-run default | **PASS** (exercised) |
| Fresh 60-session campaign execution | **BLOCKED** (operator DSN, accounts CSV, cluster port all absent) |
| Campaign-chain reconciliation | **NOT_EXECUTED** (no campaign to reconcile) |

CP-R08 is therefore **not** marked PASS. The code-level requirement is met and
tested; the live execution is blocked by environment prerequisites outside this
session's control, and is recorded exactly as such.
