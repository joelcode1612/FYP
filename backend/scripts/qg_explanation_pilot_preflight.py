"""Preflight gates for a bounded QG-explanation cloud pilot. Read-only.

Why this exists
---------------
The checkpoint directive says a QG-explanation pilot may be *planned* but not
*executed* until disclosure purpose, model identity, data classification and
spending limit are explicitly authorised. A plan that merely asserts those
gates in prose is a claim, not a check. This script evaluates each gate against
the code and the database as they actually are, and writes the verdicts as
data.

What it will not do
-------------------
* It opens no socket and imports no transport. ``provider_calls`` is 0 by
  construction, not by discipline.
* It writes nothing except the report file named on the command line.
* It does not create a ledger, raise a limit, register a stage or add a
  disclosure purpose. A gate that would need one of those is reported BLOCKED
  and left blocked, because inventing the authority is the exact failure the
  gate exists to prevent.
* It does not read past row-level security. A gate that cannot be answered
  under the owning actor's policy is reported UNVERIFIABLE rather than being
  resolved by escalating to a superuser.

Status vocabulary
-----------------
``PASS``          the condition holds now, in this working tree.
``BLOCKED``       the condition does not hold and someone must authorise it.
``UNVERIFIABLE``  the condition could not be measured; never read as a pass.
``NOT_APPLICABLE`` the gate does not bear on this pilot.

Exit codes
----------
0  the preflight ran and the report was written, whatever the verdicts.
1  ``--require-ready`` was given and at least one gate is not PASS.
2  the report could not be written.

Usage
-----
    python backend/scripts/qg_explanation_pilot_preflight.py \
        --out deliverables/qg_explanation_pilot_20261129/phase_qg_preflight.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

PASS = 'PASS'
BLOCKED = 'BLOCKED'
UNVERIFIABLE = 'UNVERIFIABLE'
NOT_APPLICABLE = 'NOT_APPLICABLE'

#: One representative per response format, plus the abstention. Chosen from the
#: persisted candidates rather than invented, so the pilot exercises the record
#: the renderer already reads. ``NUMERIC_RANGE_OPTIONS`` has no entry because no
#: such candidate has ever been persisted — see the note in ``select_representatives``.
REPRESENTATIVES = {
    # LIVE, packet-bound, DRAFT. A long stem carrying a price and two bundled
    # conditions, so the explanation has something substantive to ground.
    'SINGLE_CHOICE': 'ba295750-8fa2-5a68-a334-009da4b6d107',
    # LIVE, packet-bound, DRAFT. Exercises the selection-limit branch.
    'MULTIPLE_CHOICE': '43c88886-9aa2-580b-bdb4-fcb842f4e080',
    # LIVE, packet-bound, DRAFT. Two named alternatives with no ordinal family.
    'BINARY_CHOICE': '0a52b3b9-ead4-51f4-bb95-eb9e0b82afe1',
    # LIVE, packet-bound, DRAFT. Also the real invalid-format case: the stem asks
    # the respondent to "describe", which a closed option set cannot receive.
    'ORDERED_SCALE': '7574311c-bf0c-539c-8315-2837e1a7f392',
    # LIVE, packet-bound, ABSTAIN_NEEDS_REVIEW with no option set and no stem.
    'ABSTENTION': '2077ad6c-5ff8-5ea5-83e7-2e1084ce0d08',
}


def _gate(name, status, detail, evidence=None):
    return {'gate': name, 'status': status, 'detail': detail,
            'evidence': evidence or {}}


#: The actor that owns the persisted candidates. RLS is bound to this value for
#: every read, so the preflight sees exactly what the API would see for them.
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'

#: The projection ``build_input`` needs. Kept here rather than imported from the
#: service's private ``_SELECT`` so a change to the service's query shape cannot
#: silently change what the preflight measures.
_SELECT = """
    select c.candidate_id, c.assessment_id, c.response_format,
           c.candidate_json, c.execution_mode, c.prompt_version,
           c.prompt_sha256, c.context_packet_hash, c.model_returned,
           c.structural_status, c.semantic_status, c.provenance_status,
           c.measurement_id, c.measurement_version, c.measurement_basis,
           c.objective_id, c.objective_decision_id,
           b.packet_json
      from public.m2_qg_candidates c
      left join public.m2_business_contexts b on b.context_id = c.context_id
     where c.candidate_id = :candidate
