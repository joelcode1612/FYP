"""Version-bound context and deterministic comparisons for EE-01 explanations.

This module is a pure adapter over already-authorized inputs. It performs no
provider calls, persistence, or admission changes. EE-01 remains the source of
all measurements; this module only binds context and compares expected codes to
the saved option counts.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from sitewise.project1.contracts import WorkflowHeld, canonical, digest
#: The sealed provider model identity. A stored explanation result records the
#: model it was produced under, and that identity is the constant the store was
#: written against — not the mutable ``settings.ar_pool_model`` a *new* dispatch
#: asks for. Comparing against the constant keeps every historical result
#: verifying while removing the duplicated literal (CP-R00H #17).
from sitewise.project1.provider import MODEL as SEALED_MODEL

CONTEXT_VERSION = 'EE01-CONTEXT-AWARE/1'
PROMPT_VERSION = 'EE01-CONTEXT-AWARE-1-CAND'
OUTPUT_VERSION = 'ee01-context-explanation/1'
ENTREPRENEUR_OUTPUT_VERSION = 'ee01-entrepreneur-explanation/1'
EXPLANATION_CONTEXT_PROVENANCES = frozenset(
    {'SYNTHETIC_TEST', 'ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'})


def context_provenance_allowed(context: dict) -> bool:
    """True only for the two evidence classes the approved engine may explain."""
    provenance = context.get('provenance') or {}
    admission = provenance.get('admission') or {}
    return (provenance.get('source') in EXPLANATION_CONTEXT_PROVENANCES
            and admission.get('real_reportable') is False)


def context_source_fingerprint(context: dict) -> str:
    """Existing result source field binds measurements AND reviewed context."""
    prepare_request(context)  # includes canonical hash validation
    return digest({'snapshot_fingerprint': context['bindings']['snapshot_fingerprint'],
                   'explanation_context_hash': context['context_hash']})


def bind_execution_context(packet: dict, context: dict) -> dict:
    """Extend a server-authorized technical packet, not its admission authority.

    No output/store schema is changed. Existing context_id/source_fingerprint
    fields bind the complete explanation input, as for objective synthesis.
    """
    from sitewise.project1.explanation_technical import enabled
    if not enabled(packet):
        raise WorkflowHeld('EXPLANATION_CONTEXT_TECHNICAL_AUTHORITY_REQUIRED')
    b = context.get('bindings') or {}
    technical = packet['technical_interpretation']
    context_options = [{k: o.get(k) for k in ('code', 'label', 'count', 'percentage')}
                       for o in context.get('question', {}).get('options', [])]
    technical_options = [{k: o.get(k) for k in ('code', 'label', 'count', 'percentage')}
                         for o in technical['options']]
    if (not context_provenance_allowed(context)
            or context.get('expectation', {}).get('binding') != 'CONFIRMED_EXACT_REVISION'
            or b.get('snapshot_id') != packet.get('snapshot_id')
            or b.get('snapshot_fingerprint') != packet.get('source_fingerprint')
            or b.get('evidence_context_hash') != packet.get('context_id')
            or b.get('question_id') != packet.get('question', {}).get('question_id')
            or b.get('question_version') != packet.get('measurement_ruleset_id')
            or context.get('measurement', {}).get('counts') != technical['counts']
            or context_options != technical_options):
        raise WorkflowHeld('EXPLANATION_CONTEXT_EXECUTION_BINDING_INVALID')
    result = deepcopy(packet)
    result['context_aware'] = deepcopy(context)
    result['source_fingerprint'] = context_source_fingerprint(context)
    result['snapshot_hash'] = result['source_fingerprint']
    result['context_id'] = context['context_hash']
    result['technical_interpretation']['source_fingerprint'] = result['source_fingerprint']
    result['technical_interpretation']['context_hash'] = result['context_id']
    return result


def execution_context_enabled(packet: dict) -> bool:
    context = packet.get('context_aware')
    if not isinstance(context, dict):
        return False
    try:
        b = context['bindings']
        return (packet.get('source_fingerprint') == context_source_fingerprint(context)
                and packet.get('context_id') == context['context_hash']
                and packet.get('snapshot_id') == b['snapshot_id']
                and packet.get('measurement_ruleset_id') == b['question_version']
                and packet.get('question', {}).get('question_id') == b['question_id']
                and context_provenance_allowed(context)
                and context.get('expectation', {}).get('binding') == 'CONFIRMED_EXACT_REVISION')
    except (WorkflowHeld, KeyError, TypeError, ValueError):
        return False


def validate_execution_context(candidate, packet: dict) -> str | None:
    """Additional guards, never a substitute for the engine's V01–V10."""
    if not execution_context_enabled(packet):
        return 'EXPLANATION_CONTEXT_EXECUTION_BINDING_INVALID'
    if candidate.origin == 'LLM':
        comparison = packet['context_aware']['comparison']
        required = 'Expected comparison: ' + comparison['state'] + '.'
        if not candidate.summary.startswith(required):
            return 'EXPLANATION_CONTEXT_COMPARISON_ECHO_INVALID'
        if not all(item['code'] in candidate.research_interpretation
                   for item in comparison['items']):
            return 'EXPLANATION_CONTEXT_EXPECTED_OPTION_MISSING'
    return None


