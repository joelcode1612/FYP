"""Assessment-scoped measurement declarations for the adaptive acceptance run.

A declaration names, for one assessment only, the adaptive measurement group the
owner has approved: one prerequisite measurement and the conditional follow-ups
that depend on it. It is data, not logic — the existing parameterised planner,
QG contract and AR contract consume it unchanged, so nothing here is hardcoded
for future assessments.

Why a file and not a code constant: the group is a scientific decision about one
study. A constant would silently apply it to every assessment, which the owner
explicitly ruled out. A per-assessment file keeps the decision local, reviewable
and removable without touching the engine.

Contract of one declaration file (JSON)::

    {
      "contract": "sitewise-assessment-measurement-declaration/1",
      "assessment_id": "<uuid>",
      "group_id": "<stable id>",
      "approved_by": "OWNER_CHAT_DIRECTIVE",
      "measurements": [
        {
          "intent_id": "O05-SEATING-DINEIN",
          "objective_id": "O05",
          "purpose": "EXPLORATION",
          "measurement_role": "CONDITIONAL_FOLLOW_UP",
          "construct": "...",
          "target_population": "...",
          "applicability": "RESPONDENTS_CHOOSING_DINE_IN",
          "evidence_tier": "CONDITIONALLY_MANDATORY_WHEN_APPLICABLE",
          "prerequisites": [
            {"primary_measurement_id": "v7:<prerequisite question id>",
             "relationship": "...", "true_codes": ["DINE_IN"]}
          ]
        }
      ]
    }

A measurement without ``prerequisites`` is refused when its role is
``CONDITIONAL_FOLLOW_UP``: a conditional follow-up always has a declared cause.
"""
from __future__ import annotations

import json
from pathlib import Path

from sitewise.project1.contracts import WorkflowHeld

CONTRACT = 'sitewise-assessment-measurement-declaration/1'
ROOT = Path(__file__).resolve().parents[3] / 'config' / 'measurement_declarations'

_ALLOWED_ROLES = frozenset({'PRIMARY', 'INDEPENDENT', 'CONDITIONAL_FOLLOW_UP'})


def _path(assessment_id) -> Path:
    return ROOT / f'{str(assessment_id)}.json'


def load(assessment_id) -> dict | None:
    """Return the validated declaration for one assessment, or ``None``.

    ``None`` is the normal case: most assessments declare no adaptive group.
    A malformed file is an error, never a silent skip, because a declaration that
    cannot be read must not degrade into "no conditional measurements" without
    anyone noticing.
    """
    path = _path(assessment_id)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except ValueError as exc:
        raise WorkflowHeld('MEASUREMENT_DECLARATION_UNREADABLE') from exc
    return validate(data, assessment_id=assessment_id)


def validate(data: dict, *, assessment_id) -> dict:
    if not isinstance(data, dict):
        raise WorkflowHeld('MEASUREMENT_DECLARATION_INVALID')
    if data.get('contract') != CONTRACT:
        raise WorkflowHeld('MEASUREMENT_DECLARATION_CONTRACT_UNKNOWN')
    if str(data.get('assessment_id')) != str(assessment_id):
        raise WorkflowHeld('MEASUREMENT_DECLARATION_ASSESSMENT_MISMATCH')
    if not str(data.get('group_id') or '').strip():
        raise WorkflowHeld('MEASUREMENT_DECLARATION_GROUP_REQUIRED')
    measurements = data.get('measurements')
    if not isinstance(measurements, list) or not measurements:
        raise WorkflowHeld('MEASUREMENT_DECLARATION_MEASUREMENTS_REQUIRED')

    seen: set[str] = set()
    conditional = 0
    for row in measurements:
        if not isinstance(row, dict):
            raise WorkflowHeld('MEASUREMENT_DECLARATION_INVALID')
        intent_id = str(row.get('intent_id') or '').strip()
        if not intent_id or intent_id in seen:
            raise WorkflowHeld('MEASUREMENT_DECLARATION_INTENT_INVALID')
        seen.add(intent_id)
        role = str(row.get('measurement_role') or '').strip().upper()
        if role not in _ALLOWED_ROLES:
            raise WorkflowHeld('MEASUREMENT_DECLARATION_ROLE_INVALID')
        for key in ('objective_id', 'purpose', 'construct', 'target_population'):
            if not str(row.get(key) or '').strip():
                raise WorkflowHeld('MEASUREMENT_DECLARATION_FIELD_REQUIRED')
        prerequisites = row.get('prerequisites') or []
        if role == 'CONDITIONAL_FOLLOW_UP':
            conditional += 1
            if not isinstance(prerequisites, list) or not prerequisites:
                raise WorkflowHeld('MEASUREMENT_DECLARATION_PREREQUISITE_REQUIRED')
        for prerequisite in prerequisites:
            if not isinstance(prerequisite, dict):
                raise WorkflowHeld('MEASUREMENT_DECLARATION_PREREQUISITE_INVALID')
            if not str(prerequisite.get('primary_measurement_id') or '').strip():
                raise WorkflowHeld('MEASUREMENT_DECLARATION_PREREQUISITE_INVALID')
            codes = prerequisite.get('true_codes')
            if not isinstance(codes, list) or not codes:
                # A follow-up with no triggering codes is not a conditional
                # relationship; it would have to be asked of everyone.
                raise WorkflowHeld('MEASUREMENT_DECLARATION_TRUE_CODES_REQUIRED')
    if conditional == 0:
        raise WorkflowHeld('MEASUREMENT_DECLARATION_CONDITIONAL_REQUIRED')
    return data