"""


def _engine():
    """An engine on the preview database, or a reason it could not be built."""
    from dotenv import dotenv_values
    from sqlalchemy import create_engine

    env_path = ROOT / 'var/e2e/pg18/app_pg18.env'
    if not env_path.exists():
        return None, f'no connection file at {env_path}'
    env = dotenv_values(env_path)
    dsn = env.get('DATABASE_URL')
    if not dsn:
        return None, 'DATABASE_URL absent from the connection file'
    return create_engine(dsn, pool_pre_ping=True), None


def _bind(conn):
    """Scope the session to the owning actor, matching the API's read path."""
    from sqlalchemy import text

    conn.execute(text("select set_config('project1.actor_id', :actor, false)"),
                 {'actor': ACTOR})


# --------------------------------------------------------------------------
# G1 — prompt identity and immutability
# --------------------------------------------------------------------------
def gate_prompt_identity() -> dict:
    """Both identities must match their pins, or the reviewed text is not the sent text."""
    from sitewise.project1 import qg_explanation_prompt as p

    actual_hash = p.prompt_sha256()
    actual_fp = p.registry_fingerprint()
    registered = p.is_registered()
    hash_ok = actual_hash == p.EXPECTED_PROMPT_SHA256
    fp_ok = actual_fp == p.EXPECTED_REGISTRY_FINGERPRINT
    ok = hash_ok and fp_ok and registered
    return _gate(
        'G1_PROMPT_IDENTITY',
        PASS if ok else BLOCKED,
        ('Both prompt identities match their pins and the prompt is registered.'
         if ok else
         'A prompt identity does not match its pin, or the prompt is not registered.'),
        {
            'prompt_version': p.PROMPT_VERSION,
            'instruction_sha256': actual_hash,
            'instruction_sha256_expected': p.EXPECTED_PROMPT_SHA256,
            'instruction_sha256_matches': hash_ok,
            'registry_fingerprint': actual_fp,
            'registry_fingerprint_expected': p.EXPECTED_REGISTRY_FINGERPRINT,
            'registry_fingerprint_matches': fp_ok,
            'registered': registered,
            'request_schema_version': p.REQUEST_SCHEMA_VERSION,
            'output_schema_version': p.OUTPUT_SCHEMA_VERSION,
        })


# --------------------------------------------------------------------------
# G2 — evidence completeness per representative
# --------------------------------------------------------------------------
def _load_representatives():
    """Read the representative rows under the owning actor's RLS policy.

    Returns ``(rows_by_id, error)``. A database that cannot be reached is an
    error, not an empty result: an empty result would make every candidate look
    absent and every gate that depends on them look satisfied by vacuity.
    """
    from sqlalchemy import text

    engine, error = _engine()
    if error is not None:
        return None, error
    rows = {}
    with engine.connect() as conn:
        _bind(conn)
        for candidate_id in REPRESENTATIVES.values():
            row = conn.execute(text(_SELECT),
                               {'candidate': candidate_id}).mappings().first()
            if row is not None:
                rows[str(row['candidate_id'])] = dict(row)
    engine.dispose()
    return rows, None