def persisted_context_view(result: dict, context: dict) -> dict:
    """Present only a context-bound, audited live result from the existing store.

    The offline validator remains offline-only. A model cannot self-declare a
    successful execution: this adapter consumes the authenticated store readback.
    """
    if (result.get('prompt_version') != PROMPT_VERSION
            or not context_provenance_allowed(context)
            or result.get('context_id') != context.get('context_hash')
            or result.get('source_fingerprint') != context_source_fingerprint(context)
            or result.get('snapshot_id') != context['bindings']['snapshot_id']
            or result.get('question_id') != context['bindings']['question_id']
            or result.get('execution_kind') != 'AI_ATTEMPTED'
            or result.get('outcome') != 'AI_VALIDATED'
            or result.get('validation_status') != 'valid'
            or set(result.get('validation_rules') or []) != {f'V{i:02}' for i in range(1, 11)}
            or result.get('validation_failures') or result.get('audit_gap')
            or result.get('admitted') is not False
            or result.get('model_requested') != SEALED_MODEL
            or result.get('model_returned') != result.get('model_requested')
            or not result.get('run_id') or not result.get('attempt_no')
            or not result.get('result_id') or not result.get('request_sha256')):
        raise WorkflowHeld('EXPLANATION_CONTEXT_LIVE_RESULT_REQUIRED')
    candidate = result.get('candidate') or {}
    marker = 'Expected comparison: ' + context['comparison']['state'] + '.'
    if candidate.get('origin') != 'LLM' or not candidate.get('summary', '').startswith(marker):
        raise WorkflowHeld('EXPLANATION_CONTEXT_COMPARISON_ECHO_INVALID')
    objective = context['research_objective']
    def readable(text):
        # Display approved labels; preserve the stored model output verbatim.
        import re
        for option in context['question']['options']:
            text = re.sub(r'\b' + re.escape(option['code']) + r'\b',
                          lambda _match, label=option['label']: label, text)
        return text
    observations = '; '.join(
        f"{item['label']}: {item['count']} of {item['denominator']} substantive responses "
        f"({item['percentage'] if item['percentage'] is not None else 'share withheld'})"
        for item in context['comparison']['items'])
    return {'contract_version': OUTPUT_VERSION,
        'source_label': 'SYNTHETIC_CONTEXT_AWARE_DEMONSTRATION',
        'llm_execution': 'RETURNED_VALIDATED', 'admitted': False, 'real_reportable': False,
        'context_hash': context['context_hash'], 'context_version': CONTEXT_VERSION,
        'bindings': deepcopy(context['bindings']), 'comparison': deepcopy(context['comparison']),
        'execution': {key: result.get(key) for key in ('result_id', 'run_id', 'attempt_no',
            'prompt_version', 'request_sha256', 'model_requested', 'model_returned',
            'validation_status', 'execution_kind', 'outcome')},
        'sections': {'research_objective': f"{objective['id']}: {objective['purpose']}",
            'customer_research_findings': observations,
            'expectation_comparison': readable(candidate['summary'][len(marker):].strip()),
            'concept_interpretation': readable(candidate['research_interpretation']),
            'business_implications': candidate['planning_implication'],
            'limitations': [candidate['limitations']]}}


