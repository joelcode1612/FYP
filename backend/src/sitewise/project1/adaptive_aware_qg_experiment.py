"""Isolated adaptive-aware QG measurement-planning prototype.

This module is deliberately NOT wired into production execution. It supplies a
server-owned questionnaire-level measurement plan to the existing
individual-question QG path. The candidate schema, validation, measurement
authority, abstention rules and persistence are unchanged. AR remains the
independent design evaluator, and QG is given no routing or adoption authority.
"""
from __future__ import annotations

from copy import deepcopy

from sitewise.project1.prompts import (
    ADAPTIVE_AWARE_AMENDMENT, PROMPTS,
)
from sitewise.project1.questionnaire_measurement_plan import (
    MEASUREMENT_PLAN_VERSION, get_plan, plan_for_intent,
)

PROMPT_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2'
PROMPT = PROMPTS[PROMPT_KEY]
PROMPT_VERSION = PROMPT.version


def measurement_plan() -> dict:
    """Return the generic, server-owned questionnaire-level plan artifact."""
    return get_plan('QAMP-ACCESS-1').as_dict()


def inject_measurement_plan(source: dict) -> dict:
    """Return an enhanced copy of a captured QG user input; never mutate source."""
    payload = deepcopy(source)
    plan = measurement_plan()
    payload['questionnaire_measurement_plan'] = plan
    individual = payload.setdefault('individual_request', {})
    intent_id = individual.get('measurement_intent_id')
    if intent_id:
        row = plan_for_intent(intent_id)
        individual['planned_measurement_role'] = row['measurement_role']
        individual['planned_construct'] = row['construct']
        individual['planned_target_population'] = row['target_population']
        individual['planned_qualification_requirements'] = row['qualification_requirements']
        individual['planned_applicability'] = row['applicability']
        individual['planned_applicability_prerequisites'] = row['applicability_prerequisites']
        individual['planned_evidence_tier'] = row['evidence_tier']
    return payload


__all__ = [
    'ADAPTIVE_AWARE_AMENDMENT', 'MEASUREMENT_PLAN_VERSION', 'PROMPT', 'PROMPT_KEY',
    'PROMPT_VERSION', 'inject_measurement_plan', 'measurement_plan',
]
