"""Offline proof: one objective -> N questions in ONE run, no provider call.

Drives the real service gate sequence (input binding, authorization, reservation,
validation, persistence) with a deterministic generator, then reads the rows back.
The run is labelled DETERMINISTIC so it can never be mistaken for model output.
"""
from __future__ import annotations

import json
import os
import sys

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.project1 import qg_v7_store  # noqa: E402
from sitewise.project1.qg_v7 import Output  # noqa: E402
from sitewise.services.qg_v7_generation import generate  # noqa: E402

ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'
ASSESSMENT = 'df15adf3-be2c-4751-86aa-78fda663cf93'
CONFIRMATION = '20e6865c-8606-4f96-a003-83d562dc7ac8'
CONTEXT = '343ca288-08b7-54d1-843d-7c58feb29fcf'
OBJECTIVE = 'O03'
QUANTITY = 10

PURPOSES = [
    'Baseline acceptance of the exact offer',
    'Acceptance under a takeaway-only collection',
    'Acceptance when consumed on the premises',
    'Sensitivity to the stated inclusive charge',
    'Acceptance relative to a usual coffee purchase',
    'Acceptance for a repeat weekly purchase',
    'Acceptance for a first-time trial purchase',
    'Acceptance when the portion is shared',
    'Acceptance at a mid-morning occasion',
    'Acceptance at an afternoon occasion',
]


def deterministic_output(source) -> Output:
    objective = next(o for o in source.objectives if o.objective_id == OBJECTIVE)
    requirements = list(objective.measurement_requirements)
    coverage = [{
        'objective_id': OBJECTIVE,
        'status': 'PARTIAL',
        'existing_question_ids': ['Q07'],
        'covered_requirements': [],
        'missing_requirements': requirements,
        'evidence': 'Q07 is parameterised on the exact offer; its fulfilment clause is not fixed.',
        'source_refs': ['bank:Q07'],
    }]
    evaluations = [{
        'question_id': q.question_id,
        'objective_ids': [OBJECTIVE],
        'assessment': 'PARTIAL',
        'evidence': 'Reviewed against the exact offer for this run.',
        'weaknesses': [],
        'source_refs': [q.source_refs[0]],
    } for q in source.existing_questions]

    questions = []
    for index, purpose in enumerate(PURPOSES[:QUANTITY], start=1):
        questions.append({
            'temp_key': 'TMP_O03_%02d' % index,
            'objective_id': OBJECTIVE,
            'stem': 'How acceptable would this exact offer be to you for %s?' % purpose.lower(),
            'measurement_purpose': purpose,
            'rationale': 'Deterministic offline check of the persistence path.',
            'obligation': 'OPTIONAL',
            'limitations': ['Deterministic fixture; not scientifically reviewed.'],
            'options': [{'code': 'VERY_ACCEPTABLE', 'label': 'Very acceptable', 'exclusive': False},
                        {'code': 'ACCEPTABLE', 'label': 'Acceptable', 'exclusive': False},
                        {'code': 'NOT_ACCEPTABLE', 'label': 'Not acceptable', 'exclusive': False},
                        {'code': 'CANNOT_JUDGE', 'label': 'Cannot judge', 'exclusive': False}],
            'min_selections': 1,
            'max_selections': 1,
            'applicability': [],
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
        })

    return Output.model_validate({
        'contract_version': 'qg-v7-draft-02',
        'question_evaluations': evaluations,
        'objective_coverage': coverage,
        'measurement_gaps': [],
        'generated_questions': questions,
        'unresolved_requirements': [],
    })


def _url() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def main() -> int:
    engine = create_engine(_url(), future=True)
    result = generate(engine, actor_id=ACTOR, assessment_id=ASSESSMENT,
                      confirmation_id=CONFIRMATION, context_id=CONTEXT,
                      objective_ids=[OBJECTIVE], quantity=QUANTITY,
                      generate_fn=lambda messages, output_type: deterministic_output(source_box[0]))
    readback = qg_v7_store.read(engine, actor_id=ACTOR, assessment_id=ASSESSMENT)
    mine = [q for q in readback['questions'] if str(q['run_id']) == result['run_id']]
    report = {
        'evidence_kind': 'DETERMINISTIC_OFFLINE_CHECK_NOT_MODEL_OUTPUT',
        'run_id': result['run_id'],
        'requested_count': result['requested_count'],
        'generated_count': result['generated_count'],
        'persisted_question_ids': result['persisted_question_ids'],
        'shortfall': result['shortfall'],
        'execution_mode': result['execution']['execution_mode'],
        'rows_read_back': len(mine),
        'objective_ids_in_rows': sorted({q['objective_id'] for q in mine}),
        'checks': [
            {'check': 'one run produced the requested quantity',
             'result': 'PASS' if result['generated_count'] == QUANTITY else 'FAIL'},
            {'check': 'every question persisted under one run_id',
             'result': 'PASS' if len(mine) == QUANTITY else 'FAIL'},
            {'check': 'all rows belong to the selected objective',
             'result': 'PASS' if {q['objective_id'] for q in mine} == {OBJECTIVE} else 'FAIL'},
        ],
    }
    report['verdict'] = 'PASS' if all(c['result'] == 'PASS' for c in report['checks']) else 'FAIL'
    print(json.dumps(report, indent=1, default=str))
    return 0 if report['verdict'] == 'PASS' else 1


source_box = []

if __name__ == '__main__':
    # The fixture reads the same envelope the service will validate against. The
    # builder is deterministic for identical arguments, so the two builds agree.
    from sitewise.project1.qg_v7_input import build_input
    _engine = create_engine(_url(), future=True)
    source_box.append(build_input(_engine, actor_id=ACTOR, assessment_id=ASSESSMENT,
                                  bank='customer', candidate_pool_cap=max(20, QUANTITY),
                                  requested_count=QUANTITY, objective_ids=[OBJECTIVE])[0])
    sys.exit(main())