def persisted_entrepreneur_view(result: dict, context: dict, concept: dict | None = None) -> dict:
    """Present an audited, context-bound entrepreneur narrative from the store.

    Same evidentiary bar as :func:`persisted_context_view` — the row must be a
    live, validated, AI-attempted result bound to this exact context packet —
    but the sections are the ones the reader-facing contract produces. The model
    text is returned verbatim: nothing here rewrites, shortens or paraphrases
    it, and no figure is recomputed for display.
    """
    from sitewise.project1.explanation_technical import ENTREPRENEUR_VERSIONS
    if (result.get('prompt_version') not in ENTREPRENEUR_VERSIONS
            or not context_provenance_allowed(context)
            or result.get('context_id') != context.get('context_hash')
            or result.get('source_fingerprint') != context_source_fingerprint(context)
            or result.get('snapshot_id') != context['bindings']['snapshot_id']
            or result.get('question_id') != context['bindings']['question_id']
            or result.get('execution_kind') != 'AI_ATTEMPTED'
            or result.get('outcome') != 'AI_VALIDATED'
            or result.get('validation_status') != 'valid'
            or set(result.get('validation_rules') or []) != {f'V{i:02}' for i in range(1, 11)}
            or result.get('validation_failures') or result.get('audit_gap')
            or result.get('admitted') is not False
            or result.get('model_requested') != SEALED_MODEL
            or result.get('model_returned') != result.get('model_requested')
            or not result.get('run_id') or not result.get('attempt_no')
            or not result.get('result_id') or not result.get('request_sha256')):
        raise WorkflowHeld('EXPLANATION_ENTREPRENEUR_LIVE_RESULT_REQUIRED')
    candidate = result.get('candidate') or {}
    if candidate.get('origin') != 'LLM' or candidate.get('insufficient_evidence') is not False:
        raise WorkflowHeld('EXPLANATION_ENTREPRENEUR_LIVE_RESULT_REQUIRED')
    business = context.get('business_context') or {}
    declared = concept if isinstance(concept, dict) and concept else business.get('concept') or {}
    objective = context.get('research_objective') or {}
    return {
        'contract_version': ENTREPRENEUR_OUTPUT_VERSION,
        'source_label': 'SYNTHETIC_ENTREPRENEUR_REPORT',
        'llm_execution': 'RETURNED_VALIDATED',
        'admitted': False, 'real_reportable': False,
        'context_hash': context['context_hash'],
        'context_version': CONTEXT_VERSION,
        'bindings': deepcopy(context['bindings']),
        'comparison': deepcopy(context.get('comparison') or {}),
        'objective': {'id': objective.get('id'), 'purpose': objective.get('purpose')},
        'concept': deepcopy(declared) if isinstance(declared, dict) else {},
        'sections': {
            'finding': candidate['headline'],
            'observation': candidate['observation_interpretation'],
            'expectation': candidate['research_interpretation'],
            'implication': candidate['planning_implication'],
            'summary': candidate['summary'],
            'limitations': [candidate['limitations']],
        },
        'execution': {key: result.get(key) for key in (
            'result_id', 'run_id', 'attempt_no', 'prompt_version', 'request_sha256',
            'model_requested', 'model_returned', 'validation_status',
            'execution_kind', 'outcome')},
    }


