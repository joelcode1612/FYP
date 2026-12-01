"""Approved pool compatibility check against server-supplied TransitionDesign.

Does not build a graph, choose termination, mutate AR or authorize execution.
ID assignment, semantic approval and resolution codes belong to the server.
"""
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.qg_v7 import GeneratedQuestion
from sitewise.project1.routing_design_engine import (
    TransitionDesign, validate_transition_design,
)


def check_approved_pool(*, questions: list[GeneratedQuestion], approved_keys: set[str],
                        assigned_ids: dict[str, str], design: TransitionDesign,
                        respondent_exposure_cap: int) -> dict:
    if {q.temp_key for q in questions} != approved_keys or set(assigned_ids) != approved_keys:
        raise WorkflowHeld('QG_V7_POOL_APPROVAL_OR_ID_BINDING')
    if len(set(assigned_ids.values())) != len(assigned_ids):
        raise WorkflowHeld('QG_V7_POOL_DUPLICATE_ID')
    validate_transition_design(design)
    nodes = {q.question_id: q for q in design.questions}
    if len(nodes) > respondent_exposure_cap:
        # Conservative upper bound; no claim of per-respondent path analysis.
        raise WorkflowHeld('QG_V7_EXPOSURE_REVIEW_REQUIRED')
    for q in questions:
        node = nodes.get(assigned_ids[q.temp_key])
        if node is None or node.codes != tuple(o.code for o in q.options):
            raise WorkflowHeld('QG_V7_TRANSITION_CODEBOOK_MISMATCH')
        if node.required != (q.obligation != 'OPTIONAL'):
            raise WorkflowHeld('QG_V7_TRANSITION_OBLIGATION_MISMATCH')
        expected = {(assigned_ids.get(c.question_ref, c.question_ref), code)
                    for c in q.applicability for code in c.selected_codes}
        actual = {(c.question_id, c.code) for c in node.applicability}
        # AR currently interprets its condition tuple conjunctively. More than
        # one accepted code for a prerequisite would need OR, so hold it.
        if any(len(c.selected_codes) != 1 for c in q.applicability) or expected != actual:
            raise WorkflowHeld('QG_V7_TRANSITION_APPLICABILITY_MISMATCH')
    return {'adapter_version': 'qg-v7-transition/1', 'configuration_id': design.configuration_id,
            'revision': design.revision, 'compatibility': 'VALIDATED_INTERNAL_DESIGN',
            'fielding_authorized': False, 'ar_activation_authorized': False}
