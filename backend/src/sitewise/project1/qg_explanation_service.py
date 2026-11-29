"""The QG explanation service: one persisted candidate in, one explanation out.

Read-only. There is no write path here, no provider client, and no dispatcher.
Enabling this module cannot cause a cloud call, because it has nothing to call
with — the same structural refusal ``explanation_prompt`` documents for EE-01.

Where the confirmed facts come from
-----------------------------------
An explanation is only as grounded as the facts it was given, so the service
rebuilds them with the *same builder the generation path used*, from the same
persisted packet. It never constructs facts of its own:

* a proposal objective  -> ``facts_from_objective`` with the persisted
  ``research_objective`` text and the ``decision:<id>`` anchor;
* a fixed registry objective O1..O6 -> ``facts_from_objective`` with the
  construct the registry defines for that id;
* no bound packet -> **no explanation**. Seven of the fourteen stored candidates
  are in this state: they are synthetic fixtures whose business-context packet was
  never persisted in this database. Inventing a fact set for them would produce
  fourteen explanations and thirteen of them would be fiction.
"""
from __future__ import annotations

import json

from sqlalchemy import text

from sitewise.project1.contracts import digest
from sitewise.project1.qg_candidate_adapter import facts_from_objective
from sitewise.project1.qg_explanation_contract import (
    QGExplanationInput,
    QGExplanationOutput,
    insufficient_input_output,
)
from sitewise.project1.qg_explanation_renderer import explain
from sitewise.project1.qg_explanation_validation import validate

READ_CONTRACT = 'qg-explanation-readback/1'

#: States in which an explanation is withheld rather than rendered.
WITHHELD_NO_PACKET = 'QG_EXPLANATION_WITHHELD_NO_CONTEXT_PACKET'
WITHHELD_NO_FACTS = 'QG_EXPLANATION_WITHHELD_FACTS_UNRECONSTRUCTIBLE'
WITHHELD_NOT_FOUND = 'QG_EXPLANATION_CANDIDATE_NOT_FOUND'

_SELECT = """
    SELECT c.candidate_id, c.assessment_id, c.response_format, c.candidate_json,
           c.execution_mode, c.prompt_version, c.prompt_sha256, c.context_packet_hash,
           c.model_returned, c.structural_status, c.semantic_status,
           c.provenance_status, c.measurement_id, c.measurement_version,
           c.measurement_basis, c.context_id, c.candidate_state, c.objective_id,
           c.objective_decision_id,
           b.packet_json
      FROM public.m2_qg_candidates c
      JOIN public.m2_assessments m ON m.id = c.assessment_id
      LEFT JOIN public.m2_business_contexts b ON b.context_id = c.context_id
     WHERE c.assessment_id = :assessment
       AND c.candidate_id = :candidate
       AND m.owner_user_id = :actor
"""


def _bind(conn, actor_id) -> None:
    conn.execute(text("select set_config('project1.actor_id', :actor, true)"),
                 {'actor': str(actor_id)})


def _body(raw) -> dict:
    if isinstance(raw, str):
        return json.loads(raw)
    return raw if isinstance(raw, dict) else {}


def _objective_text(conn, row: dict) -> str | None:
    """The admitted text of the objective this candidate answers.

    A proposal carries its own ``research_objective``. A fixed O1..O6 objective
    carries the construct the registry defines, which is the whole of what that
    objective says — using anything longer would be quoting a document the
    candidate was not generated against.
    """
    objective_id = str(row.get('objective_id') or '')
    if objective_id.startswith('proposal:'):
        proposal_id = objective_id.split(':', 1)[1]
        found = conn.execute(
            text('select research_objective from public.m2_bdj_objective_proposals '
                 'where proposal_id = :id'), {'id': proposal_id}).scalar()
        return str(found) if found else None
    if objective_id in ('O1', 'O2', 'O3', 'O4', 'O5', 'O6'):
        from sitewise.project1 import objective_registry
        return objective_registry.get(objective_id).construct
    return None