_OUTPUT_SECTIONS = (
    'research_objective', 'customer_research_findings',
    'expectation_comparison', 'concept_interpretation',
    'business_implications', 'limitations',
)
_PROHIBITED_CLAIMS = (
    'proves demand', 'guarantees profitability', 'will generate revenue',
    'customers will buy', 'caused by', 'causes',
)


def _same(actual: Any, expected: Any) -> bool:
    return str(actual) == str(expected) and actual is not None


def compare_expectation(*, expected_codes: list[str] | None,
                        options: list[dict], measurement: dict,
                        response_kind: str, render_state: str,
                        non_substantive_codes: list[str] | None = None) -> dict:
    """Return per-code observation comparisons without assuming a predicted majority.

    Percentages are copied from the EE-01 ChartSpec. Multi-select alternatives
    remain independent because their respondent percentages may overlap.
    """
    counts = {str(option['code']): option for option in options
              if isinstance(option, dict) and option.get('code') is not None}
    q, s, a, v = (measurement.get(key) for key in ('Q', 'S', 'A', 'V'))
    funnel = {'Q': q, 'S': s, 'A': a, 'V': v}
    valid_funnel = all(isinstance(n, int) and not isinstance(n, bool) and n >= 0
                       for n in funnel.values())
    valid_funnel = valid_funnel and q >= s >= a >= v
    if render_state == 'NOT_SHOWN':
        return {'state': 'NOT_COMPARABLE_NOT_SHOWN', 'expected_codes': list(expected_codes or []),
                'items': [], 'measurement': funnel,
                'criterion': 'Expected response selection is not a predicted-majority claim.'}
    if not valid_funnel or v == 0:
        return {'state': 'INSUFFICIENT_EVIDENCE', 'expected_codes': list(expected_codes or []),
                'items': [], 'measurement': funnel,
                'criterion': 'No substantive response denominator is available.'}
    if expected_codes is None:
        return {'state': 'EXPECTATION_UNAVAILABLE', 'expected_codes': [], 'items': [],
                'measurement': funnel,
                'criterion': 'No current, exact-revision owner-confirmed expected response is bound.'}
    expected = list(dict.fromkeys(str(code) for code in expected_codes))
    if not expected or any(code not in counts for code in expected):
        return {'state': 'EXPECTATION_BINDING_INVALID', 'expected_codes': expected,
                'items': [], 'measurement': funnel,
                'criterion': 'Expected codes do not bind to the released response options.'}
    non_substantive = set(non_substantive_codes or [])
    substantive_options = [option for option in options
                           if str(option.get('code')) not in non_substantive]
    if not substantive_options:
        return {'state': 'INSUFFICIENT_EVIDENCE', 'expected_codes': expected,
                'items': [], 'measurement': funnel,
                'criterion': 'The question has no substantive response alternatives.'}
    if any(not isinstance(option.get('count'), int) or
           isinstance(option.get('count'), bool) or option['count'] < 0
           for option in options):
        return {'state': 'MEASUREMENT_INVALID', 'expected_codes': expected,
                'items': [], 'measurement': funnel,
                'criterion': 'EE-01 option count is missing or invalid.'}
    highest = max(option['count'] for option in substantive_options)
    items = []
    for code in expected:
        option = counts[code]
        count = option.get('count')
        if code in non_substantive:
            status = 'NON_SUBSTANTIVE_EXPECTED_CODE'
        elif count == 0:
            status = 'EXPECTED_CODE_ZERO_SELECTIONS'
        elif count == highest and sum(1 for option in options
                                      if option.get('count') == highest and
                                      str(option.get('code')) not in non_substantive) > 1:
            status = 'EXPECTED_CODE_TIED_FOR_HIGHEST'
        elif count == highest:
            status = 'EXPECTED_CODE_HIGHEST_COUNT'
        else:
            status = 'EXPECTED_CODE_NOT_HIGHEST'
        items.append({'code': code, 'label': option.get('label'), 'count': count,
                      'percentage': option.get('percentage'), 'denominator': v,
                      'status': status})
    state = (items[0]['status'] if len(items) == 1 else
             'MULTIPLE_EXPECTED_CODES_PER_OPTION' if len(items) > 1 else
             'EXPECTATION_UNAVAILABLE')
    return {'state': state, 'expected_codes': expected, 'items': items,
            'measurement': funnel,
            'criterion': ('Observed frequency comparison only. The owner-selected response '
                          'is not assumed to predict a majority or represent actual demand.')}


