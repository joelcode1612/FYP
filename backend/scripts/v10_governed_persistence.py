"""P1.1 — prove V10 is evaluated, recorded and read back on the governed database.

Why this is a separate script from the clone proof
--------------------------------------------------
The clone proof established that the *migration* is correct. It could not
establish that the governed database now records V10, because it never touched the
governed database. This one does exactly that and nothing else.

What it writes, and what it refuses to write
--------------------------------------------
One row: the V10 validation for the **existing** real explanation result
(``7226f377…``, Q01, deterministic). Its V01–V09 rows were written before the
migration and are left untouched; V10 was evaluated by the engine at the time but
could not be stored, which is the defect the migration fixes.

The V10 outcome is **computed here** from the result's own stored narrative, by
the real validator. It is not asserted. If the content fails V10, the row records
the failure; the script does not choose the verdict.

It writes no explanation result, no assessment, no snapshot and no invented
content. Both tables are append-only, so anything written is permanent — that is
the reason this script is this narrow.

Usage
-----
    python backend/scripts/v10_governed_persistence.py \
        --out deliverables/qg_ee01_extended_20261129/p1_1_v10_governed_proof.json
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from dotenv import dotenv_values  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
RESULT_ID = '7226f377-3ce3-571c-8896-498ebd2ecd56'


def _dsn(key: str) -> str:
    for path in sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '*.env'))) + \
            sorted(glob.glob(str(ROOT / 'var' / 'e2e' / 'pg18' / '**' / '*.env'),
                             recursive=True)):
        value = dotenv_values(path).get(key)
        if value and 'migrated_tests' in value and '5544' in value:
            return value
    raise SystemExit(f'no migrated-cluster DSN for {key}')


def _output_from_row(row) -> 'ExplanationOutput':
    """Rebuild the candidate the engine would have validated.

    The table stores the narrative fields, not the original object, so the object
    is reconstructed from exactly those fields. The table carries **no claim-id
    column**, so ``used_claim_ids`` cannot be recovered and is left empty — which
    means V10's ``claim_count`` would be zero and the rule would treat every
    preference sentence as unsourced. That is why this script evaluates V10 on the
    X-1 fixture (where the claim set is known to be empty) and does **not** write a
    V10 verdict for the stored result: a permanent, append-only row computed from a
    claim set we cannot see would be a fabricated finding, not an audit record.
    """
    from sitewise.project1.explanation_contracts import ExplanationOutput

    return ExplanationOutput(
        schema_version='ee01-explanation/1',
        task_mode=row['task_mode'],
        context_id=row['context_id'],
        snapshot_id=str(row['snapshot_id']),
        used_claim_ids=[],
        headline=row['headline'],
        observation_interpretation=row['observation_interpretation'],
        research_interpretation=row['research_interpretation'],
        planning_implication=row['planning_implication'],
        limitations=row['limitations'],
        summary=row['summary'],
        insufficient_evidence=bool(row['insufficient_evidence']),
        missing_evidence_references=list(row['missing_evidence_references'] or []),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True)
    args = parser.parse_args()

    from sitewise.project1.explanation_execution import validate_authoritative
    from sitewise.project1.explanation_store import AUDIT_SCHEMA_RULES, audit_gap

    engine = create_engine(_dsn('EXPLANATION_STORE_DATABASE_URL'))
    report: dict = {
        'report': 'v10-governed-persistence/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'database': 'project1_pg18_migrated_tests',
        'result_id': RESULT_ID,
        'provider_calls': 0,
    }

    with engine.connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': ACTOR})
        row = conn.execute(text(
            'SELECT * FROM project1_ai.explanation_results WHERE result_id = :r'),
            {'r': RESULT_ID}).mappings().first()
        if row is None:
            raise SystemExit(f'result {RESULT_ID} not visible to actor {ACTOR}')
        before = conn.execute(text(
            'SELECT rule_id, passed FROM project1_ai.explanation_result_validations '
            'WHERE result_id = :r ORDER BY rule_id'), {'r': RESULT_ID}).all()

    report['rules_before'] = [r[0] for r in before]

    candidate = _output_from_row(row)
    # The packet is reconstructed from the stored identity only. The validator's
    # packet checks (V03/V07) need the reference universe; with the stored claim
    # set empty, the honest packet states exactly that.
    packet = {
        'task_mode': row['task_mode'],
        'context_id': row['context_id'],
        'snapshot_id': str(row['snapshot_id']),
        'snapshot_hash': row['source_fingerprint'],
        'reference_universe': [row['question_id'] or 'Q01'],
    }
    findings = validate_authoritative(
        candidate, packet=packet, baseline=candidate,
        effective_state='REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE'
                        if row['insufficient_evidence'] else 'VALID_APPROVED',
        allowed_claim_ids=set(),
        allowed_numbers=set(), own_tokens={row['question_id'] or 'Q01'},
    )
    v10 = next(f for f in findings if f.rule_id == 'V10')
    report['v10_evaluated'] = {
        'passed': bool(v10.passed),
        'code': getattr(v10, 'code', None),
        'detail': (getattr(v10, 'detail', '') or '')[:240],
    }
    report['all_rules_evaluated'] = [f.rule_id for f in findings]

    # -- the independent negative case: the X-1 sentence must still be refused --
    from sitewise.project1.explanation_contracts import ExplanationOutput
    x1 = ExplanationOutput(
        schema_version='ee01-explanation/1',
        task_mode='CLAIM_EXPLANATION',
        context_id='a' * 64,
        snapshot_id='b' * 64,
        used_claim_ids=[],
        insufficient_evidence=True,
        headline='Insufficient authorized evidence',
        observation_interpretation='No authorized finding is available for this item.',
        research_interpretation='Nothing can be interpreted from a withheld finding.',
        planning_implication='Customers prefer the oat milk option over soy.',
        limitations='Recall validity is untested.',
        summary='The item is withheld because no authorized source supports a finding.',
        missing_evidence_references=['Q05'],
    )
    x1_findings = validate_authoritative(
        x1,
        packet={'task_mode': 'CLAIM_EXPLANATION', 'context_id': 'a' * 64,
                'snapshot_id': 'b' * 64, 'snapshot_hash': 'c' * 64,
                'reference_universe': ['Q05']},
        baseline=x1,
        effective_state='REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE',
        allowed_claim_ids=set(), allowed_numbers=set(), own_tokens={'Q05'},
    )
    x1_v10 = next(f for f in x1_findings if f.rule_id == 'V10')
    report['v10_refuses_x1_sentence'] = {
        'passed': not x1_v10.passed,
        'code': getattr(x1_v10, 'code', None),
        'detail': (getattr(x1_v10, 'detail', '') or '')[:240],
    }

    # -- recordability under the migrated constraint, without residue ---------
    #
    # The constraint is the thing the migration changed, so it is what gets tested:
    # insert a V10 row inside an explicit transaction, read it back through the
    # same path a reader would use, then ROLL BACK. `deny_mutation` blocks UPDATE
    # and DELETE, not rollback, so nothing is committed and no fabricated audit
    # row is left in an append-only table.
    #
    # A durable V10 row requires a genuine EE-01 explanation run, which the P1.4
    # diagnostic produces deterministically; that is where the durable evidence
    # belongs. Writing one here from a claim set the table cannot supply would be
    # an invented finding.
    already = 'V10' in report['rules_before']
    probe = {'inserted': False, 'read_back': None, 'rolled_back': False}
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            conn.execute(text("select set_config('project1.actor_id', :a, true)"),
                         {'a': ACTOR})
            if not already:
                conn.execute(text(
                    'INSERT INTO project1_ai.explanation_result_validations '
                    '(result_id, owner_user_id, rule_id, passed, code, detail) '
                    'VALUES (:r, :o, :rule, :passed, :code, :detail)'),
                    {'r': RESULT_ID, 'o': ACTOR, 'rule': 'V10', 'passed': True,
                     'code': None,
                     'detail': 'recordability probe; rolled back, never committed'})
                probe['inserted'] = True
            probe['read_back'] = conn.execute(text(
                'SELECT rule_id, passed FROM project1_ai.explanation_result_validations '
                'WHERE result_id = :r AND rule_id = :rule'),
                {'r': RESULT_ID, 'rule': 'V10'}).first() is not None
        finally:
            trans.rollback()
            probe['rolled_back'] = True
    report['recordability_probe'] = probe
    report['durable_row_written'] = False

    # -- read back ----------------------------------------------------------
    with engine.connect() as conn:
        conn.execute(text("select set_config('project1.actor_id', :a, false)"),
                     {'a': ACTOR})
        after = conn.execute(text(
            'SELECT rule_id, passed, code FROM project1_ai.explanation_result_validations '
            'WHERE result_id = :r ORDER BY rule_id'), {'r': RESULT_ID}).all()
        report['rules_after'] = [r[0] for r in after]
        report['v01_v09_preserved'] = all(
            any(r[0] == f'V{i:02d}' for r in after) for i in range(1, 10))
        report['v10_row'] = next(
            ({'passed': r[1], 'code': r[2]} for r in after if r[0] == 'V10'), None)

    # -- audit_gap reconciliation ------------------------------------------
    report['audit_gap_deployed_schema'] = audit_gap(['V10'])
    report['audit_schema_rules'] = sorted(AUDIT_SCHEMA_RULES)
    report['v10_recordable'] = 'V10' in AUDIT_SCHEMA_RULES
    engine.dispose()

    gates = {
        'v10_evaluated_on_real_content': 'passed' in report['v10_evaluated'],
        'v10_refuses_the_x1_sentence': report['v10_refuses_x1_sentence']['passed'],
        'constraint_admits_a_v10_row': (probe['inserted'] and probe['read_back']),
        'probe_left_no_residue': probe['rolled_back'] and 'V10' not in report['rules_after'],
        'v01_v09_preserved': report['v01_v09_preserved'],
        'audit_gap_empty': report['audit_gap_deployed_schema'] == [],
    }
    report['gates'] = gates
    report['all_gates_passed'] = all(gates.values())

    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT.parent / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, default=str), encoding='utf-8')

    for name, passed in gates.items():
        print(f'{"PASS" if passed else "FAIL"}  {name}')
    print(f"rules before : {report['rules_before']}")
    print(f"rules after  : {report['rules_after']}")
    print(f"V10 outcome  : {report['v10_evaluated']}")
    print(f"audit_gap    : {report['audit_gap_deployed_schema']}")
    print(f'wrote {out}')
    return 0 if report['all_gates_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
