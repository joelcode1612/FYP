"""Prove QG V7 persistence, decisions and AR readback against the real tables.

IMPORTANT: the output written here is DETERMINISTIC — it is a hand-built envelope
that satisfies the contract, used to prove the *storage and review mechanics*.
It is NOT model evidence and must never be reported as an LLM result. The live
provider run is recorded separately and is currently a refusal (truncation).

Steps: build the real input -> persist a DETERMINISTIC run with two questions for
one objective -> read back -> approve one, reject one -> prove a second decision
is refused -> build a TransitionDesign from the approved pool and validate it.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta

from sqlalchemy import create_engine

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from sitewise.project1 import qg_authorization, qg_v7_store  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld, digest  # noqa: E402
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.qg_v7 import (  # noqa: E402
    CandidateService, Output, PROMPT_KEY, validate_output,
)
from sitewise.project1.qg_v7_input import build_input  # noqa: E402
from sitewise.project1.qg_v7_transition_adapter import check_approved_pool  # noqa: E402
from sitewise.project1.routing_design_engine import (  # noqa: E402
    AnswerCondition, QuestionTransition, TransitionDesign, TransitionQuestion,
    TransitionTerminal, validate_transition_design,
)

ASSESSMENT = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'
ACTOR = '32ef694a-69b0-4863-a77f-b9cf6c056b56'


def _url() -> str:
    for line in open(os.path.join(os.path.dirname(__file__), '..', '.env'), encoding='utf-8'):
        if line.startswith('DATABASE_URL='):
            return line.split('=', 1)[1].strip()
    raise SystemExit('DATABASE_URL not found')


def deterministic_output(source) -> Output:
    """A contract-valid envelope for the real input. Deterministic, not model output."""
    objective = next(o for o in source.objectives if o.eligible())
    requirements = list(objective.measurement_requirements)
    bank_ref = 'bank:' + source.existing_questions[0].question_id

    evaluations = [{
        'question_id': q.question_id,
        'objective_ids': [objective.objective_id],
        'assessment': 'PARTIAL',
        'evidence': 'Deterministic check: this item was reviewed, not measured.',
        'weaknesses': ['Deterministic fixture; no semantic judgement was made.'],
        'source_refs': [q.source_refs[0]],
    } for q in source.existing_questions]

    coverage = [{
        'objective_id': objective.objective_id,
        'status': 'PARTIAL',
        'existing_question_ids': [source.existing_questions[0].question_id],
        'covered_requirements': [],
        'missing_requirements': requirements,
        'evidence': 'Deterministic check: coverage was partitioned, not assessed.',
        'source_refs': [bank_ref],
    }]

    def question(temp_key: str, purpose: str, stem: str, obligation: str,
                 applicability: list[dict]) -> dict:
        return {
            'temp_key': temp_key,
            'objective_id': objective.objective_id,
            'stem': stem,
            'measurement_purpose': purpose,
            'rationale': 'Deterministic storage check, not a research judgement.',
            'obligation': obligation,
            'limitations': ['Deterministic fixture; not scientifically reviewed.'],
            'options': [{'code': 'YES', 'label': 'Yes', 'exclusive': False},
                        {'code': 'NO', 'label': 'No', 'exclusive': False}],
            'min_selections': 1,
            'max_selections': 1,
            'applicability': applicability,
            'measurement_requirements': [requirements[0]],
            'source_refs': ['bcb:concept'],
            'response_format': 'SINGLE_CHOICE',
            'measurement_rules': {
                'construct': objective.construct_name,
                'population': 'Intended customers of the confirmed concept',
                'reference_period': None,
                'denominator_codes': ['YES', 'NO'],
                'non_substantive_codes': [],
                'interpretation': 'Describes stated response only.',
            },
        }

    generated = [
        question('TMP_O01_A', 'First complementary purpose',
                 'Would you consider visiting the proposed outlet?', 'OPTIONAL', []),
        question('TMP_O01_B', 'Second complementary purpose',
                 'Which aspect of the proposed outlet matters most to you?',
                 'CONDITIONAL_REQUIRED',
                 [{'question_ref': 'M2V2-04', 'selected_codes': ['STUDENTS']}]),
    ]

    return Output.model_validate({
        'contract_version': 'qg-v7-draft-02',
        'question_evaluations': evaluations,
        'objective_coverage': coverage,
        'measurement_gaps': [],
        'generated_questions': generated,
        'unresolved_requirements': [],
    })


def main() -> int:
    engine = create_engine(_url(), future=True)
    source, provenance = build_input(engine, actor_id=ACTOR, assessment_id=ASSESSMENT)
    output = deterministic_output(source)
    validate_output(source, output)          # structural gate before any write
    validated = CandidateService().evaluate(
        source=source, expected_binding=source.binding,
        raw_output=output.model_dump(mode='json'))

    prompt = PROMPTS[PROMPT_KEY]
    authorization = qg_authorization.issue(
        engine, actor_id=ACTOR, assessment_id=ASSESSMENT,
        confirmation_id=provenance['confirmation_id'], assessment_revision=provenance['revision'],
        source_fingerprint='57d9197230f65cb5d8fbfc00443bf97c3cf17f24381f1e6296779c6de1a9d4ff',
        context_id=provenance['context_id'],
        context_packet_hash=provenance['bcb_fingerprint'],
        objective_id='O1',
        objective_admission_id='c303394d-9adb-48cc-9b0e-cc3b4cd9e969',
        measurement_id='P1-MEAS-O1-SIMQG', measurement_version='1.0-SIMQG',
        prompt_version=prompt.version, prompt_sha256=prompt.fingerprint,
        ttl=timedelta(hours=2))

    receipt = {'context_id': provenance['context_id'],
               'context_packet_hash': provenance['bcb_fingerprint'],
               'prompt_version': prompt.version, 'prompt_sha256': prompt.fingerprint,
               'input_adapter': 'QG-V7-INPUT/1',
               'validation': validated['output_fingerprint'],
               'note': 'DETERMINISTIC storage check; not model output'}
    execution = {'execution_mode': 'DETERMINISTIC',
                 'model_provider': 'deterministic-fixture',
                 'model_requested': 'deterministic-fixture',
                 'model_returned': None}

    written = qg_v7_store.persist(engine, actor_id=ACTOR, source=source, output=output,
                                 receipt=receipt,
                                 authorization_id=authorization['authorization_id'],
                                 execution=execution)
    readback = qg_v7_store.read(engine, actor_id=ACTOR, assessment_id=ASSESSMENT)
    mine = [q for q in readback['questions'] if str(q['run_id']) == written['run_id']]

    report = {
        'evidence_kind': 'DETERMINISTIC_STORAGE_CHECK_NOT_MODEL_OUTPUT',
        'run': written,
        'run_row': next((r for r in readback['runs'] if str(r['run_id']) == written['run_id']), None),
        'questions_for_objective': [
            {'row': str(q['question_row_id']), 'objective': q['objective_id'],
             'temp_key': q['temp_key'], 'state': q['state'],
             'sha256': q['question_sha256']} for q in mine],
        'checks': [],
    }
    report['checks'].append({'check': 'two questions persisted for one objective',
                             'result': 'PASS' if len(mine) == 2 else 'FAIL',
                             'detail': f'{len(mine)} rows, objective '
                                       f'{sorted({q["objective_id"] for q in mine})}'})

    first, second = mine[0], mine[1]

    def decide_once(row, decision):
        # Re-runnable: a question already decided keeps its decision, because a
        # decision is history, not state the operator may re-take.
        if row['state'] == 'UNDER_REVIEW':
            return qg_v7_store.decide(engine, actor_id=ACTOR,
                                      question_row_id=row['question_row_id'],
                                      decision=decision, note='Deterministic check')
        return {'question_row_id': row['question_row_id'], 'state': row['state'],
                'objective_id': row['objective_id'], 'temp_key': row['temp_key'],
                'note': 'already decided in an earlier run'}

    approved = decide_once(first, 'APPROVED')
    rejected = decide_once(second, 'REJECTED')
    report['decisions'] = [approved, rejected]
    report['checks'].append({'check': 'decisions are APPROVED + REJECTED',
                             'result': 'PASS' if {approved['state'], rejected['state']}
                                       == {'APPROVED', 'REJECTED'} else 'FAIL',
                             'detail': [approved['state'], rejected['state']]})

    try:
        qg_v7_store.decide(engine, actor_id=ACTOR,
                           question_row_id=first['question_row_id'], decision='REJECTED')
    except WorkflowHeld as exc:
        report['checks'].append({'check': 'second decision refused', 'result': 'PASS',
                                 'detail': str(exc)})
    else:
        report['checks'].append({'check': 'second decision refused', 'result': 'FAIL'})

    after = qg_v7_store.read(engine, actor_id=ACTOR, assessment_id=ASSESSMENT)
    states = {str(q['question_row_id']): q['state'] for q in after['questions']
              if str(q['run_id']) == written['run_id']}
    report['checks'].append({'check': 'states read back',
                             'result': 'PASS' if set(states.values()) == {'APPROVED', 'REJECTED'}
                                       else 'FAIL', 'detail': states})

    approved_pool = [q for q in after['questions']
                     if str(q['run_id']) == written['run_id'] and q['state'] == 'APPROVED']
    design_questions = [TransitionQuestion(question_id='M2V2-04',
                                           codes=('STUDENTS', 'OFFICE_WORKERS', 'UNDECIDED'),
                                           required=True,
                                           resolution_codes=('STUDENTS', 'OFFICE_WORKERS',
                                                             'UNDECIDED'))]
    transitions = []
    previous = 'M2V2-04'
    ids = {}
    for index, row in enumerate(approved_pool):
        node = 'S_Q%d' % (index + 1)
        ids[row['temp_key']] = node
        design_questions.append(TransitionQuestion(
            question_id=node, codes=('YES', 'NO'), required=False,
            resolution_codes=('YES', 'NO'),
            applicability=(AnswerCondition('M2V2-04', 'IN', 'STUDENTS'),)
            if row['question_json'].get('applicability') else ()))
        transitions.append(QuestionTransition(source=previous, destination=node))
        previous = node
    transitions.append(QuestionTransition(source=previous, destination='DONE'))
    design = TransitionDesign(configuration_id='QG-V7-C06', revision=1, start='M2V2-04',
                              questions=tuple(design_questions),
                              transitions=tuple(transitions),
                              terminals=(TransitionTerminal(terminal_id='DONE',
                                                            kind='NORMAL_COMPLETE',
                                                            reason='Deterministic check'),))
    validate_transition_design(design)
    from sitewise.project1.qg_v7 import GeneratedQuestion
    pool = [GeneratedQuestion.model_validate(r['question_json']) for r in approved_pool]
    adapter = check_approved_pool(questions=pool,
                                  approved_keys={q.temp_key for q in pool},
                                  assigned_ids=ids, design=design,
                                  respondent_exposure_cap=20)
    report['ar_adapter'] = adapter
    report['checks'].append({'check': 'approved pool validated against TransitionDesign',
                             'result': 'PASS' if adapter['compatibility'] == 'VALIDATED_INTERNAL_DESIGN'
                                       else 'FAIL', 'detail': adapter['compatibility']})

    report['verdict'] = ('PASS' if all(c['result'] == 'PASS' for c in report['checks'])
                         else 'FAIL')
    print(json.dumps(report, indent=1, default=str))
    return 0 if report['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