def build_context(*, assignment: dict, release_id: str, manifest_hash: str,
                  campaign_id: str, question: dict,
                  expectation: dict | None, bcb: dict | None,
                  snapshot: dict, chart_spec: dict, routing: dict | None = None,
                  admission: dict | None = None) -> dict:
    """Validate identity links and return a minimal, versioned context packet."""
    required = ('assessment_id', 'owner_user_id', 'revision', 'confirmation_id',
                'context_id', 'context_packet_hash')
    if not isinstance(assignment, dict) or any(not assignment.get(k) for k in required):
        raise WorkflowHeld('EXPLANATION_CONTEXT_ASSIGNMENT_INVALID')
    qid = str(question.get('id') or '')
    qversion = str(question.get('version') or '')
    if (not qid or not qversion or not _same(chart_spec.get('question_id'), qid)
            or not _same(chart_spec.get('question_version'), qversion)
            or not _same(snapshot.get('question_version'), qversion)
            or not _same(chart_spec.get('campaign_id'), campaign_id)
            or not _same(snapshot.get('campaign_id'), campaign_id)
            or not _same(snapshot.get('slot_id'), qid)
            or not isinstance(chart_spec.get('evidence_context_hash'), str)
            or len(chart_spec.get('evidence_context_hash')) != 64
            or any(char not in '0123456789abcdef'
                   for char in chart_spec.get('evidence_context_hash'))
            or not snapshot.get('id') or not snapshot.get('fingerprint')):
        raise WorkflowHeld('EXPLANATION_CONTEXT_MEASUREMENT_BINDING_INVALID')
    expected_codes = None
    expectation_binding = 'UNAVAILABLE'
    if expectation:
        exact = (expectation.get('action') == 'CONFIRM'
                 and _same(expectation.get('assessment_id'), assignment['assessment_id'])
                 and _same(expectation.get('owner_user_id'), assignment['owner_user_id'])
                 and _same(expectation.get('confirmation_id'), assignment['confirmation_id'])
                 and _same(expectation.get('assessment_revision'), assignment['revision'])
                 and _same(expectation.get('context_packet_hash'), assignment['context_packet_hash'])
                 and _same(expectation.get('question_sha256'), question.get('source_question_sha256')))
        if exact:
            codes = expectation.get('expected_option_codes')
            expected_codes = list(codes) if isinstance(codes, list) else None
            expectation_binding = 'CONFIRMED_EXACT_REVISION' if expected_codes else 'INVALID_EMPTY_EXPECTATION'
        else:
            expectation_binding = 'STALE_OR_MISMATCHED'
    bcb_valid = isinstance(bcb, dict) and all((
        _same(bcb.get('context_id'), assignment['context_id']),
        _same(bcb.get('packet_hash'), assignment['context_packet_hash']),
        _same(bcb.get('assessment_id'), assignment['assessment_id']),
        _same(bcb.get('owner_user_id'), assignment['owner_user_id']),
        _same(bcb.get('confirmation_id'), assignment['confirmation_id']),
        _same(bcb.get('assessment_revision'), assignment['revision']),
        bcb.get('lifecycle_status') == 'PERSISTED',
    ))
    if not bcb_valid:
        raise WorkflowHeld('EXPLANATION_CONTEXT_BCB_BINDING_INVALID')
    packet = bcb.get('packet_json')
    if isinstance(packet, str):
        import json
        packet = json.loads(packet)
    if not isinstance(packet, dict):
        raise WorkflowHeld('EXPLANATION_CONTEXT_BCB_PACKET_INVALID')
    from sitewise.services.business_context_v1 import source_hash
    if source_hash({k: v for k, v in packet.items() if k != 'packet_hash'}) != assignment['context_packet_hash']:
        raise WorkflowHeld('EXPLANATION_CONTEXT_BCB_HASH_INVALID')
    measurement = chart_spec.get('measurement') or {}
    comparison = compare_expectation(expected_codes=expected_codes,
        options=chart_spec.get('options') or [], measurement=measurement,
        response_kind=str(question.get('type') or ''),
        render_state=str(chart_spec.get('render_state') or ''),
        non_substantive_codes=(question.get('validation') or {}).get('non_substantive_codes'))
    # Minimum necessary confirmed business context. External sources, findings,
    # owner identity and personal declarations do not enter the LLM context.
    concept = packet.get('concept') or {}
    business = packet.get('business_description') or {}
    context = {
        'context_version': CONTEXT_VERSION,
        'bindings': {
            'assessment_id': str(assignment['assessment_id']),
            'assessment_revision': int(assignment['revision']),
            'confirmation_id': str(assignment['confirmation_id']),
            'release_id': str(release_id), 'context_id': str(assignment['context_id']),
            'release_manifest_hash': str(manifest_hash),
            'campaign_id': str(campaign_id),
            'context_packet_hash': str(assignment['context_packet_hash']),
            'question_id': qid, 'question_version': qversion,
            'snapshot_id': str(snapshot.get('id')),
            'snapshot_fingerprint': str(snapshot.get('fingerprint')),
            'evidence_context_hash': str(chart_spec.get('evidence_context_hash')),
        },
        'business_context': {'concept': deepcopy(concept),
                             'business_description': deepcopy(business),
                             'limitations': list(packet.get('limitations') or [])},
        'research_objective': {
            'id': question.get('objective_id'),
            'purpose': question.get('question_purpose'),
            'measurement_purpose': (question.get('validation') or {}).get('measurement_purpose'),
        },
        'question': {'wording': (question.get('wording') or {}).get('EN'),
                     'response_type': question.get('type'),
                     'measurement_specification': deepcopy(question.get('measurement_specification') or {}),
                     'options': deepcopy(chart_spec.get('options') or [])},
        'expectation': {'binding': expectation_binding,
                        'codes': expected_codes or [],
                        'rationale': (expectation or {}).get('rationale') if expected_codes is not None else None},
        'comparison': comparison,
        'routing_and_exposure': deepcopy(routing or {}),
        'measurement': {'counts': deepcopy(measurement),
                        'response_states': deepcopy(snapshot.get('counts_json') or {}),
                        'denominator_scope': chart_spec.get('denominator_scope')},
        'provenance': {'source': chart_spec.get('source_provenance'),
                       'admission': deepcopy(admission or chart_spec.get('admission') or {}),
                       'synthetic_test': bool(chart_spec.get('source_provenance') == 'SYNTHETIC_TEST')},
    }
    context['context_hash'] = digest(context)
    return context


