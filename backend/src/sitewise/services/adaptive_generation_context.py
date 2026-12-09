"""Server-owned adaptive generation context for the maintained Stage 4 path.

This module promotes the verified questionnaire-level planning mechanism out of
the isolated experiment and into the application generation service. It only
projects artifacts that already exist in a Stage 4 request: the approved
objective, the selected purpose/intent, the confirmed fact projection and the
declared population. It never classifies a respondent, invents a fact, creates
a routing rule, approves a question or changes the candidate schema.

Activation is controlled by ``settings.adaptive_qg_enabled``. A disabled
application keeps the exact legacy payload and prompt; an enabled application
uses the registered adaptive-aware prompt and attaches one automated plan to
each dispatch. The plan is metadata for QG/AR, not fielding authority.
"""
from __future__ import annotations

from sitewise.project1.automated_measurement_planner import build_automated_plan
from sitewise.project1.contracts import WorkflowHeld

ALL_ELIGIBLE = 'All eligible respondents in the confirmed study population'

PRIMARY = 'PRIMARY'
INDEPENDENT = 'INDEPENDENT'
CONDITIONAL_FOLLOW_UP = 'CONDITIONAL_FOLLOW_UP'
_ALLOWED_ROLES = frozenset({PRIMARY, INDEPENDENT, CONDITIONAL_FOLLOW_UP})


def _text(value) -> str:
    return '' if value is None else str(value).strip()


def _source_facts(source) -> dict[str, str]:
    """Project confirmed facts already attached to this Stage 4 request."""
    rows = (getattr(source, 'payload', None) or {}).get('confirmed_bcb_projection') or []
    facts: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        ref = _text(row.get('source_ref'))
        value = _text(row.get('value'))
        if ref and value:
            facts[ref] = value
    return facts


def _role(info: dict, individual: dict) -> str:
    explicit = _text(individual.get('planned_measurement_role')
                     or info.get('measurement_role')
                     or individual.get('measurement_role')).upper()
    if explicit in _ALLOWED_ROLES:
        return explicit
    # The maintained intent catalogue uses CORE/VALIDATION for direct measures
    # and EXPLORATORY for non-direct extensions. Neither is a routing claim.
    catalogued = _text(individual.get('measurement_role')).upper()
    if catalogued in ('CORE', 'VALIDATION'):
        return PRIMARY
    return INDEPENDENT


def _evidence_tier(info: dict, role: str) -> str:
    if role == CONDITIONAL_FOLLOW_UP:
        return 'CONDITIONALLY_MANDATORY_WHEN_APPLICABLE'
    purpose = _text(info.get('purpose') or info.get('question_purpose')).upper()
    return ('MANDATORY_WHEN_APPLICABLE' if purpose == 'VALIDATION'
            else 'SUPPLEMENTARY')