def gate_evidence(rows, error) -> dict:
    """Every representative must carry a complete request before dispatch."""
    from sqlalchemy import text

    from sitewise.project1.qg_explanation_prompt import evidence_report
    from sitewise.project1.qg_explanation_service import build_input

    if error is not None:
        return _gate('G2_EVIDENCE_COMPLETENESS', UNVERIFIABLE,
                     f'The database could not be read: {error}. '
                     'Completeness is unknown, which is not the same as satisfied.',
                     {'error': error})

    engine, engine_error = _engine()
    if engine_error is not None:
        return _gate('G2_EVIDENCE_COMPLETENESS', UNVERIFIABLE,
                     f'The database could not be reached: {engine_error}.',
                     {'error': engine_error})

    per_candidate = {}
    with engine.connect() as conn:
        _bind(conn)
        for role, candidate_id in REPRESENTATIVES.items():
            row = conn.execute(text(_SELECT),
                               {'candidate': candidate_id}).mappings().first()
            if row is None:
                per_candidate[role] = {
                    'candidate_id': candidate_id,
                    'status': UNVERIFIABLE,
                    'detail': 'The candidate is not visible to the owning actor.',
                }
                continue
            input_, refusal = build_input(conn, dict(row))
            if input_ is None:
                per_candidate[role] = {
                    'candidate_id': candidate_id,
                    'format': row['response_format'],
                    'status': BLOCKED,
                    'detail': f'The record cannot ground an explanation: {refusal}.',
                    'refusal_code': refusal,
                }
                continue
            report = evidence_report(input_)
            per_candidate[role] = {
                'candidate_id': candidate_id,
                'format': row['response_format'],
                'decision': input_.decision,
                'execution_mode': input_.execution_mode,
                'status': PASS if report['complete'] else BLOCKED,
                'detail': ('The request is complete for this record.'
                           if report['complete'] else
                           'The request is missing fields, so a model would answer '
                           'them from priors.'),
                'evidence_report': report,
            }
    engine.dispose()

    statuses = [v['status'] for v in per_candidate.values()]
    if all(s == PASS for s in statuses):
        overall = PASS
        detail = 'Every representative carries a complete request.'
    elif any(s == BLOCKED for s in statuses):
        overall = BLOCKED
        detail = 'At least one representative cannot be dispatched on its own record.'
    else:
        overall = UNVERIFIABLE
        detail = 'At least one representative could not be measured.'

    missing_formats = [f for f in ('BINARY_CHOICE', 'MULTIPLE_CHOICE',
                                   'NUMERIC_RANGE_OPTIONS', 'ORDERED_SCALE',
                                   'SINGLE_CHOICE')
                       if f not in {v.get('format') for v in per_candidate.values()}]
    return _gate('G2_EVIDENCE_COMPLETENESS', overall, detail, {
        'per_candidate': per_candidate,
        'formats_without_a_persisted_representative': missing_formats,
        'note': ('A format listed above has no persisted candidate, so the pilot '
                 'cannot exercise it from real data. It is covered by an authored '
                 'fixture in the test suite, which is weaker evidence: a fixture '
                 'proves the renderer handles the shape, not that generation ever '
                 'produced it.'),
    })


# --------------------------------------------------------------------------
# G3 — disclosure purpose
# --------------------------------------------------------------------------
def gate_disclosure_purpose() -> dict:
    """No existing purpose may be reused for this stage.

    ``validate_synthetic`` binds purpose AND schema AND stage AND prompt version
    together. Reusing the EE-01 explanation purpose would require changing
    ``EXPLANATION_SCHEMA_VERSION``, which is the one thing that stops an EE-01
    grant being presented as authority for a different stage.
    """
    from sitewise.project1 import disclosure as d

    existing = [
        {'stage': 'BDJ', 'purpose': 'SYNTHETIC_BDJ_DIAGNOSTIC',
         'schema': '(the BDJ diagnostic packet)'},
        {'stage': 'QG', 'purpose': d.QG_PURPOSE, 'schema': d.QG_SCHEMA_VERSION},
        {'stage': 'EXPLANATION', 'purpose': d.EXPLANATION_PURPOSE,
         'schema': d.EXPLANATION_SCHEMA_VERSION,
         'prompt_version': d.EXPLANATION_PROMPT_VERSION},
        {'stage': 'ROUTING_DESIGN', 'purpose': d.RD_PURPOSE,
         'schema': d.RD_SCHEMA_VERSION, 'prompt_version': d.RD_PROMPT_VERSION},
    ]
    from sitewise.project1 import qg_explanation_prompt as p
    required = {
        'purpose': None,
        'schema': p.REQUEST_SCHEMA_VERSION,
        'stage': p.INTENDED_STAGE,
        'prompt_version': p.PROMPT_VERSION,
    }
    reusable = [e for e in existing if e.get('schema') == required['schema']]
    return _gate(
        'G3_DISCLOSURE_PURPOSE',
        BLOCKED,
        'No disclosure purpose authorises a QG-explanation dispatch. The four '
        'existing purposes bind a different packet schema, and the purpose check '
        'in validate_synthetic compares purpose, schema, stage and prompt version '
        'together. Reusing one would either fail that check or require weakening '
        'it.',
        {
            'existing_purposes': existing,
            'required': required,
            'purposes_matching_the_required_schema': reusable,
            'blocked_by': 'DISCLOSURE_PURPOSE_MISMATCH',
            'owner_action': 'Authorise a QG-explanation purpose and its packet '
                            'schema, then add the matching branch to '
                            'disclosure.validate_synthetic.',
        })