def prepare_request(context: dict) -> dict:
    """Build the provider-bound request contract without dispatching a call."""
    if context.get('context_version') != CONTEXT_VERSION or not context.get('context_hash'):
        raise WorkflowHeld('EXPLANATION_CONTEXT_VERSION_INVALID')
    if digest({k: v for k, v in context.items() if k != 'context_hash'}) != context['context_hash']:
        raise WorkflowHeld('EXPLANATION_CONTEXT_HASH_INVALID')
    instructions = [
        'Explain the selected objective, observed findings, expectation comparison, confirmed F&B concept interpretation, business implications, and limitations as separate fields.',
        'Use only the exact question, objective, concept, expectation, routing, provenance and EE-01 values in the bound input.',
        'Treat owner expectations as hypotheses; do not assume they predict a majority.',
        'Interpret only the deterministic comparison and EE-01 values supplied.',
        'Do not treat refusals, skipped, not-shown or non-substantive answers as negative preference.',
        'Do not infer demand volume, purchase behaviour, revenue, profitability or causality.',
        'Keep each option comparison separate for multi-select responses.',
        'State uncertainty and the instrument limitations explicitly.',
        'For synthetic evidence, identify this as a demonstration and make no market finding.',
    ]
    system_prompt = (
        'You are the evidence interpreter for one released F&B research question. '
        + ' '.join(instructions)
        + ' Return one JSON object with contract_version, source_label, '
        'llm_execution, admitted, real_reportable, bindings, comparison and sections. '
        'Sections must contain exactly: research_objective, customer_research_findings, '
        'expectation_comparison, concept_interpretation, business_implications, limitations. '
        'The application validates every binding, comparison and numerical claim. '
        'You have no authority to admit results or change measurements.'
    )
    user_payload = canonical({'context': context})
    return {'prompt_version': PROMPT_VERSION, 'output_version': OUTPUT_VERSION,
            'authority': 'NONE', 'context_hash': context['context_hash'],
            'bindings': deepcopy(context['bindings']),
            'interpretation_inputs': deepcopy(context),
            'instructions': instructions,
            'messages': [{'role': 'system', 'content': system_prompt},
                         {'role': 'user', 'content': user_payload}],
            'output_contract': {
                'contract_version': OUTPUT_VERSION,
                'required_sections': list(_OUTPUT_SECTIONS),
                'bindings_must_echo_exactly': True,
                'comparison_must_echo_deterministically': True,
                'numerical_claims_must_match_input': True,
                'authority': 'NONE',
                'admission': False,
            }}


