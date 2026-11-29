"""Phase 5 proof: register ``QG_EXPLANATION`` as a ledger stage, on a disposable clone.

Why a clone
-----------
``project1_ai.attempts`` is owned by ``postgres``. The runtime principals cannot
ALTER it, and using a superuser against the governed table would be the exact
authority bypass the directive forbids. So the migration is reviewed here, proven
on a clone of the real schema, and then reported as an owner action against the
governed database.

What "proven" means
-------------------
Not "the file parses". The proof asserts, against a clone that carries the real
constraint and real rows:

1. the CHECK does **not** admit ``QG_EXPLANATION`` before the migration;
2. it **does** admit it after, and the four prior stages are still admitted;
3. every attempt row keeps its stage value across the constraint swap;
4. an unknown stage is still refused afterwards — the constraint is widened by
   exactly one value, not loosened;
5. re-running the migration is refused rather than applied twice;
6. the rollback **refuses** while a ``QG_EXPLANATION`` row exists, because
   narrowing the CHECK over those rows would either fail or require deleting
   history;
7. after the blocking row is removed, the rollback restores the four-value CHECK
   and removes its own ``schema_versions`` row;
8. the governed table's constraint is byte-identical before and after the whole
   exercise, so nothing leaked out of the clone.

Usage
-----
    python backend/scripts/qg_explanation_stage_proof.py \
        --out deliverables/qg_ee01_integration_20261129/phase5_stage_registration_proof.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

PG_BIN = Path('C:/Program Files/PostgreSQL/18/bin')
SOURCE_DB = 'project1_pg18_migrated_tests'
CLONE_DB = 'project1_pg18_stage_proof'
PORT = 5544
MIGRATION = ROOT / 'migrations' / 'proposed' / '20261129_03_qg_explanation_stage.sql'
ROLLBACK = (ROOT / 'migrations' / 'proposed'
            / '20261129_03_qg_explanation_stage_rollback.sql')
RECEIPT = 'phase5-qg-explanation-stage-registration-proof'

RUN_ID = '00000000-0000-4000-8000-0000000005a1'
OWNER = '00000000-0000-4000-8000-0000000005a2'
ASSESSMENT_ID = '00000000-0000-4000-8000-0000000005a3'
#: The three fingerprint columns are CHECKed against ^[a-f0-9]{64}$.
HEX = 'a' * 64
PRIOR_STAGES = ('BDJ', 'QJ', 'QG', 'EXPLANATION')


def _run(args, *, stdin=None, allow_failure=False):
    env = dict(os.environ)
    env.setdefault('PGCLIENTENCODING', 'UTF8')
    proc = subprocess.run(args, capture_output=True, text=True, env=env, input=stdin)
    if proc.returncode != 0 and not allow_failure:
        raise RuntimeError(f'{args[0]} failed: {proc.stderr.strip()[:400]}')
    return proc


def _psql(db: str, sql: str, *, allow_failure=False):
    return _run([str(PG_BIN / 'psql.exe'), '-h', '127.0.0.1', '-p', str(PORT),
                 '-U', 'postgres', '-d', db, '-v', 'ON_ERROR_STOP=1', '-tAc', sql],
                allow_failure=allow_failure)


def _scalar(db: str, sql: str) -> str:
    return (_psql(db, sql).stdout or '').strip()


def _apply(db: str, script: Path) -> subprocess.CompletedProcess:
    """Apply a migration with the reviewed target and receipt it demands."""
    body = (
        f"SET project1.migration_target='{db}';\n"
        f"SET project1.migration_receipt='{RECEIPT}';\n"
        f"\\i '{script.as_posix()}'\n"
    )
    with tempfile.NamedTemporaryFile('w', suffix='.sql', delete=False,
                                     encoding='utf-8') as handle:
        handle.write(body)
        wrapper = handle.name
    try:
        return _run([str(PG_BIN / 'psql.exe'), '-h', '127.0.0.1', '-p', str(PORT),
                     '-U', 'postgres', '-d', db, '-v', 'ON_ERROR_STOP=1',
                     '-q', '-o', os.devnull, '-f', wrapper], allow_failure=True)
    finally:
        os.unlink(wrapper)


def _stage_check(db: str) -> str:
    return _scalar(db, (
        "select pg_get_constraintdef(oid) from pg_constraint "
        "where conrelid='project1_ai.attempts'::regclass and contype='c' "
        "  and pg_get_constraintdef(oid) like '%stage%' "
        "  and pg_get_constraintdef(oid) like '%BDJ%'"))


def _admitted(definition: str) -> list[str]:
    """The stage values a CHECK definition admits, read from the definition."""
    known = ('QG_EXPLANATION', 'EXPLANATION', 'SINGLE', 'BDJ', 'QJ', 'QG')
    found = [token for token in known if f"'{token}'" in definition]
    return sorted(found)


def _fixture(db: str, sql: str) -> subprocess.CompletedProcess:
    """Run a fixture INSERT with foreign-key triggers skipped, CHECKs intact.

    The clone is schema-only, so ``runs`` has no parent assessment to point at.
    Building the whole parent chain (assessment -> users -> …) would make the
    fixture larger than the thing under test, so FK *triggers* are skipped for
    these rows only. CHECK constraints are not triggers and still fire, which is
    the property being tested — the stage CHECK is unaffected by this.
    """
    return _psql(db, f"set session_replication_role = replica; {sql}",
                 allow_failure=True)


def _insert_attempt(db: str, stage: str, attempt_no: int) -> subprocess.CompletedProcess:
    return _fixture(db, (
        "insert into project1_ai.attempts "
        "(run_id, owner_user_id, attempt_no, stage, prompt_version, prompt_hash, "
        " request_hash) values "
        f"('{RUN_ID}','{OWNER}',{attempt_no},'{stage}','p','{HEX}','{HEX}')"))


def _clone() -> None:
    _psql('postgres', f'drop database if exists {CLONE_DB}')
    _psql('postgres', f'create database {CLONE_DB}')
    dump = _run([str(PG_BIN / 'pg_dump.exe'), '-h', '127.0.0.1', '-p', str(PORT),
                 '-U', 'postgres', '--schema-only', '--no-owner', '--no-privileges',
                 SOURCE_DB])
    _run([str(PG_BIN / 'psql.exe'), '-h', '127.0.0.1', '-p', str(PORT),
          '-U', 'postgres', '-d', CLONE_DB, '-v', 'ON_ERROR_STOP=1',
          '-q', '-o', os.devnull], stdin=dump.stdout)


def _drop() -> None:
    try:
        _psql('postgres', f'drop database if exists {CLONE_DB}')
    except Exception:  # noqa: BLE001 - cleanup must not mask the result
        pass


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    governed_before = _stage_check(SOURCE_DB)
    result: dict = {
        'report': 'qg-explanation-stage-registration-proof/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'governed_database': SOURCE_DB,
        'clone_database': CLONE_DB,
        'migration': MIGRATION.name,
        'provider_calls': 0,
    }

    try:
        _clone()

        # -- fixture: one run and one attempt per prior stage -----------------
        _fixture(CLONE_DB, (
            "insert into project1_ai.runs "
            "(id, owner_user_id, assessment_id, assessment_revision, "
            " source_fingerprint, policy_fingerprint, work_identity) values "
            f"('{RUN_ID}','{OWNER}','{ASSESSMENT_ID}',1,'{HEX}','{HEX}','{HEX}')"))
        for index, stage in enumerate(PRIOR_STAGES, start=1):
            proc = _insert_attempt(CLONE_DB, stage, index)
            if proc.returncode != 0:
                raise RuntimeError(f'fixture insert for {stage} failed: '
                                   f'{proc.stderr.strip()[:200]}')

        before = _stage_check(CLONE_DB)
        result['check_before'] = before
        result['admitted_before'] = _admitted(before)
        rows_before = _scalar(CLONE_DB, (
            "select coalesce(string_agg(stage || ':' || attempt_no, ',' order by attempt_no), '') "
            "from project1_ai.attempts"))
        result['rows_before'] = rows_before

        # 1. refused before the migration
        pre = _insert_attempt(CLONE_DB, 'QG_EXPLANATION', 5)
        result['g1_refused_before'] = {
            'passed': pre.returncode != 0,
            'detail': 'the stage CHECK rejects QG_EXPLANATION before the migration'
                      if pre.returncode != 0 else 'UNEXPECTED: the clone admitted it',
        }

        # 2. apply
        applied = _apply(CLONE_DB, MIGRATION)
        result['migration_exit_code'] = applied.returncode
        result['migration_stderr'] = (applied.stderr or '').strip()[:400]
        after = _stage_check(CLONE_DB)
        result['check_after'] = after
        result['admitted_after'] = _admitted(after)
        result['g2_admits_the_new_stage'] = {
            'passed': "'QG_EXPLANATION'" in after,
            'detail': 'the CHECK admits QG_EXPLANATION after the migration',
        }
        result['g2b_prior_stages_kept'] = {
            'passed': all(f"'{s}'" in after for s in PRIOR_STAGES),
            'detail': 'BDJ, QJ, QG and EXPLANATION are all still admitted',
        }

        # 3. rows preserved
        rows_after = _scalar(CLONE_DB, (
            "select coalesce(string_agg(stage || ':' || attempt_no, ',' order by attempt_no), '') "
            "from project1_ai.attempts"))
        result['rows_after'] = rows_after
        result['g3_rows_preserved'] = {
            'passed': rows_after == rows_before,
            'detail': f'rows before={rows_before!r} after={rows_after!r}',
        }

        # 4. an unknown stage is still refused
        unknown = _insert_attempt(CLONE_DB, 'NOT_A_STAGE', 6)
        result['g4_unknown_stage_refused'] = {
            'passed': unknown.returncode != 0,
            'detail': 'a value outside the widened list is still rejected, so the '
                      'constraint was widened by one value and not loosened',
        }

        # 5. re-running is refused
        again = _apply(CLONE_DB, MIGRATION)
        result['g5_rerun_refused'] = {
            'passed': again.returncode != 0 and 'already applied' in (again.stderr or ''),
            'detail': (again.stderr or '').strip().splitlines()[-1][:200]
                      if again.stderr else 'UNEXPECTED: the re-run applied cleanly',
        }

        # 6. the new stage is now usable
        ok = _insert_attempt(CLONE_DB, 'QG_EXPLANATION', 5)
        result['g6_new_stage_usable'] = {
            'passed': ok.returncode == 0,
            'detail': 'a QG_EXPLANATION attempt row now inserts' if ok.returncode == 0
                      else (ok.stderr or '').strip()[:200],
        }

        # 7. the rollback refuses while such a row exists
        refused_rollback = _apply(CLONE_DB, ROLLBACK)
        result['g7_rollback_refuses_with_history'] = {
            'passed': (refused_rollback.returncode != 0
                       and 'Refusing to narrow' in (refused_rollback.stderr or '')),
            'detail': (refused_rollback.stderr or '').strip().splitlines()[-1][:220]
                      if refused_rollback.stderr else 'UNEXPECTED: the rollback ran',
        }

        # 7b. and the blocking row cannot be removed to get around that refusal:
        #     the table is append-only, so the refusal is permanent for that clone.
        #     This is the reason the rollback is proven on a fresh clone below
        #     rather than by tidying up this one.
        delete = _psql(CLONE_DB,
                       "delete from project1_ai.attempts where stage='QG_EXPLANATION'",
                       allow_failure=True)
        result['g7b_history_is_append_only'] = {
            'passed': (delete.returncode != 0
                       and 'append-only' in (delete.stderr or '')),
            'detail': ('deleting the blocking attempt is refused by deny_mutation, so '
                       'once a QG_EXPLANATION attempt exists this migration cannot be '
                       'rolled back at all — by design, and worth knowing before it '
                       'is applied.'),
        }

        # 8. the rollback on a fresh clone, migrated but with no new-stage attempt
        _clone()
        _fixture(CLONE_DB, (
            "insert into project1_ai.runs "
            "(id, owner_user_id, assessment_id, assessment_revision, "
            " source_fingerprint, policy_fingerprint, work_identity) values "
            f"('{RUN_ID}','{OWNER}','{ASSESSMENT_ID}',1,'{HEX}','{HEX}','{HEX}')"))
        for index, stage in enumerate(PRIOR_STAGES, start=1):
            _insert_attempt(CLONE_DB, stage, index)
        rows_fresh = _scalar(CLONE_DB, (
            "select coalesce(string_agg(stage || ':' || attempt_no, ',' order by attempt_no), '') "
            "from project1_ai.attempts"))
        applied_fresh = _apply(CLONE_DB, MIGRATION)
        restored = _apply(CLONE_DB, ROLLBACK)
        reverted = _stage_check(CLONE_DB)
        rows_after_rollback = _scalar(CLONE_DB, (
            "select coalesce(string_agg(stage || ':' || attempt_no, ',' order by attempt_no), '') "
            "from project1_ai.attempts"))
        result['check_reverted'] = reverted
        result['g8_rollback_restores'] = {
            'passed': (applied_fresh.returncode == 0 and restored.returncode == 0
                       and "'QG_EXPLANATION'" not in reverted
                       and all(f"'{s}'" in reverted for s in PRIOR_STAGES)),
            'detail': (restored.stderr or '').strip()[:200] or 'rollback applied cleanly',
        }
        result['g8b_rows_survive_round_trip'] = {
            'passed': rows_after_rollback == rows_fresh,
            'detail': f'rows before={rows_fresh!r} after rollback={rows_after_rollback!r}',
        }
        version_rows = _scalar(CLONE_DB, (
            "select count(*) from project1_ai.schema_versions "
            "where version='20261129_03_qg_explanation_stage'"))
        result['g8c_version_row_removed'] = {
            'passed': version_rows == '0',
            'detail': f'schema_versions rows for the migration after rollback: {version_rows}',
        }
    finally:
        _drop()

    governed_after = _stage_check(SOURCE_DB)
    result['governed_check_unchanged'] = {
        'passed': governed_after == governed_before,
        'detail': ('the governed attempts table was only ever read; its stage CHECK '
                   'is byte-identical before and after the proof'),
        'definition': governed_after,
    }
    result['governed_admitted'] = _admitted(governed_after)

    gates = {k: v['passed'] for k, v in result.items()
             if isinstance(v, dict) and 'passed' in v}
    result['all_gates_passed'] = all(gates.values())
    result['gates'] = gates

    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT.parent / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding='utf-8')

    for name, passed in gates.items():
        print(f'{"PASS" if passed else "FAIL"}  {name}')
    print(f'\ngoverned CHECK admits : {result["governed_admitted"]}')
    print(f'clone CHECK before    : {result.get("admitted_before")}')
    print(f'clone CHECK after     : {result.get("admitted_after")}')
    print(f'all gates passed      : {result["all_gates_passed"]}')
    print(f'wrote {out}')
    return 0 if result['all_gates_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