# --------------------------------------------------------------------------
# G4 — model identity
# --------------------------------------------------------------------------
def gate_model_identity() -> dict:
    """A model may only receive business information if an authorisation names it."""
    from sitewise.project1.provider import ENDPOINT, MODEL
    from sitewise.core.config import settings

    return _gate(
        'G4_MODEL_IDENTITY',
        BLOCKED,
        f'The dispatch model is {MODEL}, but no authorisation names it for this '
        'stage. validate_synthetic compares model and endpoint against expected '
        'values, so an un-named model is refused rather than defaulted.',
        {
            'model': MODEL,
            'endpoint': ENDPOINT,
            'fallback_model': settings.tokenharbor_fallback_model,
            'fallback_enabled': settings.tokenharbor_fallback_enabled,
            'model_identity_exception': settings.tokenharbor_model_identity_exception,
            'cost_ceiling_usd_per_attempt': settings.tokenharbor_cost_ceiling_usd,
            'max_tokens': settings.tokenharbor_max_tokens,
            'blocked_by': 'DISCLOSURE_MODEL_MISMATCH',
            'owner_action': 'Name the model and endpoint in the QG-explanation '
                            'authorisation, and state whether the fallback model is '
                            'covered by the same grant.',
        })


# --------------------------------------------------------------------------
# G5 — data classification
# --------------------------------------------------------------------------
def gate_data_classification(rows, error) -> dict:
    """Every packet the pilot would send must be synthetic and purpose-bound."""
    from sitewise.project1.disclosure import EXPLANATION_PURPOSE, QG_PURPOSE

    if error is not None:
        return _gate('G5_DATA_CLASSIFICATION', UNVERIFIABLE,
                     f'The database could not be read: {error}.',
                     {'error': error})

    from sqlalchemy import text

    engine, engine_error = _engine()
    if engine_error is not None:
        return _gate('G5_DATA_CLASSIFICATION', UNVERIFIABLE,
                     f'The database could not be reached: {engine_error}.',
                     {'error': engine_error})
    with engine.connect() as conn:
        _bind(conn)
        purposes = [{'purpose': r[0], 'lifecycle_status': r[1], 'rows': r[2]}
                    for r in conn.execute(text(
                        'select purpose, lifecycle_status, count(*) '
                        'from public.m2_business_contexts '
                        'group by 1,2 order by 1,2')).fetchall()]
    engine.dispose()

    used = {p['purpose'] for p in purposes}
    # The packets were built for a different stage than the one this pilot would
    # dispatch. That is a relabelling hazard, not a formality: the class a packet
    # was created under is what the owner consented to.
    foreign = sorted(used - {QG_PURPOSE, EXPLANATION_PURPOSE})
    return _gate(
        'G5_DATA_CLASSIFICATION',
        BLOCKED,
        'Every stored packet is classed SYNTHETIC under another stage\'s purpose. '
        'Sending one to explain a QG candidate would reclassify it, so the pilot '
        'needs either a packet built under a QG-explanation purpose or an explicit '
        'owner statement that the existing synthetic classification carries over.',
        {
            'packet_purposes_present': purposes,
            'purposes_outside_qg_and_explanation': foreign,
            'synthetic_flag_on_assessments': 'absent — m2_assessments has no '
                                             'synthetic-data column',
            'blocked_by': 'DISCLOSURE_SOURCE_CLASS_INVALID',
            'owner_action': 'State the data classification for QG explanation and '
                            'whether existing synthetic packets may be reused.',
        })