def validate_context_output(output: dict, context: dict) -> None:
    """Reject context-aware prose with stale bindings or unsupported claims.

    This is an offline application-side guard. It does not admit an explanation
    or substitute for the existing governed Explanation Engine validator.
    """
    if not isinstance(output, dict) or output.get('contract_version') != OUTPUT_VERSION:
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_VERSION_INVALID')
    if output.get('bindings') != context.get('bindings'):
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_BINDING_MISMATCH')
    if output.get('comparison') != context.get('comparison'):
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_COMPARISON_MISMATCH')
    if output.get('admitted') is not False or output.get('real_reportable') is not False:
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_AUTHORITY_INVALID')
    sections = output.get('sections')
    if not isinstance(sections, dict) or set(sections) != set(_OUTPUT_SECTIONS):
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_SECTIONS_INVALID')
    if any(not isinstance(sections[key], str) or not sections[key].strip()
           for key in _OUTPUT_SECTIONS if key != 'limitations'):
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_SECTION_EMPTY')
    if not isinstance(sections['limitations'], list) or not sections['limitations']:
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_LIMITATIONS_REQUIRED')
    narrative = ' '.join(
        [sections[key] for key in _OUTPUT_SECTIONS if isinstance(sections[key], str)] +
        [str(item) for item in sections['limitations']])
    lowered = narrative.casefold()
    if any(phrase in lowered for phrase in _PROHIBITED_CLAIMS):
        raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_UNSUPPORTED_CLAIM')
    if context.get('provenance', {}).get('synthetic_test'):
        if output.get('source_label') != 'SYNTHETIC_CONTEXT_AWARE_DEMONSTRATION':
            raise WorkflowHeld('EXPLANATION_CONTEXT_SYNTHETIC_LABEL_REQUIRED')
        if output.get('llm_execution') != 'NOT_ATTEMPTED' or output.get('admitted') is not False or output.get('real_reportable') is not False:
            raise WorkflowHeld('EXPLANATION_CONTEXT_SYNTHETIC_AUTHORITY_INVALID')
        if not any('synthetic' in str(item).casefold() for item in sections['limitations']):
            raise WorkflowHeld('EXPLANATION_CONTEXT_SYNTHETIC_LIMITATION_REQUIRED')
    allowed_numbers = {str(value) for value in context.get('measurement', {}).get('counts', {}).values()
                       if isinstance(value, (int, float)) and not isinstance(value, bool)}
    allowed_numbers.update(str(item.get('count')) for item in context.get('question', {}).get('options', [])
                           if isinstance(item, dict) and isinstance(item.get('count'), (int, float)))
    allowed_numbers.update(str(item.get('percentage')) for item in context.get('question', {}).get('options', [])
                           if isinstance(item, dict) and item.get('percentage') is not None)
    import re
    # Exact quoted instrument text can contain reference periods or ranges.
    # Remove only verbatim trusted fragments before checking numerical claims;
    # do not allow those digits as independently invented measured values.
    numerical_narrative = narrative
    trusted_fragments = [context.get('question', {}).get('wording'),
        context.get('question', {}).get('measurement_specification', {}).get('limitations'),
        context.get('research_objective', {}).get('measurement_purpose')]
    trusted_fragments.extend(item.get('label') for item in context.get('question', {}).get('options', [])
                             if isinstance(item, dict))
    for fragment in sorted((s for s in trusted_fragments if isinstance(s, str) and s), key=len, reverse=True):
        numerical_narrative = numerical_narrative.replace(fragment, '')
    for numeral in re.findall(r'(?<![\w.-])-?\d+(?:\.\d+)?%?(?![\w])', numerical_narrative):
        if numeral.rstrip('%') not in allowed_numbers and numeral not in allowed_numbers:
            raise WorkflowHeld('EXPLANATION_CONTEXT_OUTPUT_UNSUPPORTED_NUMBER')


