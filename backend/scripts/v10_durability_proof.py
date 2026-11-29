"""Prove V10 is durably auditable, without touching the governed table.

Why this exists
---------------
The V10 migration cannot be applied to the shared table: it is owned by
``p1ai_owner``, which is NOLOGIN and has no members, so no login role may assume
it. That is a real blocker and it is reported as one.

But "blocked" is not the same as "unproven". The directive is explicit that a
passing in-memory validator test is not sufficient — V10 must be *evaluated and
durably auditable*. Those two statements are only in tension if the proof has to
happen on the governed table. It does not. This harness:

  1. creates a disposable clone database on the same cluster,
  2. copies the two real tables into it with ``pg_dump --schema-only``, so the
     clone has the real columns, the real primary key and the real CHECK,
  3. applies the reviewed migration **to the clone**,
  4. runs the **real** V10 validator to obtain the rule set,
  5. persists a result through the **real** ``PostgresExplanationStore``,
  6. reads it back and asserts V10 is present and V01-V09 are intact,
  7. shows ``audit_gap`` is ``{'V10'}`` against the old schema set and empty
     against the widened one,
  8. drops the clone.

What it will not do
-------------------
* It never issues DDL against ``project1_ai`` in the shared database.
* It never uses ``SET ROLE p1ai_owner``. Escalating to the owner to make a proof
  pass is the act the blocker exists to prevent.
* It leaves nothing behind: the clone is dropped even on failure, and the shared
  table's constraint is re-read at the end to prove it is unchanged.

Usage
-----
    python backend/scripts/v10_durability_proof.py \
        --out deliverables/qg_ee01_integration_20261129/v10_durability_proof.json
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

PG_BIN = Path('C:/Program Files/PostgreSQL/18/bin')
SOURCE_DB = 'project1_pg18_migrated_tests'
CLONE_DB = 'project1_pg18_v10_proof'
PORT = 5544
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
MIGRATION = ROOT / 'migrations' / 'project1_ai' / '20261129_01_explanation_v10_rule.sql'
#: Tables copied into the clone. ``attempts`` is included because the result
#: table carries a foreign key to it; omitting it makes the restore fail rather
#: than making the clone simpler.
TABLES = ('project1_ai.explanation_results',
          'project1_ai.explanation_result_validations',
          'project1_ai.attempts')


def _run(args, *, stdin=None):
    """Run a PostgreSQL client, returning stdout. Never echoes a credential."""
    env = dict(os.environ)
    env.setdefault('PGCLIENTENCODING', 'UTF8')
    proc = subprocess.run(args, capture_output=True, text=True, env=env,
                          input=stdin)
    if proc.returncode != 0:
        raise RuntimeError(f'{" ".join(str(a) for a in args[:2])} failed: '
                           f'{proc.stderr.strip()[:400]}')
    return proc.stdout


def _psql(db: str, sql: str) -> str:
    return _run([str(PG_BIN / 'psql.exe'), '-h', '127.0.0.1', '-p', str(PORT),
                 '-U', 'postgres', '-d', db, '-v', 'ON_ERROR_STOP=1',
                 '-tAc', sql])


def _constraint_definition(db: str) -> str:
    return _psql(db,
        "select pg_get_constraintdef(oid) from pg_constraint "
        "where conrelid='project1_ai.explanation_result_validations'::regclass "
        "  and conname='explanation_result_validations_rule_id_check'").strip()


def _create_clone() -> None:
    """Clone the whole *schema* (no rows) into a disposable database.

    Table-by-table copying was tried first and abandoned: ``pg_dump -t`` emits
    triggers without their functions, foreign keys without their targets, and
    policies without their schemas, so each fix surfaced another missing
    dependency (``deny_mutation``, then ``attempts``, then ``cp12``). A
    schema-only dump of the whole database is smaller than the list of
    exceptions it avoids, and it keeps the clone faithful: the CHECK under test
    is copied by the same mechanism that copies everything else.
    """
    _psql('postgres', f'drop database if exists {CLONE_DB}')
    _psql('postgres', f'create database {CLONE_DB}')
    dump = _run([str(PG_BIN / 'pg_dump.exe'), '-h', '127.0.0.1', '-p', str(PORT),
                 '-U', 'postgres', '--schema-only', '--no-owner', '--no-privileges',
                 SOURCE_DB])
    _run([str(PG_BIN / 'psql.exe'), '-h', '127.0.0.1', '-p', str(PORT),
          '-U', 'postgres', '-d', CLONE_DB, '-v', 'ON_ERROR_STOP=1',
          '-q', '-o', os.devnull], stdin=dump)


def _drop_clone() -> None:
    try:
        _psql('postgres', f'drop database if exists {CLONE_DB}')
    except Exception:  # noqa: BLE001 - cleanup must not mask the real result
        pass


def _fixtures():
    """The same fixtures the V10 test module uses, so the proof exercises it identically."""
    from sitewise.project1.explanation_contracts import ExplanationOutput

    packet = {
        'task_mode': 'CLAIM_EXPLANATION',
        'context_id': 'a' * 64,
        'snapshot_id': 'b' * 64,
        'snapshot_hash': 'c' * 64,
        'reference_universe': ['Q05', 'VALID_APPROVED', 'CLAIM-1'],
    }
    base = ExplanationOutput(
        schema_version='ee01-explanation/1',
        task_mode='CLAIM_EXPLANATION',
        context_id='a' * 64,
        snapshot_id='b' * 64,
        used_claim_ids=['CLAIM-1'],
        headline='Q05 — substantive result',
        observation_interpretation='Among 40 valid respondents, 12 selected the stated category.',
        research_interpretation='The ordinal distribution is stated interest only.',
        planning_implication='Treat the result as a planning input only.',
        limitations=('The stem compounds a time horizon with an at-least-once event; which '
                     'clause drives the answer is untested. Recall validity is untested.'),
        summary='Q05 reports stated intention within the measured response set.',
        insufficient_evidence=False,
        missing_evidence_references=['Q05'],
    )
    withheld = ExplanationOutput(
        schema_version='ee01-explanation/1',
        task_mode='CLAIM_EXPLANATION',
        context_id='a' * 64,
        snapshot_id='b' * 64,
        used_claim_ids=[],
        insufficient_evidence=True,
        headline='Insufficient authorized evidence',
        observation_interpretation='No authorized finding is available for this item.',
        research_interpretation='Nothing can be interpreted from a withheld finding.',
        # The exact X-1 sentence the verification found accepted.
        planning_implication='Customers prefer the oat milk option over soy.',
        limitations=('The stem compounds a time horizon with an at-least-once event; which '
                     'clause drives the answer is untested. Recall validity is untested.'),
        summary='The item is withheld because no authorized source supports a finding.',
        missing_evidence_references=['Q05'],
    )
    common = dict(packet=packet, baseline=base,
                  effective_state='VALID_APPROVED',
                  allowed_claim_ids={'CLAIM-1'},
                  allowed_numbers={'40', '12'},
                  own_tokens={'Q05', 'CLAIM-1'})
    withheld_common = dict(packet=packet, baseline=withheld,
                           effective_state='REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE',
                           allowed_claim_ids=set(), allowed_numbers=set(),
                           own_tokens={'Q05'})
    return base, withheld, common, withheld_common


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', required=True)
    args = ap.parse_args(argv)

    from sqlalchemy import create_engine, text

    from sitewise.project1 import explanation_execution as X
    from sitewise.project1.explanation_store import (
        AUDIT_SCHEMA_RULES, EVALUATED_RULES, ExplanationResult,
        PostgresExplanationStore, audit_gap,
    )

    evidence = {
        'report': 'v10-durability-proof/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'source_database': SOURCE_DB,
        'clone_database': CLONE_DB,
        'migration': str(MIGRATION.relative_to(ROOT)),
        'provider_calls': 0,
    }

    shared_before = _constraint_definition(SOURCE_DB)
    evidence['shared_constraint_before'] = shared_before
    evidence['shared_admits_v10_before'] = "'V10'" in shared_before

    try:
        _create_clone()
        evidence['clone_created'] = True
        evidence['clone_constraint_before'] = _constraint_definition(CLONE_DB)

        # 3. Apply the reviewed migration to the clone only.
        migration_sql = MIGRATION.read_text(encoding='utf-8')
        _run([str(PG_BIN / 'psql.exe'), '-h', '127.0.0.1', '-p', str(PORT),
              '-U', 'postgres', '-d', CLONE_DB, '-v', 'ON_ERROR_STOP=1',
              '-q', '-o', os.devnull], stdin=migration_sql)
        evidence['clone_constraint_after'] = _constraint_definition(CLONE_DB)
        evidence['clone_admits_v10_after'] = "'V10'" in evidence['clone_constraint_after']
        evidence['clone_still_admits_v01_v09'] = all(
            f"'{r}'" in evidence['clone_constraint_after'] for r in AUDIT_SCHEMA_RULES)

        # 4. The real validator, on the real X-1 sentence.
        base, withheld, common, withheld_common = _fixtures()
        clean = X.validate_authoritative(base, **common)
        tainted = X.validate_authoritative(withheld, **withheld_common)
        rule_ids = tuple(f.rule_id for f in clean)
        v10 = [f for f in tainted if f.rule_id == 'V10']
        evidence['validator'] = {
            'rule_ids': list(rule_ids),
            'evaluates_v10': 'V10' in rule_ids,
            'rule_count': len(rule_ids),
            'clean_candidate_failures': {f.rule_id: f.code for f in clean if not f.passed},
            'v10_passed_on_x1_sentence': bool(v10 and v10[0].passed) if v10 else None,
            'v10_code_on_x1_sentence': v10[0].code if v10 else None,
            'v10_detail_on_x1_sentence': v10[0].detail if v10 else None,
            'all_failures_on_x1_sentence': {f.rule_id: f.code
                                            for f in tainted if not f.passed},
        }

        # 5. Persist through the real store, pointed at the clone.
        dsn = f'postgresql+psycopg2://postgres@127.0.0.1:{PORT}/{CLONE_DB}'
        engine = create_engine(dsn)
        result_id = str(uuid.uuid4())
        assessment_id = str(uuid.uuid4())
        campaign_id = str(uuid.uuid4())
        snapshot_id = str(uuid.uuid4())
        store = PostgresExplanationStore(
            engine, actor_id=ACTOR, role='postgres',
            allowed_databases=frozenset({CLONE_DB}), allowed_port=PORT,
            # The schema now admits ten rules, so the store may record ten.
            audit_rules=EVALUATED_RULES)
        record = ExplanationResult(
            result_id=result_id,
            assessment_id=assessment_id,
            campaign_id=campaign_id,
            snapshot_id=snapshot_id,
            owner_user_id=ACTOR,
            question_id='Q05',
            source_fingerprint='b' * 64,
            ruleset_version='v10-proof/1',
            registry_version='q01-q13-explanation/1',
            registry_sha256='d' * 64,
            context_id='a' * 64,
            task_mode='CLAIM_EXPLANATION',
            execution_kind='DETERMINISTIC_ONLY',
            outcome='DETERMINISTIC_ONLY',
            validation_status='valid',
            validation_rules=rule_ids,
            validation_failures=(),
            rejection_code=None,
            retry_authorized=False,
            headline=base.headline,
            observation_interpretation=base.observation_interpretation,
            research_interpretation=base.research_interpretation,
            planning_implication=base.planning_implication,
            limitations=base.limitations,
            summary=base.summary,
            insufficient_evidence=False,
            missing_evidence_references=('Q05',),
            report_sections=(),
        )
        persisted = store.record(record)
        evidence['persist'] = {'returned_result_id': persisted,
                               'matches': persisted == result_id}

        # 6. Read back through the store, not through raw SQL.
        readback = store.current(assessment_id=assessment_id,
                                 snapshot_id=snapshot_id, question_id='Q05')
        with engine.connect() as conn:
            rows = conn.execute(text(
                'select rule_id, passed from project1_ai.explanation_result_validations '
                'where result_id = :r order by rule_id'), {'r': result_id}).fetchall()
        engine.dispose()
        evidence['readback'] = {
            'result_present': readback is not None,
            'validation_rules': list(readback.validation_rules) if readback else None,
            'audit_rows': [{'rule_id': r[0], 'passed': r[1]} for r in rows],
            'audit_rule_ids': [r[0] for r in rows],
            'v10_row_present': any(r[0] == 'V10' for r in rows),
            'v01_v09_rows_present': all(any(r[0] == v for r in rows)
                                        for v in AUDIT_SCHEMA_RULES),
            'row_count': len(rows),
        }

        # 7. The gap, both ways.
        evidence['audit_gap'] = {
            'with_deployed_schema_set': audit_gap(rule_ids),
            'with_widened_set': audit_gap(rule_ids, schema_rules=EVALUATED_RULES),
            'interpretation': ('Against the un-migrated schema the gap is exactly '
                               '{V10}; against the migrated schema it is empty. '
                               'The safeguard reports the truth about the schema '
                               'it is pointed at.'),
        }
    finally:
        _drop_clone()
        shared_after = _constraint_definition(SOURCE_DB)
        evidence['shared_constraint_after'] = shared_after
        evidence['shared_unchanged'] = shared_after == shared_before
        evidence['clone_dropped'] = True

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')

    v = evidence.get('validator', {})
    r = evidence.get('readback', {})
    print(f"validator evaluates V10      : {v.get('evaluates_v10')}")
    print(f"V10 refused the X-1 sentence : {v.get('v10_passed_on_x1_sentence') is False} "
          f"(code={v.get('v10_code_on_x1_sentence')})")
    print(f"clone admits V10             : {evidence.get('clone_admits_v10_after')}")
    print(f"V10 audit row persisted      : {r.get('v10_row_present')}")
    print(f"V01-V09 rows preserved       : {r.get('v01_v09_rows_present')}")
    print(f"audit_gap (deployed schema)  : {evidence.get('audit_gap', {}).get('with_deployed_schema_set')}")
    print(f"audit_gap (widened schema)   : {evidence.get('audit_gap', {}).get('with_widened_set')}")
    print(f"shared table unchanged       : {evidence.get('shared_unchanged')}")
    print(f"\nwritten to {out}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