# --------------------------------------------------------------------------
# G6 — spending limit
# --------------------------------------------------------------------------
def gate_spending_limit() -> dict:
    """The pilot needs slots that RD has not already spent.

    ``budget.py`` states the ceiling is not a flag and cannot be raised at run
    time. It is also a single global ledger with no per-workstream partition, so
    "separate from RD" cannot be satisfied by the existing mechanism.
    """
    from sitewise.project1 import budget

    status = budget.status()
    # This was `6  # five formats plus the abstention`. The comment counted five
    # formats, but only four have a representative in this database — there is no
    # NUMERIC_RANGE_OPTIONS candidate at all (Phase 4, format_reachability) — so
    # the pilot is four formats plus the abstention, which is five. The directive
    # authorises five, so the request is read from the one place it is stated
    # rather than restated here, where it drifted from its own arithmetic.
    requested = budget.QG_EXPLANATION_PILOT_REQUEST
    exhausted = status['remaining'] <= 0
    return _gate(
        'G6_SPENDING_LIMIT',
        BLOCKED,
        (f'The ledger is exhausted: {status["spent"]}/{status["authorized_limit"]} '
         f'spent, {status["remaining"]} remaining. The pilot requests {requested} '
         'slots and none are available. The ledger is also a single global '
         'counter with no per-workstream partition, so the requested separation '
         'from RD does not exist as a mechanism.'
         if exhausted else
         f'{status["remaining"]} slots remain, but the ledger is a single global '
         'counter with no per-workstream partition, so the requested separation '
         'from RD does not exist as a mechanism.'),
        {
            'authorized_limit': status['authorized_limit'],
            'spent': status['spent'],
            'remaining': status['remaining'],
            'state_limit_matches_authorized': status['limit_matches_authorized'],
            'attempts_preserved': status['attempts_preserved'],
            'requested_for_this_pilot': requested,
            'ledger_path': str(budget.DEFAULT_STATE_PATH),
            'per_workstream_partition_exists': False,
            'blocked_by': 'BudgetExhausted',
            'owner_action': (f'Authorise {requested} additional attempts for QG '
                             'explanation and state whether they are a separate '
                             'ledger or an increase to the single ceiling. A '
                             'separate ledger path is mechanically possible '
                             '(reserve() accepts one) but it is a new authorised '
                             'ceiling, not a configuration change, so it needs the '
                             'same decision as raising the limit.'),
        })


# --------------------------------------------------------------------------
# G7 — stage registration
# --------------------------------------------------------------------------
def gate_stage_registration() -> dict:
    """An unregistered stage cannot reserve an attempt — at two independent layers.

    The Python allow-list is the obvious one. The database CHECK on
    ``project1_ai.attempts.stage`` is the one that matters more: adding the stage
    to ``_ALLOWED_STAGES`` without migrating the constraint moves the failure from
    a clean ``MODEL_STAGE_UNREGISTERED`` to an IntegrityError inside ``reserve()``,
    after the attempt row has been composed. Reporting both together is the point
    of this gate, because fixing one alone produces a worse error than either.
    """
    from sqlalchemy import text

    from sitewise.project1 import qg_explanation_prompt as p
    from sitewise.project1.ledger import _ALLOWED_STAGES

    registered = p.INTENDED_STAGE in _ALLOWED_STAGES

    db_evidence = {'readable': False, 'admits_intended_stage': None,
                   'constraint_definition': None, 'error': None}
    engine, error = _engine()
    if error is not None:
        db_evidence['error'] = error
    else:
        try:
            with engine.connect() as conn:
                row = conn.execute(text(
                    "select pg_get_constraintdef(oid) "
                    "from pg_constraint "
                    "where conrelid = 'project1_ai.attempts'::regclass "
                    "  and conname = 'attempts_stage_check'")).first()
            if row is None:
                db_evidence['error'] = 'no attempts_stage_check constraint found'
            else:
                definition = row[0]
                db_evidence.update({
                    'readable': True,
                    'constraint_definition': definition,
                    # A substring test, not a parse: the constraint is a simple
                    # ARRAY[...] literal and the quoted name either appears or not.
                    'admits_intended_stage': f"'{p.INTENDED_STAGE}'" in definition,
                })
        except Exception as exc:  # noqa: BLE001 - any failure is the same unknown
            db_evidence['error'] = f'{type(exc).__name__}: {exc}'
        finally:
            engine.dispose()

    db_blocked = db_evidence['admits_intended_stage'] is False
    ok = registered and not db_blocked
    if ok:
        detail = (f'{p.INTENDED_STAGE} is registered in both the Python allow-list '
                  'and the database constraint.')
    elif not registered and db_blocked:
        detail = (f'{p.INTENDED_STAGE} is absent from the Python allow-list AND from '
                  'the attempts stage CHECK. Both must change together: fixing only '
                  'the allow-list moves the refusal from MODEL_STAGE_UNREGISTERED to '
                  'an IntegrityError after the attempt row is composed.')
    elif not registered:
        detail = (f'{p.INTENDED_STAGE} is not in the ledger stage allow-list, so '
                  'reserve() raises MODEL_STAGE_UNREGISTERED before any socket.')
    else:
        detail = (f'{p.INTENDED_STAGE} is in the allow-list but the database CHECK '
                  'refuses it, so reserve() fails at INSERT.')

    blockers = []
    if not registered:
        blockers.append('MODEL_STAGE_UNREGISTERED')
    if db_blocked:
        blockers.append('attempts_stage_check')
    if ok:
        blockers = []

    return _gate(
        'G7_STAGE_REGISTRATION',
        PASS if ok else BLOCKED,
        detail,
        {
            'intended_stage': p.INTENDED_STAGE,
            'allowed_stages': sorted(_ALLOWED_STAGES),
            'registered_in_python': registered,
            'database_constraint': db_evidence,
            'blocked_by': blockers or None,
            'owner_action': (None if ok else
                             'Add QG_EXPLANATION to _ALLOWED_STAGES (a code change) '
                             'AND migrate attempts_stage_check (a schema change on a '
                             'table the application role does not own, so it needs '
                             'the same owner as the pending V10 migration).'),
        })