def deterministic_demo(context: dict) -> dict:
    """An offline synthetic demonstration with structured, auditable sections."""
    if not context.get('provenance', {}).get('synthetic_test'):
        raise WorkflowHeld('EXPLANATION_DEMO_REQUIRES_SYNTHETIC_SOURCE')
    question = context['question']
    objective = context['research_objective']
    comparison = context['comparison']
    expectation = context['expectation']
    observation = 'EE-01 response values are copied from the bound question snapshot.'
    if comparison['state'] == 'NOT_COMPARABLE_NOT_SHOWN':
        observation = 'This question was not shown in the applicable route; no response distribution exists.'
    elif comparison['state'] == 'INSUFFICIENT_EVIDENCE':
        observation = 'The bound snapshot has no substantive response base for this comparison.'
    elif comparison['items']:
        observation = '; '.join(
            f"{item['label']}: {item['count']} of {item['denominator']} substantive responses "
            f"({item['percentage'] if item['percentage'] is not None else 'share withheld'}); {item['status']}"
            for item in comparison['items'])
    if expectation['binding'] != 'CONFIRMED_EXACT_REVISION':
        comparison_text = 'No exact-revision entrepreneur expectation is available for comparison.'
    else:
        comparison_text = comparison['criterion'] + ' ' + comparison['state'] + '.'
    limits = [question.get('measurement_specification', {}).get('limitations'),
              'Synthetic technical demonstration only; these responses do not establish customer preferences or market demand.',
              'No admission for production reporting or commercial conclusions.']
    output = {'contract_version': OUTPUT_VERSION,
            'source_label': 'SYNTHETIC_CONTEXT_AWARE_DEMONSTRATION',
            'llm_execution': 'NOT_ATTEMPTED', 'admitted': False,
            'real_reportable': False, 'bindings': deepcopy(context['bindings']),
            'comparison': deepcopy(comparison),
            'sections': {
                'research_objective': (
                    f"{objective.get('id') or 'Objective unavailable'}: "
                    f"{objective.get('purpose') or 'purpose unavailable'}; "
                    f"{objective.get('measurement_purpose') or question.get('response_type')}"),
                'customer_research_findings': observation,
                'expectation_comparison': comparison_text,
                'concept_interpretation': (
                    f"This question relates to {context['business_context'].get('concept', {}).get('name') or 'the confirmed F&B concept'}. "
                    'This demonstration describes this question only.'),
                'business_implications': 'No business recommendation is generated from synthetic evidence.',
                'limitations': [value for value in limits if value],
            }}
    validate_context_output(output, context)
    return output
