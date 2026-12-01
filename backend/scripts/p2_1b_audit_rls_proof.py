"""P2.1b -- prove the RLS-corrected QG explanation audit candidate.

Runs against a *new* disposable database (`project1_pg18_audit_rls_proof`). It
never touches the governed database, and it does not reuse or drop
`project1_pg18_audit_proof`, which is the historical record of the 11/11 proof
of the original candidate.

Two applications are proven, because the patch claims to be compatible with the
deferred original having already been applied:

    clone A   original migration, then the patch   (upgrade path)
    clone B   the patch alone                      (greenfield path)

Then the ten review points and the append-only semantics are exercised as the
real roles, with `project1.actor_id` bound the way the application binds it.

Usage:
    python backend/scripts/p2_1b_audit_rls_proof.py \
        --out deliverables/qg_ee01_extended_20261129/p2_1b_audit_rls_proof.json
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PSQL = r'C:/Program Files/PostgreSQL/16/bin/psql.exe'
HOST, PORT = '127.0.0.1', '5544'
ORIGINAL = ROOT / 'migrations' / 'deferred' / '20261129_04_qg_explanation_audit.sql'
PATCH = ROOT / 'migrations' / 'deferred' / '20261129_04_qg_explanation_audit_rls_patch.sql'

OWNER_A = '11111111-1111-4111-8111-111111111111'
OWNER_B = '22222222-2222-4222-8222-222222222222'


def psql(db: str, sql: str | None = None, *, file: Path | None = None):
    cmd = [PSQL, '-U', 'postgres', '-h', HOST, '-p', PORT, '-d', db,
           '-v', 'ON_ERROR_STOP=1', '-tA', '-q']
    cmd += ['-f', str(file)] if file is not None else ['-c', sql or '']
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def as_role(db: str, role: str, actor: str | None, sql: str):
    """Run one statement as `role` with the application's actor setting bound.

    ``SET`` rather than ``set_config``: both are session-level, but ``SET``
    returns no row, so the query's own output is not prefixed by the setting's
    value. Reading that prefix as the answer was a harness bug, not a schema one.
    """
    parts = [f'SET ROLE {role};']
    if actor is not None:
        parts.append(f"SET project1.actor_id = '{actor}';")
    parts.append(sql)
    return psql(db, '\n'.join(parts))


def _audit_insert(audit_id: str, owner: str, idem: str) -> str:
    return f"""
        INSERT INTO project1_ai.qg_explanation_audit (
            audit_id, explanation_id, idempotency_key, assessment_id, candidate_id,
            owner_user_id, candidate_revision, source_fingerprint, context_hash,
            renderer_version, origin, execution_kind, validation_status,
            validation_findings, outcome, served)
        VALUES (
            '{audit_id}', 'qg-explanation/{audit_id}', '{idem}',
            '{uuid.uuid4()}', '{uuid.uuid4()}', '{owner}', 7,
            '{"b" * 64}', '{"c" * 64}', 'qg_explanation_renderer/2026-11-30',
            'DETERMINISTIC_TEMPLATE', 'DETERMINISTIC_ONLY', 'valid',
            '[{{"rule_id": "QV-01", "passed": true}}]'::jsonb, 'RENDERED', true)
    """


def _event_insert(audit_id: str, owner: str, kind: str = 'DISPLAYED') -> str:
    return f"""
        INSERT INTO project1_ai.qg_explanation_audit_events
            (audit_id, owner_user_id, event_kind, actor_user_id)
        VALUES ('{audit_id}', '{owner}', '{kind}', '{owner}')
    """


def prove(clone: str, *, apply_original: bool, gates: dict, prefix: str) -> None:
    psql('postgres', f'DROP DATABASE IF EXISTS {clone}')
    code, _, err = psql('postgres', f'CREATE DATABASE {clone}')
    if code != 0:
        raise SystemExit(f'could not create {clone}: {err}')
    psql(clone, 'CREATE SCHEMA IF NOT EXISTS project1_ai')

    if apply_original:
        code, _, err = psql(clone, file=ORIGINAL)
        gates[f'{prefix}_original_applies'] = {
            'passed': code == 0, 'stderr': err[:400]}

    code, _, err = psql(clone, file=PATCH)
    gates[f'{prefix}_patch_applies'] = {
        'passed': code == 0, 'stderr': err[:800]}
    if code != 0:
        return

    # -- seed: one row per owner, written as postgres with the actor bound ----
    a_id, b_id = str(uuid.uuid4()), str(uuid.uuid4())
    for audit_id, owner, idem in ((a_id, OWNER_A, 'a' * 64), (b_id, OWNER_B, 'b' * 64)):
        code, _, err = as_role(clone, 'p1ai_engine', owner,
                               _audit_insert(audit_id, owner, idem))
        if code != 0:
            gates[f'{prefix}_seed'] = {'passed': False, 'stderr': err[:400]}
            return
    gates[f'{prefix}_seed'] = {'passed': True}

    # -- R1: actor identity. Unbound means no rows, not all rows. ------------
    code, out, err = as_role(clone, 'p1ai_engine', None,
                             'SELECT count(*) FROM project1_ai.qg_explanation_audit;')
    gates[f'{prefix}_r1_unbound_actor_sees_zero'] = {
        'passed': code == 0 and out == '0', 'count': out, 'stderr': err[:200]}

    # -- R2/R5/R8: each role sees exactly what it should ---------------------
    code, out, _ = as_role(clone, 'p1ai_engine', OWNER_A,
                           'SELECT count(*) FROM project1_ai.qg_explanation_audit;')
    gates[f'{prefix}_r2_engine_sees_only_own'] = {
        'passed': code == 0 and out == '1', 'count': out}

    code, out, _ = as_role(clone, 'p1ai_auditor', OWNER_A,
                           'SELECT count(*) FROM project1_ai.qg_explanation_audit;')
    gates[f'{prefix}_r5_auditor_sees_all'] = {
        'passed': code == 0 and out == '2', 'count': out}

    code, out, _ = as_role(clone, 'p1ai_owner', OWNER_A,
                           'SELECT count(*) FROM project1_ai.qg_explanation_audit;')
    gates[f'{prefix}_r8_owner_role_sees_all'] = {
        'passed': code == 0 and out == '2', 'count': out}

    # -- R4: INSERT authorisation. A row naming another owner is refused. ----
    forged = str(uuid.uuid4())
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           _audit_insert(forged, OWNER_B, 'c' * 64))
    gates[f'{prefix}_r4_insert_other_owner_refused'] = {
        'passed': code != 0 and 'row-level security' in err.lower(),
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    # -- R3: parent/child. An event may not claim another owner's parent. ----
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           _event_insert(b_id, OWNER_A))
    gates[f'{prefix}_r3_event_owner_mismatch_refused'] = {
        'passed': code != 0 and 'qg_explanation_event_parent' in err,
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           _event_insert(a_id, OWNER_A))
    gates[f'{prefix}_r3_event_on_own_parent_accepted'] = {
        'passed': code == 0, 'stderr': err[:200]}

    # -- R6/R7: UPDATE and DELETE are refused. Two layers are tested apart.
    #
    # As the runtime role, the refusal comes from the missing grant — that is
    # the first line. As a superuser, RLS and grants are both out of the way, so
    # the refusal can only come from the append-only trigger; that isolates the
    # trigger as the backstop if a future grant ever adds UPDATE or DELETE.
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           "UPDATE project1_ai.qg_explanation_audit "
                           f"SET outcome = 'WITHHELD', refusal_code = 'X' "
                           f"WHERE audit_id = '{a_id}';")
    gates[f'{prefix}_r6_update_refused_to_runtime_role'] = {
        'passed': code != 0 and ('permission denied' in err or 'APPEND_ONLY' in err),
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    code, _, err = psql(clone,
                        "UPDATE project1_ai.qg_explanation_audit "
                        f"SET outcome = 'WITHHELD', refusal_code = 'X' "
                        f"WHERE audit_id = '{a_id}';")
    gates[f'{prefix}_r6_update_refused_by_trigger'] = {
        'passed': code != 0 and 'APPEND_ONLY' in err,
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           f"DELETE FROM project1_ai.qg_explanation_audit "
                           f"WHERE audit_id = '{a_id}';")
    gates[f'{prefix}_r7_delete_refused_to_runtime_role'] = {
        'passed': code != 0 and ('permission denied' in err or 'APPEND_ONLY' in err),
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    code, _, err = psql(clone,
                        f"DELETE FROM project1_ai.qg_explanation_audit "
                        f"WHERE audit_id = '{a_id}';")
    gates[f'{prefix}_r7_delete_refused_by_trigger'] = {
        'passed': code != 0 and 'APPEND_ONLY' in err,
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    # -- A5: TRUNCATE bypasses row triggers; the statement trigger must fire.
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           'TRUNCATE project1_ai.qg_explanation_audit;')
    gates[f'{prefix}_a5_truncate_refused'] = {
        'passed': code != 0 and ('APPEND_ONLY' in err or 'permission denied' in err),
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    # -- R9: the runtime role has no DDL on the schema. --------------------
    code, out, _ = psql(clone, """SELECT has_schema_privilege('p1ai_engine',
        'project1_ai', 'CREATE'), has_schema_privilege('p1ai_engine',
        'project1_ai', 'USAGE');""")
    gates[f'{prefix}_r9_engine_no_create'] = {
        'passed': code == 0 and out == 'f|t', 'create_usage': out}

    code, out, _ = psql(clone, """SELECT string_agg(privilege_type, ',' ORDER BY privilege_type)
        FROM information_schema.role_table_grants
        WHERE table_schema='project1_ai' AND table_name='qg_explanation_audit'
          AND grantee='p1ai_engine';""")
    gates[f'{prefix}_r9_engine_grants'] = {
        'passed': code == 0 and 'UPDATE' not in out and 'DELETE' not in out
        and 'INSERT' in out and 'SELECT' in out,
        'grants': out}

    # -- A1: idempotency. The same key twice is one row, not two. -----------
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           _audit_insert(str(uuid.uuid4()), OWNER_A, 'a' * 64))
    gates[f'{prefix}_a1_duplicate_idempotency_refused'] = {
        'passed': code != 0 and 'qg_explanation_audit_idempotent' in err,
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    # -- A2: generation cannot be recorded as a display event. -------------
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           _event_insert(a_id, OWNER_A, 'GENERATED'))
    gates[f'{prefix}_a2_generated_is_not_an_event'] = {
        'passed': code != 0 and 'qg_explanation_event_kind' in err,
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    # -- A3: the actor of an event is the owner it belongs to. -------------
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A, f"""
        INSERT INTO project1_ai.qg_explanation_audit_events
            (audit_id, owner_user_id, event_kind, actor_user_id)
        VALUES ('{a_id}', '{OWNER_A}', 'OWNER_REVIEWED', '{OWNER_B}');""")
    gates[f'{prefix}_a3_actor_must_be_owner'] = {
        'passed': code != 0 and 'qg_explanation_event_actor_is_owner' in err,
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    # -- A6: a duplicate (audit, kind, actor) triple is refused. -----------
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           _event_insert(a_id, OWNER_A))
    gates[f'{prefix}_a6_duplicate_event_refused'] = {
        'passed': code != 0 and 'qg_explanation_event_idempotent' in err,
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    # -- A4: the view does not read through RLS. ---------------------------
    code, _, err = as_role(clone, 'p1ai_engine', OWNER_A,
                           'SELECT count(*) FROM project1_ai.qg_explanation_view_state;')
    gates[f'{prefix}_a4_view_denied_to_engine'] = {
        'passed': code != 0 and 'permission denied' in err.lower(),
        'detail': err.strip().splitlines()[-1][:160] if err else ''}

    code, out, err = as_role(clone, 'p1ai_auditor', OWNER_A,
                             'SELECT count(*) FROM project1_ai.qg_explanation_view_state;')
    gates[f'{prefix}_a4_view_sees_all_for_auditor'] = {
        'passed': code == 0 and out == '2', 'count': out, 'stderr': err[:200]}

    # -- A4 control: the same view *without* security_invoker reads through
    # RLS. This is the leak the correction closes, so it is proven rather than
    # asserted: a plain view executes with the view owner's privileges, and the
    # runtime role that should see one row sees both.
    psql(clone, """
        DROP VIEW IF EXISTS project1_ai.qg_explanation_view_state_control;
        CREATE VIEW project1_ai.qg_explanation_view_state_control AS
        SELECT audit_id, owner_user_id FROM project1_ai.qg_explanation_audit;""")
    psql(clone, 'GRANT SELECT ON project1_ai.qg_explanation_view_state_control '
                'TO p1ai_engine;')
    code, out, err = as_role(clone, 'p1ai_engine', OWNER_A,
                             'SELECT count(*) FROM '
                             'project1_ai.qg_explanation_view_state_control;')
    gates[f'{prefix}_a4_control_plain_view_leaks'] = {
        'passed': code == 0 and out == '2', 'count': out, 'stderr': err[:200]}

    # -- A7: view_state advances only on a recorded display. ---------------
    code, out, _ = as_role(clone, 'p1ai_auditor', OWNER_A,
                           'SELECT view_state FROM project1_ai.qg_explanation_view_state '
                           f"WHERE audit_id = '{a_id}';")
    gates[f'{prefix}_a7_view_state_viewed'] = {
        'passed': code == 0 and out == 'VIEWED', 'view_state': out}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', required=True)
    args = ap.parse_args()

    report = {
        'report': 'p2_1b-audit-rls-proof/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'artifact': str(PATCH.relative_to(ROOT)),
        'original_artifact': str(ORIGINAL.relative_to(ROOT)),
        'original_modified': False,
        'applied_to_governed': False,
        'governed_database': 'project1_pg18_migrated_tests',
        'clones': ['project1_pg18_audit_rls_proof_a',
                   'project1_pg18_audit_rls_proof_b'],
        'provider_calls': 0,
        'gates': {},
    }
    g = report['gates']

    prove('project1_pg18_audit_rls_proof_a', apply_original=True, gates=g,
          prefix='upgrade')
    prove('project1_pg18_audit_rls_proof_b', apply_original=False, gates=g,
          prefix='greenfield')

    failures = [k for k, v in g.items() if not v.get('passed')]
    report['summary'] = {
        'gates': len(g),
        'passed': len(g) - len(failures),
        'failed': len(failures),
        'failures': failures,
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report['summary'], indent=2))
    return 0 if not failures else 1


if __name__ == '__main__':
    sys.exit(main())