def plan_row(measurement: dict, *, group_id: str = '') -> dict:
    """Project one declared measurement into the authoritative plan-row shape.

    The QG request planner, the persisted question and the adaptive routing
    context all consume this one shape, so the declared role, population,
    applicability and prerequisite travel as data instead of being re-derived at
    each hop. ``primary_measurement_id`` keeps its ``v7:`` prefix: that is the
    identifier the confirmed pool and the routing context use.
    """
    return {
        'plan_id': ('DECLARED/' + group_id) if group_id else 'DECLARED',
        'measurement_id': str(measurement.get('intent_id') or ''),
        'intent_id': str(measurement.get('intent_id') or ''),
        'objective_id': str(measurement.get('objective_id') or ''),
        'measurement_role': str(measurement.get('measurement_role') or '').upper(),
        'purpose': str(measurement.get('purpose') or ''),
        'construct': str(measurement.get('construct') or ''),
        'target_population': str(measurement.get('target_population') or ''),
        'applicability': str(measurement.get('applicability') or ''),
        'evidence_tier': str(measurement.get('evidence_tier') or ''),
        'applicability_prerequisites': [
            {
                'primary_measurement_id': str(row.get('primary_measurement_id') or ''),
                'relationship': str(row.get('relationship') or ''),
                'derived_fact_id': str(row.get('derived_fact_id') or ''),
                # The triggering answer codes are part of the approved
                # applicability contract. Without them the adaptive layer would
                # fall back to matching option labels against the population
                # text, which cannot express "dine-in or equal preference".
                'true_codes': [str(code) for code in (row.get('true_codes') or [])],
                'nonresponse_rule': str(
                    row.get('nonresponse_rule')
                    or 'MISSING_REFUSAL_OR_CANNOT_JUDGE_IS_UNRESOLVED'),
            } for row in (measurement.get('prerequisites') or [])],
    }


def plan_rows(assessment_id) -> dict[str, dict]:
    """Declared plan rows for one assessment, keyed by intent id."""
    data = load(assessment_id)
    if not data:
        return {}
    group_id = str(data.get('group_id') or '')
    return {str(row['intent_id']): plan_row(row, group_id=group_id)
            for row in data['measurements']}


def measurements(assessment_id) -> tuple[dict, ...]:
    """Declared measurements for one assessment; empty when none is declared."""
    data = load(assessment_id)
    return tuple(data['measurements']) if data else ()


def pending(assessment_id, *, persisted_intent_ids=()) -> tuple[dict, ...]:
    """Declared measurements that have no persisted question yet.

    Used by the QG request planner so a re-run asks only for what is missing
    rather than regenerating questions that already exist and are valid.
    """
    done = {str(v) for v in persisted_intent_ids}
    return tuple(row for row in measurements(assessment_id)
                 if str(row.get('intent_id')) not in done)


__all__ = ['CONTRACT', 'ROOT', 'load', 'measurements', 'pending', 'plan_row',
           'plan_rows', 'validate']
