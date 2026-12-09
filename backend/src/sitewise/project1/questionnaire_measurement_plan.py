"""Questionnaire-level measurement plan for adaptive-aware generation.

This is a server-owned planning artifact. It is supplied to QG as metadata only
and to AR as governed context; it is never an approval, a routing rule, a
publication decision or a respondent-facing question. The mechanism is
objective-agnostic: an AO03 plan is one data entry in ``PLANS``, not a branch in
the code.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.derived_applicability_facts import DerivedBooleanFact

MEASUREMENT_PLAN_VERSION = 'QG-ADAPTIVE-AWARE-PLAN-2'
PLAN_SCHEMA_VERSION = 'questionnaire-measurement-plan/1'


@dataclass(frozen=True)
class ApplicabilityPrerequisite:
    primary_measurement_id: str
    relationship: str
    derived_fact_id: str
    nonresponse_rule: str = 'MISSING_REFUSAL_OR_CANNOT_JUDGE_IS_UNRESOLVED'


@dataclass(frozen=True)
class MeasurementRow:
    measurement_id: str
    intent_id: str
    measurement_role: str
    purpose: str
    construct: str
    target_population: str
    qualification_requirements: tuple[str, ...]
    applicability: str
    evidence_tier: str
    prerequisites: tuple[ApplicabilityPrerequisite, ...] = ()
    expected_response_semantics: dict = field(default_factory=dict)
    classification_source: str = 'EXISTING_APPROVED_MEASUREMENT_DEFINITION'
    classification_basis: tuple[str, ...] = ()


@dataclass(frozen=True)
class QuestionnaireMeasurementPlan:
    plan_id: str
    schema_version: str = PLAN_SCHEMA_VERSION
    source: str = 'SERVER_OWNED_APPROVED_INTENT_CATALOGUE'
    permanent_objectives: tuple[str, ...] = (
        'O01', 'O02', 'O03', 'O04', 'O05', 'O06')
    permanent_objectives_changed: bool = False
    additional_objective_mechanism_preserved: bool = True
    cross_objective_dependencies_introduced: bool = False
    negative_preference_as_screen_out: bool = False
    routing_authority_granted_to_qg: bool = False
    measurements: tuple[MeasurementRow, ...] = ()
    independent_measurements: tuple[str, ...] = ()
    derived_facts: tuple[DerivedBooleanFact, ...] = ()
    notes: tuple[str, ...] = ()
    derived_fact_blueprints: tuple[dict, ...] = ()
    auto_classification: tuple[dict, ...] = ()
    holds: tuple[dict, ...] = ()

    def as_dict(self) -> dict:
        return {
            'plan_id': self.plan_id,
            'plan_version': self.plan_id,
            'schema_version': self.schema_version,
            'source': self.source,
            'research_integrity': {
                'permanent_objectives': list(self.permanent_objectives),
                'permanent_objectives_changed': self.permanent_objectives_changed,
                'additional_objective_mechanism_preserved': self.additional_objective_mechanism_preserved,
                'cross_objective_dependencies_introduced': self.cross_objective_dependencies_introduced,
                'negative_preference_as_screen_out': self.negative_preference_as_screen_out,
                'routing_authority_granted_to_qg': self.routing_authority_granted_to_qg,
            },
            'measurements': [
                {
                    'measurement_id': m.measurement_id,
                    'intent_id': m.intent_id,
                    'measurement_role': m.measurement_role,
                    'purpose': m.purpose,
                    'construct': m.construct,
                    'target_population': m.target_population,
                    'qualification_requirements': list(m.qualification_requirements),
                    'applicability': m.applicability,
                    'applicability_prerequisites': [
                        {
                            'primary_measurement_id': p.primary_measurement_id,
                            'relationship': p.relationship,
                            'derived_fact_id': p.derived_fact_id,
                            'nonresponse_rule': p.nonresponse_rule,
                        } for p in m.prerequisites],
                    'evidence_tier': m.evidence_tier,
                    'expected_response_semantics': dict(m.expected_response_semantics),
                    'classification_source': m.classification_source,
                    'classification_basis': list(m.classification_basis),
                } for m in self.measurements],
            'independent_measurements': list(self.independent_measurements),
            'derived_facts': [f.as_dict() for f in self.derived_facts],
            'derived_fact_blueprints': [dict(v) for v in self.derived_fact_blueprints],
            'auto_classification': [dict(v) for v in self.auto_classification],
            'holds': [dict(v) for v in self.holds],
            'notes': list(self.notes),
        }


_DIFFICULTY_RESOLUTION = (
    'VERY_DIFFICULT', 'SOMEWHAT_DIFFICULT', 'NEITHER_EASY_NOR_DIFFICULT',
    'SOMEWHAT_EASY', 'VERY_EASY',
)

PLANS: dict[str, QuestionnaireMeasurementPlan] = {
    'QAMP-ACCESS-1': QuestionnaireMeasurementPlan(
        plan_id='QAMP-ACCESS-1',
        source='AO03 server-owned approved intent catalogue',
        measurements=(
            MeasurementRow(
                measurement_id='AO03-M-PRIMARY',
                intent_id='AO03-I01',
                measurement_role='PRIMARY',
                purpose='VALIDATION',
                construct='Perceived ease or difficulty reaching the confirmed location',
                target_population='All eligible respondents in the declared customer population',
                qualification_requirements=(),
                applicability='ALL_ELIGIBLE_RESPONDENTS',
                evidence_tier='MANDATORY_WHEN_APPLICABLE',
            ),
            MeasurementRow(
                measurement_id='AO03-M-BARRIERS',
                intent_id='AO03-I02',
                measurement_role='CONDITIONAL_FOLLOW_UP',
                purpose='EXPLORATION',
                construct='Specific perceived barriers to reaching the confirmed location',
                target_population='Respondents who report perceived difficulty reaching the confirmed location',
                qualification_requirements=(),
                applicability='RESPONDENTS_REPORTING_PERCEIVED_DIFFICULTY',
                evidence_tier='CONDITIONALLY_MANDATORY_WHEN_APPLICABLE',
                prerequisites=(ApplicabilityPrerequisite(
                    primary_measurement_id='AO03-M-PRIMARY',
                    relationship='SPECIFIC_BARRIERS_AFTER_REPORTED_DIFFICULTY',
                    derived_fact_id='DERIVED_REPORTED_DIFFICULTY',
                ),),
            ),
        ),
        independent_measurements=(
            'O01', 'O02', 'O03', 'O04', 'O05', 'O06',
            'AO01', 'AO02', 'AO04', 'AO05', 'AO06', 'AO07'),
        derived_facts=(
            DerivedBooleanFact(
                fact_id='DERIVED_REPORTED_DIFFICULTY',
                source_question_id='AO03-M-PRIMARY',
                true_codes=('VERY_DIFFICULT', 'SOMEWHAT_DIFFICULT'),
                resolution_codes=_DIFFICULTY_RESOLUTION,
                description='Respondent reported perceived difficulty reaching the confirmed location.',
                approval_ref='EXPERIMENT-OWNER-GOVERNED-MEASUREMENT-PLAN/1',
            ),
            DerivedBooleanFact(
                fact_id='DERIVED_VERY_DIFFICULT_ONLY',
                source_question_id='AO03-M-PRIMARY',
                true_codes=('VERY_DIFFICULT',),
                resolution_codes=_DIFFICULTY_RESOLUTION,
                description='Single-code positive control for reported difficulty.',
                approval_ref='EXPERIMENT-OWNER-GOVERNED-POSITIVE-CONTROL/1',
            ),
        ),
        notes=(
            'Derived facts are server-owned projections, not new question answers.',
            'TRUE/FALSE/UNRESOLVED is resolved before AR conditions are compiled.',
            'No negative preference, refusal or cannot-judge answer is a disqualification.',
        ),
    ),
}


def declared_plan_for_intent(intent_id: str) -> dict | None:
    """Server-owned plan row for one catalogue intent, searched across plans.

    Used by the QG request planner so a measurement whose authoritative plan row
    declares ``CONDITIONAL_FOLLOW_UP`` is dispatched as a conditional follow-up
    instead of being flattened to ``INDEPENDENT``. Returns ``None`` when no plan
    declares the intent, which keeps undeclared measurements independent rather
    than inventing a dependency for them.
    """
    if not intent_id:
        return None
    for plan in PLANS.values():
        row = next((m for m in plan.measurements if m.intent_id == intent_id), None)
        if row is not None:
            return {
                'plan_id': plan.plan_id,
                'measurement_id': row.measurement_id,
                'measurement_role': row.measurement_role,
                'purpose': row.purpose,
                'construct': row.construct,
                'target_population': row.target_population,
                'applicability': row.applicability,
                'evidence_tier': row.evidence_tier,
                'applicability_prerequisites': [
                    {
                        'primary_measurement_id': p.primary_measurement_id,
                        'relationship': p.relationship,
                        'derived_fact_id': p.derived_fact_id,
                        'nonresponse_rule': p.nonresponse_rule,
                    } for p in row.prerequisites],
            }
    return None


def get_plan(plan_id: str) -> QuestionnaireMeasurementPlan:
    try:
        return PLANS[plan_id]
    except KeyError:
        raise WorkflowHeld('QG_MEASUREMENT_PLAN_UNKNOWN') from None


def plan_for_intent(intent_id: str, plan_id: str = 'QAMP-ACCESS-1') -> dict:
    """Project one measurement row into a QG request without mutating the plan."""
    plan = get_plan(plan_id)
    row = next((m for m in plan.measurements if m.intent_id == intent_id), None)
    if row is None:
        raise WorkflowHeld('QG_MEASUREMENT_INTENT_NOT_PLANNED')
    return {
        'plan_id': plan.plan_id,
        'measurement_id': row.measurement_id,
        'measurement_role': row.measurement_role,
        'purpose': row.purpose,
        'construct': row.construct,
        'target_population': row.target_population,
        'qualification_requirements': list(row.qualification_requirements),
        'applicability': row.applicability,
        'applicability_prerequisites': [
            {
                'primary_measurement_id': p.primary_measurement_id,
                'relationship': p.relationship,
                'derived_fact_id': p.derived_fact_id,
                'nonresponse_rule': p.nonresponse_rule,
            } for p in row.prerequisites],
        'evidence_tier': row.evidence_tier,
        'expected_response_semantics': dict(row.expected_response_semantics),
        'classification_source': row.classification_source,
        'classification_basis': list(row.classification_basis),
    }


__all__ = [
    'MEASUREMENT_PLAN_VERSION', 'PLAN_SCHEMA_VERSION', 'PLANS',
    'ApplicabilityPrerequisite', 'MeasurementRow', 'QuestionnaireMeasurementPlan',
    'get_plan', 'plan_for_intent',
]
