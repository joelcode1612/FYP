"""Automated, server-owned questionnaire measurement planning.

This module implements the two-path workflow's common first step. It derives
measurement roles, applicability prerequisites and evidence tiers from artifacts
that already exist in the application: confirmed business requirements, approved
research objectives, approved measurement intents/specifications, source-bound
facts, previously eligible questions and the approved target population.

It deliberately does **not** ask the entrepreneur to classify questions, choose
response-code conditions or write routing expressions. Missing evidence is held
rather than invented. The result is planning metadata for QG/AR; it is not owner
approval, a routing rule, a generated question or a publication decision.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from sitewise.project1.contracts import digest
from sitewise.project1.questionnaire_measurement_plan import (
    PLAN_SCHEMA_VERSION, ApplicabilityPrerequisite, MeasurementRow,
    QuestionnaireMeasurementPlan,
)

AUTO_PLAN_VERSION = 'QG-AUTOMATED-MEASUREMENT-PLAN-1'
AUTO_PLAN_SCHEMA_VERSION = 'questionnaire-measurement-plan/2'

PRIMARY = 'PRIMARY'
INDEPENDENT = 'INDEPENDENT'
CONDITIONAL_FOLLOW_UP = 'CONDITIONAL_FOLLOW_UP'
ALLOWED_ROLES = frozenset({PRIMARY, INDEPENDENT, CONDITIONAL_FOLLOW_UP})

MANDATORY = 'MANDATORY_WHEN_APPLICABLE'
CONDITIONALLY_MANDATORY = 'CONDITIONALLY_MANDATORY_WHEN_APPLICABLE'
SUPPLEMENTARY = 'SUPPLEMENTARY'
ALLOWED_TIERS = frozenset({MANDATORY, CONDITIONALLY_MANDATORY, SUPPLEMENTARY})

PLANNED = 'PLANNED'
HELD = 'HELD_MISSING_GOVERNING_EVIDENCE'
NONRESPONSE_RULE = 'MISSING_REFUSAL_OR_CANNOT_JUDGE_IS_UNRESOLVED'


@dataclass(frozen=True)
class AutomatedPlan:
    plan: QuestionnaireMeasurementPlan
    summary: dict

    def as_dict(self) -> dict:
        return {
            'contract': 'sitewise-automated-measurement-plan/1',
            'planner_version': AUTO_PLAN_VERSION,
            'requires_owner_classification_stage': False,
            'plan': self.plan.as_dict(),
            'summary': self.summary,
        }


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _text(value: Any) -> str:
    return '' if value is None else str(value).strip()


def _index(rows: Iterable[dict], *keys: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        for key in keys:
            value = _text(row.get(key))
            if value:
                out[value] = row
    return out


def _fact_refs(*rows: dict) -> list[str]:
    refs: list[str] = []
    for row in rows:
        for value in _as_list(row.get('source_bound_fact_ids') or row.get('fact_ids')):
            text = _text(value)
            if text:
                refs.append(text)
    return sorted(set(refs))


def _response_semantics(intent: dict, spec: dict, prerequisite: dict | None) -> dict:
    merged: dict[str, Any] = {}
    for source in (spec, intent):
        for key in (
            'requested_format', 'response_format', 'supported_formats',
            'unit', 'boundary_source', 'selection_limits', 'exclusive_codes',
            'non_substantive_codes', 'denominator_codes', 'response_evidence_policy',
        ):
            if key in source and source[key] not in (None, '', [], {}):
                merged[key] = source[key]
    if prerequisite:
        merged['applicability_selector'] = (
            prerequisite.get('trigger_selector')
            or prerequisite.get('applicability_selector')
            or 'GOVERNED_DERIVED_BOOLEAN_FACT')
        merged['trigger_code_hints'] = _as_list(
            prerequisite.get('trigger_codes')
            or prerequisite.get('code_hints')
            or prerequisite.get('trigger_words'))
        merged['trigger_exclusion_hints'] = _as_list(
            prerequisite.get('trigger_exclude_words')
            or prerequisite.get('exclusion_words'))
    merged['authority'] = 'SERVER_OWNED_RESPONSE_SEMANTICS_NOT_QUESTION_CONTENT'
    return merged


def _evidence_tier(intent: dict, spec: dict, role: str) -> str:
    explicit = _text(spec.get('evidence_tier') or intent.get('evidence_tier')).upper()
    if explicit in ALLOWED_TIERS:
        return explicit
    if role == CONDITIONAL_FOLLOW_UP:
        return CONDITIONALLY_MANDATORY
    purpose = _text(spec.get('purpose') or intent.get('purpose')).upper()
    return MANDATORY if purpose == 'VALIDATION' else SUPPLEMENTARY


def _infer_role(intent: dict, spec: dict, has_prerequisite: bool) -> str:
    explicit = _text(spec.get('measurement_role') or intent.get('measurement_role')).upper()
    if explicit in ALLOWED_ROLES:
        return explicit
    if has_prerequisite:
        return CONDITIONAL_FOLLOW_UP
    if spec.get('independent') is True or intent.get('independent') is True:
        return INDEPENDENT
    if spec.get('primary_for_objective') is True or intent.get('primary_for_objective') is True:
        return PRIMARY
    return INDEPENDENT


def build_automated_plan(artifacts: dict) -> AutomatedPlan:
    """Derive one questionnaire-level plan from existing approved artifacts."""
    artifacts = artifacts or {}
    owner_classifications = artifacts.get('owner_classifications')
    if owner_classifications:
        raise ValueError('owner classification stage is not permitted')

    objectives = [_text(v) for v in _as_list(artifacts.get('approved_objectives')) if _text(v)]
    if not objectives:
        raise ValueError('approved_objectives is required')
    intents = [i for i in _as_list(artifacts.get('measurement_intents')) if isinstance(i, dict)]
    if not intents:
        raise ValueError('measurement_intents is required')

    specs = _index(_as_list(artifacts.get('existing_measurement_specifications')),
                   'intent_id', 'measurement_id', 'measurement_specification_id')
    prerequisites = _index(
        _as_list(artifacts.get('applicability_prerequisite_definitions')),
        'follow_up_intent_id', 'measurement_id', 'prerequisite_id')
    eligible = _index(_as_list(artifacts.get('eligible_questions')),
                      'measurement_id', 'question_id', 'intent_id')
    source_facts = artifacts.get('source_bound_facts') or {}
    target_population = _text(artifacts.get('target_population'))
    confirmed_requirements = artifacts.get('confirmed_business_requirements') or {}

    rows: list[MeasurementRow] = []
    holds: list[dict] = []
    classification: list[dict] = []
    blueprints: list[dict] = []
    derived_facts: list[Any] = []
    independent: list[str] = []
    seen: set[str] = set()

    for intent in intents:
        intent_id = _text(intent.get('intent_id') or intent.get('id'))
        if not intent_id or intent_id in seen:
            holds.append({'code': 'QG_PLAN_INTENT_ID_INVALID', 'intent_id': intent_id})
            continue
        seen.add(intent_id)
        spec = specs.get(intent_id, {})
        prerequisite = prerequisites.get(intent_id, {})
        objective_id = _text(spec.get('objective_id') or intent.get('objective_id'))
        purpose = _text(spec.get('purpose') or intent.get('purpose'))
        construct = _text(spec.get('construct') or intent.get('construct'))
        population = _text(spec.get('target_population') or intent.get('target_population')
                           or target_population)
        measurement_id = _text(spec.get('measurement_id')
                               or intent.get('measurement_id')
                               or intent_id + '-M')
        basis = [
            'measurement_intent:' + intent_id,
            'approved_objective:' + objective_id,
        ]
        if spec:
            basis.append('existing_measurement_specification:' + _text(
                spec.get('measurement_specification_id') or spec.get('measurement_id')
                or intent_id))
        question = eligible.get(intent_id) or eligible.get(measurement_id)
        if question:
            basis.append('eligible_question:' + _text(
                question.get('question_id') or question.get('measurement_id')))
        refs = _fact_refs(intent, spec, confirmed_requirements)
        missing_facts = [r for r in refs if r not in source_facts]
        if (not objective_id or objective_id not in objectives or not construct
                or not population or missing_facts):
            holds.append({
                'code': 'QG_PLAN_INSUFFICIENT_GOVERNING_EVIDENCE',
                'intent_id': intent_id,
                'objective_id': objective_id,
                'missing_objective': not objective_id or objective_id not in objectives,
                'missing_construct': not construct,
                'missing_target_population': not population,
                'missing_source_bound_facts': missing_facts,
            })
            continue

        has_prerequisite = bool(prerequisite)
        role = _infer_role(intent, spec, has_prerequisite)
        if role not in ALLOWED_ROLES:
            holds.append({'code': 'QG_PLAN_ROLE_UNSUPPORTED', 'intent_id': intent_id})
            continue
        tier = _evidence_tier(intent, spec, role)
        semantics = _response_semantics(intent, spec, prerequisite or None)

        prereq_row = None
        dimension_scope = None
        if has_prerequisite:
            source_measurement_id = _text(
                prerequisite.get('primary_measurement_id')
                or prerequisite.get('source_measurement_id'))
            fact_id = _text(prerequisite.get('derived_fact_id') or prerequisite.get('fact_id'))
            approval_ref = _text(prerequisite.get('approval_ref'))
            relationship = _text(prerequisite.get('relationship')
                                 or prerequisite.get('expected_relationship'))
            selector = prerequisite.get('trigger_selector') or prerequisite.get('applicability_selector')
            dimension = _text(prerequisite.get('prerequisite_dimension')).upper()
            if dimension and not source_measurement_id:
                # A dimension-scoped opportunity: the planner has identified that
                # this measurement is only interpretable within a value of a
                # declared context dimension, but no confirmed question measures
                # that dimension yet. The concrete primary and its answer codes
                # are resolved against the actual pool by the adaptive routing
                # contract, so nothing is guessed here and the measurement is not
                # silently downgraded to an independent one.
                trigger_values = [_text(v) for v in _as_list(prerequisite.get('trigger_values'))
                                  if _text(v)]
                if not fact_id or not approval_ref or not relationship or len(trigger_values) < 2:
                    holds.append({
                        'code': 'QG_PLAN_PREREQUISITE_INCOMPLETE',
                        'intent_id': intent_id,
                        'missing': [k for k, v in {
                            'derived_fact_id': fact_id,
                            'approval_ref': approval_ref,
                            'relationship': relationship,
                            'trigger_values': len(trigger_values) >= 2,
                        }.items() if not v],
                    })
                    continue
                dimension_scope = {
                    'prerequisite_dimension': dimension,
                    'trigger_values': trigger_values,
                    'intended_applicability': _text(prerequisite.get('intended_applicability')),
                    'intended_target_population': _text(
                        prerequisite.get('intended_target_population')),
                    'requires_owner_adoption': prerequisite.get('requires_owner_adoption') is True,
                }
                basis.append('applicability_opportunity:' + dimension)
            elif (not source_measurement_id or not fact_id or not approval_ref
                    or not relationship or not selector):
                holds.append({
                    'code': 'QG_PLAN_PREREQUISITE_INCOMPLETE',
                    'intent_id': intent_id,
                    'missing': [
                        k for k, v in {
                            'source_measurement_id': source_measurement_id,
                            'derived_fact_id': fact_id,
                            'approval_ref': approval_ref,
                            'relationship': relationship,
                            'selector': selector,
                        }.items() if not v],
                })
                continue
            if dimension_scope is None:
                prereq_row = ApplicabilityPrerequisite(
                    primary_measurement_id=source_measurement_id,
                    relationship=relationship,
                    derived_fact_id=fact_id,
                    nonresponse_rule=_text(prerequisite.get('nonresponse_rule')) or NONRESPONSE_RULE,
                )
                blueprints.append({
                    'fact_id': fact_id,
                    'source_measurement_id': source_measurement_id,
                    'follow_up_intent_id': intent_id,
                    'relationship': relationship,
                    'trigger_selector': selector,
                    'trigger_code_hints': _as_list(prerequisite.get('trigger_codes')
                                                   or prerequisite.get('code_hints')
                                                   or prerequisite.get('trigger_words')),
                    'trigger_exclusion_hints': _as_list(
                        prerequisite.get('trigger_exclude_words')
                        or prerequisite.get('exclusion_words')),
                    'approval_ref': approval_ref,
                    'nonresponse_rule': prereq_row.nonresponse_rule,
                    'binding': 'AFTER_GENERATION_AGAINST_ACTUAL_OPTION_CODES',
                })
                basis.append('applicability_prerequisite:' + fact_id)
            applicability = 'ANSWER_DRIVEN_CONDITIONAL_FOLLOW_UP'
        else:
            applicability = 'ALL_ELIGIBLE_RESPONDENTS'
        if dimension_scope is not None:
            # The identified dimension, its declared values and the fact identity
            # travel with the measurement so the routing contract can resolve the
            # concrete primary against the real pool and the owner can see what
            # was proposed and why.
            semantics = {**(semantics or {}),
                         'applicability_opportunity': dimension_scope,
                         'derived_fact_id': fact_id,
                         'relationship': relationship,
                         'approval_ref': approval_ref}
            if dimension_scope['intended_target_population']:
                population = dimension_scope['intended_target_population']

        row = MeasurementRow(
            measurement_id=measurement_id,
            intent_id=intent_id,
            measurement_role=role,
            purpose=purpose,
            construct=construct,
            target_population=population,
            qualification_requirements=tuple(
                _text(v) for v in _as_list(
                    spec.get('qualification_requirements')
                    or intent.get('qualification_requirements')) if _text(v)),
            applicability=applicability,
            evidence_tier=tier,
            prerequisites=(prereq_row,) if prereq_row else (),
            expected_response_semantics=semantics,
            classification_source='AUTOMATED_FROM_EXISTING_APPROVED_ARTIFACTS',
            classification_basis=tuple(basis),
        )
        rows.append(row)
        if role == INDEPENDENT:
            independent.append(measurement_id)
        classification.append({
            'intent_id': intent_id,
            'measurement_id': measurement_id,
            'measurement_role': role,
            'evidence_tier': tier,
            'status': PLANNED,
            'basis': basis,
            'source_bound_fact_refs': refs,
            'eligible_question_refs': [q for q in basis if q.startswith('eligible_question:')],
        })

    plan_id = _text(artifacts.get('plan_id')) or (
        'QAMP-AUTO-' + digest({
            'objectives': objectives,
            'intents': [i.get('intent_id') or i.get('id') for i in intents],
            'facts': sorted(str(k) for k in source_facts.keys()),
        })[:12].upper())
    plan = QuestionnaireMeasurementPlan(
        plan_id=plan_id,
        schema_version=AUTO_PLAN_SCHEMA_VERSION,
        source='AUTOMATED_FROM_EXISTING_APPROVED_ARTIFACTS',
        measurements=tuple(rows),
        independent_measurements=tuple(independent),
        derived_facts=tuple(derived_facts),
        derived_fact_blueprints=tuple(blueprints),
        auto_classification=tuple(classification),
        holds=tuple(holds),
        notes=(
            'No entrepreneur classification page, routing expression or additional generation pathway is introduced.',
            'Missing governing evidence is held; it is never replaced by an invented fact or relationship.',
            'Derived fact blueprints bind to actual generated option codes only after generation and validation.',
        ),
    )
    summary = {
        'planned_measurements': len(rows),
        'primary': sum(1 for r in rows if r.measurement_role == PRIMARY),
        'independent': sum(1 for r in rows if r.measurement_role == INDEPENDENT),
        'conditional_follow_up': sum(
            1 for r in rows if r.measurement_role == CONDITIONAL_FOLLOW_UP),
        'held_measurements': len(holds),
        'derived_fact_blueprints': len(blueprints),
        'requires_owner_classification_stage': False,
        'generated_from': 'EXISTING_APPROVED_ARTIFACTS_ONLY',
    }
    return AutomatedPlan(plan=plan, summary=summary)


__all__ = [
    'AUTO_PLAN_SCHEMA_VERSION', 'AUTO_PLAN_VERSION', 'CONDITIONAL_FOLLOW_UP',
    'CONDITIONALLY_MANDATORY', 'HELD', 'INDEPENDENT', 'MANDATORY', 'NONRESPONSE_RULE',
    'PLANNED', 'PRIMARY', 'SUPPLEMENTARY', 'AutomatedPlan', 'build_automated_plan',
]
