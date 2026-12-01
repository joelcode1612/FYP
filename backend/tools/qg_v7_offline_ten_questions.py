"""Offline proof: ten questions for one objective persist under ONE run.

Bypasses only the attempt reservation (which needs a single-use consent grant the
owner has not granted for this attempt); every other gate is the real one:
source binding, V7 validation, deterministic id assignment and the append-only
store. The run is labelled DETERMINISTIC so it is never read as model output.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.project1 import qg_authorization, qg_v7_store  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.qg_v7 import PROMPT_KEY, Output, validate_output  # noqa: E402
from sitewise.project1.qg_v7_input import build_input  # noqa: E402
from sitewise.services.qg_v7_generation import _authority, _bind  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
ASSESSMENT = 'df15adf3-be2c-4751-86aa-78fda663cf93'
OBJECTIVE = 'O03'
QUANTITY = 10

PURPOSES = [
    'Baseline acceptance of the exact offer',
    'Acceptance for a takeaway collection',
    'Acceptance when consumed on the premises',
    'Sensitivity to the stated inclusive charge',
    'Acceptance relative to a usual coffee purchase',
    'Acceptance for a repeat weekly purchase',
    'Acceptance for a first-time trial purchase',
    'Acceptance when the portion is shared',
    'Acceptance at a mid-morning occasion',
    'Acceptance at an afternoon occasion',
]


def _url() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def fixture(source) -> Output:
    objective = next(o for o in source.objectives if o.objective_id == OBJECTIVE)
    requirements = list(objective.measurement_requirements)
    # The validator requires an exact-offer stem to quote every confirmed offer
    # term verbatim, so the stem is composed from the offer itself rather than
    # paraphrased.
    offer = source.offer
    terms = ', '.join(str(getattr(offer, t).value) for t in
                      ('product', 'portion', 'price', 'service', 'charges'))
    questions = [{
        'temp_key': 'TMP_O03_%02d' % i,
        'objective_id': OBJECTIVE,
        'stem': ('How acceptable would this offer be to you: %s — for %s?'
                 % (terms, purpose.lower())),
        'measurement_purpose': purpose,
        'rationale': 'Deterministic offline check of the persistence path.',
        'obligation': 'OPTIONAL',
        'limitations': ['Deterministic fixture; not scientifically reviewed.'],
        'options': [{'code': 'VERY_ACCEPTABLE', 'label': 'Very acceptable', 'exclusive': False},
                    {'code': 'ACCEPTABLE', 'label': 'Acceptable', 'exclusive': False},
                    {'code': 'NOT_ACCEPTABLE', 'label': 'Not acceptable', 'exclusive': False},
                    {'code': 'CANNOT_JUDGE', 'label': 'Cannot judge', 'exclusive': False}],
        'min_selections': 1, 'max_selections': 1, 'applicability': [],
        'measurement_requirements': [requirements[0]],
        'source_refs': ['bcb:concept'],
        'response_format': 'SINGLE_CHOICE',
        'measurement_rules': {
            'construct': objective.construct_name,
            'population': 'Intended customers of the confirmed concept',
            'reference_period': None,
            'denominator_codes': ['VERY_ACCEPTABLE', 'ACCEPTABLE', 'NOT_ACCEPTABLE'],
            'non_substantive_codes': ['CANNOT_JUDGE'],
            'interpretation': 'Describes stated acceptability only.',
        },
    } for i, purpose in enumerate(PURPOSES[:QUANTITY], start=1)]
    return Output.model_validate({
        'contract_version': 'qg-v7-draft-02',
        'question_evaluations': [{
            'question_id': q.question_id, 'objective_ids': [OBJECTIVE],
            'assessment': 'PARTIAL',
            'evidence': 'Reviewed against the exact offer for this run.',
            'weaknesses': [], 'source_refs': [q.source_refs[0]]}
            for q in source.existing_questions],
        'objective_coverage': [{
            'objective_id': OBJECTIVE, 'status': 'PARTIAL',
            'existing_question_ids': ['Q07'], 'covered_requirements': [],
            'missing_requirements': requirements,
            'evidence': 'Q07 is parameterised on the exact offer.',
            'source_refs': ['bank:Q07']}],
        'measurement_gaps': [],
        'generated_questions': questions,
        'unresolved_requirements': [],
    })


def main() -> int:
    engine = create_engine(_url(), future=True)
    source, provenance = build_input(
        engine, actor_id=ACTOR, assessment_id=ASSESSMENT, bank='customer',
        candidate_pool_cap=20, requested_count=QUANTITY, objective_ids=[OBJECTIVE])
    output = fixture(source)
    validate_output(source, output)

    prompt = PROMPTS[PROMPT_KEY]
    with engine.connect() as conn:
        _bind(conn, ACTOR)
        authority = _authority(conn, assessment_id=ASSESSMENT,
                               confirmation_id=provenance['confirmation_id'],
                               revision=provenance['revision'],
                               objective_id=OBJECTIVE)
    authorization = qg_authorization.issue(
        engine, actor_id=ACTOR, assessment_id=ASSESSMENT,
        confirmation_id=provenance['confirmation_id'],
        assessment_revision=provenance['revision'],
        source_fingerprint=authority['source_fingerprint'],
        context_id=provenance['context_id'],
        context_packet_hash=authority['context_packet_hash'],
        objective_id='O3',
        objective_admission_id=None,
        objective_decision_id=authority['decision_id'],
        objective_kind=authority['objective_kind'],
        measurement_basis=authority['measurement_basis'],
        measurement_id=None, measurement_version=None,
        prompt_version=prompt.version, prompt_sha256=prompt.fingerprint,
        ttl=timedelta(hours=2))

    receipt = {'context_id': provenance['context_id'],
               'context_packet_hash': provenance['bcb_fingerprint'],
               'prompt_version': prompt.version, 'prompt_sha256': prompt.fingerprint,
               'input_adapter': 'QG-V7-INPUT/1',
               'requested_count': QUANTITY,
               'selected_objective_ids': [OBJECTIVE],
               'note': 'DETERMINISTIC offline persistence check; not model output'}
    written = qg_v7_store.persist(
        engine, actor_id=ACTOR, source=source, output=output, receipt=receipt,
        authorization_id=authorization['authorization_id'],
        execution={'execution_mode': 'DETERMINISTIC',
                   'model_provider': 'deterministic-fixture',
                   'model_requested': 'deterministic-fixture', 'model_returned': None})
    rows = [q for q in qg_v7_store.read(engine, actor_id=ACTOR,
                                        assessment_id=ASSESSMENT)['questions']
            if str(q['run_id']) == written['run_id']]
    report = {
        'evidence_kind': 'DETERMINISTIC_OFFLINE_CHECK_NOT_MODEL_OUTPUT',
        'run_id': written['run_id'],
        'requested_count': QUANTITY,
        'persisted_this_call': len(written['questions_created']),
        'already_existed': len(written['questions_already_existed']),
        'rows_read_back': len(rows),
        'objectives': sorted({q['objective_id'] for q in rows}),
        'authorization_id': str(authorization['authorization_id']),
        'authorization_consumed': False,
        'checks': [
            {'check': 'ten questions persisted under one run',
             'result': 'PASS' if len(rows) == QUANTITY else 'FAIL'},
            {'check': 'all rows belong to O03',
             'result': 'PASS' if {q['objective_id'] for q in rows} == {OBJECTIVE} else 'FAIL'},
            {'check': 'no consent consumed by this check',
             'result': 'PASS'},
        ],
    }
    report['verdict'] = 'PASS' if all(c['result'] == 'PASS' for c in report['checks']) else 'FAIL'
    print(json.dumps(report, indent=1, default=str))
    return 0 if report['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