def build_input(conn, row: dict) -> tuple[QGExplanationInput | None, str | None]:
    """Assemble the input, or report why it cannot be assembled.

    Returns ``(input, None)`` on success and ``(None, refusal_code)`` when the
    record does not contain enough to ground an explanation.
    """
    packet = row.get('packet_json')
    if isinstance(packet, str):
        packet = json.loads(packet)
    if not packet:
        return None, WITHHELD_NO_PACKET

    body = _body(row.get('candidate_json'))
    objective_id = str(row.get('objective_id') or '')
    objective_text = _objective_text(conn, row)
    if not objective_text:
        return None, WITHHELD_NO_FACTS

    anchor = ('decision:' + str(row['objective_decision_id'])
              if row.get('objective_decision_id') else None)
    try:
        facts = facts_from_objective(packet, objective_id=objective_id,
                                     objective_text=objective_text,
                                     authority_ref=anchor)
    except Exception:  # noqa: BLE001 - any failure is the same refusal
        return None, WITHHELD_NO_FACTS

    return QGExplanationInput(
        candidate_id=str(row['candidate_id']),
        assessment_id=str(row['assessment_id']),
        output_sha256=digest(body),
        response_format=row['response_format'],
        decision=body.get('decision'),
        execution_mode=row.get('execution_mode') or 'UNKNOWN',
        prompt_version=row.get('prompt_version'),
        prompt_sha256=row.get('prompt_sha256'),
        context_packet_hash=row.get('context_packet_hash'),
        model_returned=row.get('model_returned'),
        candidate=body,
        measurement_id=row.get('measurement_id'),
        measurement_version=row.get('measurement_version'),
        measurement_basis=row.get('measurement_basis'),
        confirmed_facts=facts,
        structural_status=row.get('structural_status') or '',
        semantic_status=row.get('semantic_status') or '',
        provenance_status=row.get('provenance_status') or '',
    ), None


def explain_row(conn, row: dict) -> dict:
    """Explain one already-fetched row. The unit the API and the tests share."""
    input_, refusal = build_input(conn, row)
    if input_ is None:
        return {
            'contract_version': READ_CONTRACT,
            'candidate_id': str(row['candidate_id']),
            'assessment_id': str(row['assessment_id']),
            'explanation_state': 'WITHHELD',
            'refusal_code': refusal,
            'explanation': None,
            'grounding': [],
            'grounded': False,
            'authority': 'NONE',
        }

    output: QGExplanationOutput = explain(input_)
    findings = validate(output, input_)
    refused = [f for f in findings if not f.passed]
    return {
        'contract_version': READ_CONTRACT,
        'candidate_id': input_.candidate_id,
        'assessment_id': input_.assessment_id,
        'explanation_state': 'REFUSED' if refused else 'RENDERED',
        'refusal_code': (refused[0].code if refused else None),
        'explanation': output.model_dump(),
        'grounding': [f.as_record() for f in findings],
        'grounded': not refused,
        'authority': 'NONE',
    }


def explain_candidate(engine, *, actor_id, assessment_id, candidate_id) -> dict:
    """Read one candidate and explain it. Read-only, owner-scoped."""
    with engine.connect() as conn:
        _bind(conn, actor_id)
        row = conn.execute(
            text(_SELECT), {'assessment': str(assessment_id),
                            'candidate': str(candidate_id),
                            'actor': str(actor_id)}).mappings().first()
        if row is None:
            return {
                'contract_version': READ_CONTRACT,
                'candidate_id': str(candidate_id),
                'assessment_id': str(assessment_id),
                'explanation_state': 'WITHHELD',
                'refusal_code': WITHHELD_NOT_FOUND,
                'explanation': None,
                'grounding': [],
                'grounded': False,
                'authority': 'NONE',
            }
        return explain_row(conn, dict(row))


def withheld_output(input_: QGExplanationInput, reason: str) -> QGExplanationOutput:
    """Re-exported so a caller does not have to import the contract as well."""
    return insufficient_input_output(input_=input_, reason=reason)