# --------------------------------------------------------------------------
# G8 — no dispatch happened
# --------------------------------------------------------------------------
def gate_no_dispatch() -> dict:
    """A negative fact worth recording: the pilot has not called anyone."""
    return _gate(
        'G8_NO_DISPATCH_ATTEMPTED', PASS,
        'This script opens no socket. dispatch_attempted is false and '
        'provider_calls is 0 by construction.',
        {'dispatch_attempted': False, 'provider_calls': 0,
         'transport_imported': False, 'network_calls': 0})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', required=True,
                    help='path to write the preflight report to')
    ap.add_argument('--require-ready', action='store_true',
                    help='exit 1 when any gate is not PASS')
    args = ap.parse_args(argv)

    rows, error = _load_representatives()

    gates = [
        gate_prompt_identity(),
        gate_evidence(rows, error),
        gate_disclosure_purpose(),
        gate_model_identity(),
        gate_data_classification(rows, error),
        gate_spending_limit(),
        gate_stage_registration(),
        gate_no_dispatch(),
    ]

    blocked = [g['gate'] for g in gates if g['status'] == BLOCKED]
    unverifiable = [g['gate'] for g in gates if g['status'] == UNVERIFIABLE]
    ready = not blocked and not unverifiable

    report = {
        'report': 'qg-explanation-pilot-preflight/1',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'intended_stage': 'QG_EXPLANATION',
        'dispatch_attempted': False,
        'provider_calls': 0,
        'ready_to_dispatch': ready,
        'summary': {
            'gates': len(gates),
            'pass': sum(1 for g in gates if g['status'] == PASS),
            'blocked': blocked,
            'unverifiable': unverifiable,
        },
        'representatives': REPRESENTATIVES,
        'gates': gates,
        'interpretation': (
            'A BLOCKED gate is not a defect in the prompt, the renderer or the '
            'validator. It is an authorisation that does not exist yet. The '
            'deterministic layer needs none of these gates, because it dispatches '
            'nothing; that is why it can be complete while the pilot is not.'
        ),
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        out.write_text(json.dumps(report, indent=2, sort_keys=False) + '\n',
                       encoding='utf-8')
    except OSError as exc:
        print(f'could not write {out}: {exc}', file=sys.stderr)
        return 2

    width = max(len(g['gate']) for g in gates)
    for g in gates:
        print(f'{g["gate"]:<{width}}  {g["status"]}')
    print(f'\nready_to_dispatch={ready}  written to {out}')

    if args.require_ready and not ready:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
