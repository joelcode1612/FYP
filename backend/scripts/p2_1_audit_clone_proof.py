"""P2.1 — prove the QG explanation audit model on a disposable database.

Why a disposable database and not the governed one
--------------------------------------------------
Creating tables in ``project1_ai`` is a schema change that needs the Owner's
approval. The directive says that when the mutation is unauthorised the design is
implemented and verified on a disposable clone and the deployment blocker is
reported. This does exactly that and touches nothing else.

What is proven
--------------
G1  the migration applies cleanly on an empty ``project1_ai`` schema
G2  a deterministic explanation records, and reads back with the same identity
G3  re-recording the same idempotency key is refused by the unique constraint —
    so a duplicate can never be mistaken for a second generation
G4  UPDATE is refused by the trigger (append-only)
G5  DELETE is refused by the trigger (append-only)
G6  a "viewed" claim cannot be written into the generation row — the event table
    accepts only DISPLAYED / OWNER_REVIEWED
G7  the view reports GENERATED_NOT_SERVED -> SERVED_NOT_VIEWED -> VIEWED in order
G8  an explanation may never assert authority or admission
G9  a withheld explanation must name a refusal code, and a rendered one must not
G10 an AI-origin row must name its prompt and its model
G11 the event table refuses a duplicate (audit, kind, actor) triple

Usage
-----
    python backend/scripts/p2_1_audit_clone_proof.py \
        --out deliverables/qg_ee01_extended_20261129/p2_1_audit_clone_proof.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

PSQL = r'C:/Program Files/PostgreSQL/16/bin/psql.exe'
CLONE = 'project1_pg18_audit_proof'
#: Owner decision 1 (2026-11-29) refused *creating* these tables; the 2026-11-29
#: continuation directive changed the verdict from REJECTED to DEFERRED, so the
#: migration now lives under `migrations/deferred/`. It is kept so this proof
#: stays reproducible as a historical record and so the schema is the artefact a
#: future approval would apply. This script is the *only* thing allowed to run
#: it, and it only ever runs it against the disposable clone above.
MIGRATION = (ROOT / 'migrations' / 'deferred'
             / '20261129_04_qg_explanation_audit.sql')


def _psql(db: str, sql: str | None = None, *, file: Path | None = None) -> tuple[int, str, str]:
    command = [PSQL, '-U', 'postgres', '-h', '127.0.0.1', '-p', '5544', '-d', db,
               '-v', 'ON_ERROR_STOP=1', '-tA']
    if file is not None:
        command += ['-f', str(file)]
    else:
        command += ['-c', sql or '']
    proc = subprocess.run(command, capture_output=True, text=True, timeout=180)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    report: dict = {
        'report': 'p2_1-audit-clone-proof/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'owner_decision': 'DEFERRED (was REJECTED under decision 1, 2026-11-29)',
        'owner_decision_history': [
            '2026-11-29 decision 1: REJECTED — create the audit tables: reject',
            '2026-11-29 continuation directive: DEFERRED, not rejected',
        ],
        'purpose': ('historical design record and the schema a future approval '
                    'would apply; not a deployment candidate'),
        'migration': MIGRATION.name,
        'migration_location': str(MIGRATION.relative_to(ROOT)),
        'clone_database': CLONE,
        'governed_database': 'project1_pg18_migrated_tests',
        'applied_to_governed': False,
        'provider_calls': 0,
        'gates': {},
    }
    gates = report['gates']

    # -- G1: a clean disposable database, then the migration ---------------
    _psql('postgres', f'DROP DATABASE IF EXISTS {CLONE}')
    code, _, err = _psql('postgres', f'CREATE DATABASE {CLONE}')
    if code != 0:
        raise SystemExit(f'could not create the clone: {err}')
    code, _, err = _psql(CLONE, 'CREATE SCHEMA IF NOT EXISTS project1_ai')
    if code != 0:
        raise SystemExit(f'could not create the schema: {err}')
    code, out, err = _psql(CLONE, file=MIGRATION)
    gates['g1_migration_applies'] = {
        'passed': code == 0, 'exit_code': code, 'stderr': err[:600]}

    def run(sql: str) -> tuple[int, str, str]:
        return _psql(CLONE, sql)

    audit_id = str(uuid.uuid4())
    idem = 'a' * 64
    insert = f"""
        INSERT INTO project1_ai.qg_explanation_audit (
            audit_id, explanation_id, idempotency_key, assessment_id, candidate_id,
            owner_user_id, candidate_revision, source_fingerprint, context_hash,
            renderer_version, origin, execution_kind, validation_status,
            validation_findings, outcome, served)
        VALUES (
            '{audit_id}', 'qg-explanation/{uuid.uuid4()}', '{idem}',
            '{uuid.uuid4()}', '{uuid.uuid4()}', '{uuid.uuid4()}', 7,
            '{'b' * 64}', '{'c' * 64}', 'qg_explanation_renderer/2026-11-29',
            'DETERMINISTIC_TEMPLATE', 'DETERMINISTIC_ONLY', 'valid',
            '[{{"rule_id": "QV-01", "passed": true}}]'::jsonb, 'RENDERED', false)
    """
    code, _, err = run(insert)
    gates['g2_records'] = {'passed': code == 0, 'stderr': err[:400]}

    code, _, err = run(insert.replace(f"'{audit_id}'", f"'{uuid.uuid4()}'"))
    gates['g3_duplicate_idempotency_key_refused'] = {
        'passed': code != 0 and 'qg_explanation_audit_idempotent' in err,
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    code, _, err = run('UPDATE project1_ai.qg_explanation_audit '
                       f"SET outcome = 'WITHHELD' WHERE audit_id = '{audit_id}'")
    gates['g4_update_refused'] = {
        'passed': code != 0 and 'APPEND_ONLY' in err, 'detail': err.strip()[:160]}

    code, _, err = run('DELETE FROM project1_ai.qg_explanation_audit '
                       f"WHERE audit_id = '{audit_id}'")
    gates['g5_delete_refused'] = {
        'passed': code != 0 and 'APPEND_ONLY' in err, 'detail': err.strip()[:160]}

    code, _, err = run(
        "INSERT INTO project1_ai.qg_explanation_audit_events "
        f"(audit_id, event_kind, actor_user_id) VALUES ('{audit_id}', 'GENERATED', "
        f"'{uuid.uuid4()}')")
    gates['g6_generation_is_not_an_event'] = {
        'passed': code != 0 and 'qg_explanation_event_kind' in err,
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    # -- G7: the three states, in order -----------------------------------
    actor = str(uuid.uuid4())
    before = run('SELECT view_state FROM project1_ai.qg_explanation_view_state '
                 f"WHERE audit_id = '{audit_id}'")[1]
    # `served` cannot be flipped (append-only), so the served state is proven with
    # a second, separate row that was recorded as served from the start.
    served_id = str(uuid.uuid4())
    run(f"""
        INSERT INTO project1_ai.qg_explanation_audit (
            audit_id, explanation_id, idempotency_key, assessment_id, candidate_id,
            owner_user_id, source_fingerprint, renderer_version, origin,
            execution_kind, validation_status, outcome, served)
        VALUES ('{served_id}', 'qg-explanation/served', '{'d' * 64}',
            '{uuid.uuid4()}', '{uuid.uuid4()}', '{actor}', '{'b' * 64}',
            'qg_explanation_renderer/2026-11-29', 'DETERMINISTIC_TEMPLATE',
            'DETERMINISTIC_ONLY', 'valid', 'RENDERED', true)
    """)
    served_before = run('SELECT view_state FROM project1_ai.qg_explanation_view_state '
                        f"WHERE audit_id = '{served_id}'")[1]
    run("INSERT INTO project1_ai.qg_explanation_audit_events "
        f"(audit_id, event_kind, actor_user_id) VALUES ('{served_id}', 'DISPLAYED', "
        f"'{actor}')")
    after = run('SELECT view_state FROM project1_ai.qg_explanation_view_state '
                f"WHERE audit_id = '{served_id}'")[1]
    gates['g7_view_state_progression'] = {
        'passed': (before == 'GENERATED_NOT_SERVED'
                   and served_before == 'SERVED_NOT_VIEWED'
                   and after == 'VIEWED'),
        'sequence': [before, served_before, after],
        'note': 'serving alone never reaches VIEWED; only a DISPLAYED event does'}

    code, _, err = run(f"""
        INSERT INTO project1_ai.qg_explanation_audit (
            audit_id, explanation_id, idempotency_key, assessment_id, candidate_id,
            owner_user_id, source_fingerprint, renderer_version, origin,
            execution_kind, validation_status, outcome, authority, admitted)
        VALUES ('{uuid.uuid4()}', 'x', '{'e' * 64}', '{uuid.uuid4()}', '{uuid.uuid4()}',
            '{uuid.uuid4()}', '{'b' * 64}', 'r/1', 'DETERMINISTIC_TEMPLATE',
            'DETERMINISTIC_ONLY', 'valid', 'RENDERED', 'CANDIDATE_UNVERIFIED', false)
    """)
    gates['g8_authority_refused'] = {
        'passed': code != 0 and 'never_authoritative' in err,
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    code, _, err = run(f"""
        INSERT INTO project1_ai.qg_explanation_audit (
            audit_id, explanation_id, idempotency_key, assessment_id, candidate_id,
            owner_user_id, source_fingerprint, renderer_version, origin,
            execution_kind, validation_status, outcome)
        VALUES ('{uuid.uuid4()}', 'x', '{'f' * 64}', '{uuid.uuid4()}', '{uuid.uuid4()}',
            '{uuid.uuid4()}', '{'b' * 64}', 'r/1', 'DETERMINISTIC_TEMPLATE',
            'DETERMINISTIC_ONLY', 'valid', 'WITHHELD')
    """)
    gates['g9_withheld_needs_a_refusal_code'] = {
        'passed': code != 0 and 'refusal_paired' in err,
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    code, _, err = run(f"""
        INSERT INTO project1_ai.qg_explanation_audit (
            audit_id, explanation_id, idempotency_key, assessment_id, candidate_id,
            owner_user_id, source_fingerprint, renderer_version, origin,
            execution_kind, validation_status, outcome, model_returned)
        VALUES ('{uuid.uuid4()}', 'x', '{'1' * 64}', '{uuid.uuid4()}', '{uuid.uuid4()}',
            '{uuid.uuid4()}', '{'b' * 64}', 'r/1', 'AI_MODEL',
            'AI_ATTEMPTED', 'valid', 'RENDERED', 'model-x')
    """)
    gates['g10_ai_row_needs_prompt_and_model'] = {
        'passed': code != 0 and 'ai_needs_prompt' in err,
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    code, _, err = run("INSERT INTO project1_ai.qg_explanation_audit_events "
                       f"(audit_id, event_kind, actor_user_id) VALUES ('{served_id}', "
                       f"'DISPLAYED', '{actor}')")
    gates['g11_duplicate_event_refused'] = {
        'passed': code != 0 and 'event_idempotent' in err,
        'detail': err.strip().splitlines()[-1][:200] if err else ''}

    passed = sum(1 for g in gates.values() if g['passed'])
    report['summary'] = {'gates': len(gates), 'passed': passed,
                         'failed': [k for k, g in gates.items() if not g['passed']]}
    report['verdict'] = 'PASS' if passed == len(gates) else 'FAIL'
    report['deployment_blocker'] = (
        'Not applied to project1_pg18_migrated_tests: creating tables in '
        'project1_ai is a schema change requiring Owner approval.')

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report['summary'], indent=2))
    print('verdict:', report['verdict'])
    return 0 if report['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