def application_measurement_plan(source, info: dict) -> dict:
    """Build one automated plan for one consented Stage 4 QG dispatch."""
    payload = getattr(source, 'payload', None)
    if not isinstance(payload, dict):
        raise WorkflowHeld('QG_APPLICATION_PLAN_SOURCE_REQUIRED')
    individual = dict(payload.get('individual_request') or {})
    objective_id = _text(info.get('objective_id') or individual.get('objective_id'))
    purpose = _text(info.get('purpose') or individual.get('question_purpose'))
    if not objective_id or not purpose:
        raise WorkflowHeld('QG_APPLICATION_PLAN_INTENT_REQUIRED')

    intent_id = _text(info.get('measurement_intent_id')
                      or individual.get('measurement_intent_id'))
    if not intent_id:
        ordinal = _text(info.get('objective_request_number')
                        or individual.get('objective_request_number')) or '1'
        intent_id = f'{objective_id}-{purpose}-{ordinal}'

    declared = individual.get('declared_measurement_plan')
    declared = declared if isinstance(declared, dict) else {}
    construct = _text(individual.get('planned_construct')
                      or declared.get('construct')
                      or info.get('measurement_intent')
                      or individual.get('measurement_intent'))
    if not construct:
        construct = _text(getattr(getattr(source, 'facts', None), 'objective_text', ''))
    population = _text(individual.get('planned_target_population')
                       or declared.get('target_population')
                       or info.get('target_population')) or ALL_ELIGIBLE
    if not construct or not population:
        raise WorkflowHeld('QG_APPLICATION_PLAN_GOVERNING_EVIDENCE_REQUIRED')

    facts = _source_facts(source)
    refs = sorted(facts)
    # No owner declaration covers this measurement, so the planner has to
    # identify the applicability opportunity itself from the confirmed context.
    # It only proposes; the routing contract resolves the concrete primary
    # against the real pool and the owner still adopts the rule.
    opportunities = ()
    if not declared.get('applicability_prerequisites'):
        from sitewise.project1.applicability_opportunities import (
            derive as derive_opportunities)
        definition = payload.get('objective_definition') or {}
        definition_text = (' '.join(str(v) for v in (definition.get('registry') or {}).values())
                           + ' '
                           + ' '.join(str(v) for v in (definition.get('confirmed_bcb') or {}).values()))
        opportunities = derive_opportunities(
            payload, [{'intent_id': intent_id, 'construct': construct,
                       'target_population': population}],
            objective_id=objective_id, objective_definition=definition_text,
            purpose=purpose)
    role = _role(info, individual)
    if opportunities:
        # The planner has identified that this measurement is only interpretable
        # within a value of a declared context dimension. Recording that in the
        # plan is what stops the conditional design from collapsing back to an
        # independent measurement before the routing stage sees it.
        role = CONDITIONAL_FOLLOW_UP
    tier = _evidence_tier(info, role)
    intent = {
        'intent_id': intent_id,
        'objective_id': objective_id,
        'purpose': purpose,
        'construct': construct,
        'target_population': population,
        'source_bound_fact_ids': refs,
    }
    specification = {
        **intent,
        'measurement_id': f'{intent_id}-M',
        'measurement_role': role,
        'evidence_tier': tier,
        'requested_format': _text(info.get('response_format'))
        or _text(individual.get('response_format')),
    }
    if declared.get('applicability_prerequisites'):
        # Only a declared prerequisite may make a measurement applicable-
        # conditional. Nothing here is inferred from the construct text.
        specification['applicability'] = declared.get('applicability')
        specification['applicability_prerequisites'] = list(
            declared['applicability_prerequisites'])
    specification = {k: v for k, v in specification.items() if v not in (None, '', [])}
    artifacts = {
        'plan_id': f'QAMP-STAGE4-{objective_id}-{purpose}-{intent_id}',
        'approved_objectives': [objective_id],
        'target_population': population,
        'source_bound_facts': facts,
        'measurement_intents': [intent],
        'existing_measurement_specifications': [specification],
        # Eligible persisted questions are added by the existing review path;
        # this planner never treats a candidate as eligible before approval.
        'eligible_questions': [],
    }
    if declared.get('applicability_prerequisites'):
        # The automated planner reads a prerequisite from its own definition
        # list, not from the measurement specification. Projecting the declared
        # prerequisite here is what makes the plan itself conditional instead of
        # silently collapsing the measurement back to an independent one.
        artifacts['applicability_prerequisite_definitions'] = [
            {
                'follow_up_intent_id': intent_id,
                'primary_measurement_id': _text(prerequisite.get('primary_measurement_id')),
                'derived_fact_id': _text(prerequisite.get('derived_fact_id')),
                'relationship': _text(prerequisite.get('relationship')),
                'approval_ref': ('ASSESSMENT_MEASUREMENT_DECLARATION/'
                                 + _text(declared.get('plan_id'))),
                'trigger_selector': 'ANSWER_CODE_IN_TRIGGER_CODES',
                'trigger_codes': [_text(code)
                                  for code in (prerequisite.get('true_codes') or ())
                                  if _text(code)],
                'nonresponse_rule': _text(prerequisite.get('nonresponse_rule')),
            } for prerequisite in declared['applicability_prerequisites']
            if isinstance(prerequisite, dict)]
    else:
        if opportunities:
            from sitewise.project1.applicability_opportunities import (
                prerequisite_definitions)
            artifacts['applicability_prerequisite_definitions'] = (
                prerequisite_definitions(opportunities))
            artifacts['applicability_opportunities'] = list(opportunities)
    automated = build_automated_plan(artifacts)
    if automated.summary.get('held_measurements'):
        raise WorkflowHeld('QG_APPLICATION_PLAN_HELD')
    row = automated.as_dict()['plan']['measurements'][0]
    return {
        'automated': automated.as_dict(),
        'row': row,
        'intent_id': intent_id,
        'objective_id': objective_id,
        'purpose': purpose,
    }


def inject_application_plan(source, info: dict) -> dict:
    """Attach a server-owned plan to a QG input copy; return plan provenance."""
    planned = application_measurement_plan(source, info)
    payload = source.payload
    plan = planned['automated']
    row = planned['row']
    payload['questionnaire_measurement_plan'] = plan
    payload['automated_measurement_plan'] = plan
    individual = payload.setdefault('individual_request', {})
    individual.update({
        'automated_measurement_plan_id': plan['plan']['plan_id'],
        'planner_version': plan['planner_version'],
        'planned_measurement_role': row['measurement_role'],
        'planned_construct': row['construct'],
        'planned_target_population': row['target_population'],
        'planned_evidence_tier': row['evidence_tier'],
        'planned_applicability': row['applicability'],
        'planned_applicability_prerequisites': row['applicability_prerequisites'],
        'planned_response_semantics': row['expected_response_semantics'],
    })
    # The provenance returned here is persisted with the run receipt and is the
    # only place the server-owned role, population and applicability survive.
    # The QG response contract deliberately does not echo them, so a caller must
    # never try to recover them from the generated question body.
    return {k: v for k, v in planned.items() if k not in ('automated', 'row')} | {
        'plan_id': plan['plan']['plan_id'],
        'measurement_role': row['measurement_role'],
        'evidence_tier': row['evidence_tier'],
        'construct': row['construct'],
        'target_population': row['target_population'],
        'applicability': row['applicability'],
        'applicability_prerequisites': list(row['applicability_prerequisites'] or ()),
        'expected_response_semantics': row['expected_response_semantics'],
        'planned_measurements': plan['summary']['planned_measurements'],
        'requires_owner_classification_stage': False,
    }


__all__ = [
    'ALL_ELIGIBLE', 'CONDITIONAL_FOLLOW_UP', 'INDEPENDENT', 'PRIMARY',
    'application_measurement_plan', 'inject_application_plan',
]
