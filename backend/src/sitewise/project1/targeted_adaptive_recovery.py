"""Bounded Path 2 recovery planning for the two-path adaptive workflow.

Only an AR evaluation that identifies a scientifically justified missing
conditional measurement may open targeted QG recovery. Provider, schema,
validation and unsupported-condition problems receive their own recovery route.
Additional questions are never generated to compensate for an unrelated defect.
"""
from __future__ import annotations

from dataclasses import dataclass

from sitewise.project1.adaptive_relationship_evaluation import (
    AR_PROVIDER_FAILURE, AR_SCHEMA_FAILURE, AR_VALIDATION_FAILURE,
    LEGITIMATELY_INDEPENDENT, MISSING_CONDITIONAL_MEASUREMENT, RECOVERY_TARGETED_QG,
    UNSUPPORTED_APPLICABILITY_REPRESENTATION, VALID_CONDITIONAL_DESIGN,
)

MAX_CONFIRMED_QUESTIONS = 15
PATH_1_INITIAL = 'PATH_1_INITIAL_GENERATION'
PATH_2_TARGETED = 'PATH_2_AUTOMATIC_TARGETED_RECOVERY'


@dataclass(frozen=True)
class BoundedRecoveryPolicy:
    max_confirmed_questions: int = MAX_CONFIRMED_QUESTIONS
    max_targeted_qg_questions: int = 1
    max_ar_reevaluations: int = 1
    stop_on_unknown_outcome: bool = True
    allow_full_regeneration: bool = False
    require_owner_classification: bool = False

    def as_dict(self) -> dict:
        return {
            'max_confirmed_questions': self.max_confirmed_questions,
            'max_targeted_qg_questions': self.max_targeted_qg_questions,
            'max_ar_reevaluations': self.max_ar_reevaluations,
            'stop_on_unknown_outcome': self.stop_on_unknown_outcome,
            'allow_full_regeneration': self.allow_full_regeneration,
            'require_owner_classification': self.require_owner_classification,
        }


DEFAULT_POLICY = BoundedRecoveryPolicy()


def build_recovery_plan(
    evaluation: dict,
    *,
    automated_plan: dict,
    confirmed_pool: dict,
    policy: BoundedRecoveryPolicy = DEFAULT_POLICY,
    generation_authorized: bool = True,
    budget_available: bool = True,
) -> dict:
    """Return the only recovery action justified by the AR evaluation."""
    category = evaluation.get('category')
    unknown = bool(evaluation.get('unknown_outcome'))
    existing = list((confirmed_pool or {}).get('questions') or [])
    remaining = policy.max_confirmed_questions - len(existing)
    base = {
        'evaluation_category': category,
        'path': PATH_1_INITIAL,
        'automatic_action': 'NONE',
        'targeted_qg_dispatch': False,
        'ar_reevaluation': False,
        'full_regeneration': False,
        'owner_intervention_required': False,
        'unknown_outcome_accounted': unknown,
        'remaining_confirmed_pool_capacity': max(0, remaining),
        'policy': policy.as_dict(),
    }
    if category == VALID_CONDITIONAL_DESIGN:
        return {**base, 'automatic_action': 'PREPARE_EGD_CS_INTEGRATION'}
    if category == LEGITIMATELY_INDEPENDENT:
        return {**base, 'automatic_action': 'ACCEPT_INDEPENDENT_ROUTING'}
    if category == AR_SCHEMA_FAILURE:
        return {**base, 'automatic_action': 'VERIFY_AND_CORRECT_RESPONSE_SCHEMA'}
    if category == AR_PROVIDER_FAILURE:
        return {**base,
                'automatic_action': 'SCOPED_AR_RECOVERY_IF_ALLOWED',
                'ar_reevaluation': not (unknown and policy.stop_on_unknown_outcome),
                'owner_intervention_required': bool(
                    unknown and policy.stop_on_unknown_outcome)}
    if category == AR_VALIDATION_FAILURE:
        return {**base, 'automatic_action': 'SCOPED_AR_RECOVERY'}
    if category == UNSUPPORTED_APPLICABILITY_REPRESENTATION:
        return {**base, 'automatic_action': 'INVESTIGATE_CONDITION_FACT_MECHANISM'}
    if category != MISSING_CONDITIONAL_MEASUREMENT:
        return {**base, 'automatic_action': 'REQUEST_OWNER_DECISION',
                'owner_intervention_required': True}

    plan = (automated_plan or {}).get('plan') or automated_plan or {}
    rows = plan.get('measurements') or []
    conditional = [r for r in rows
                   if r.get('measurement_role') == 'CONDITIONAL_FOLLOW_UP']
    blueprint = next(
        (b for b in plan.get('derived_fact_blueprints') or []
         if b.get('follow_up_intent_id')
         in {r.get('intent_id') for r in conditional}), None)
    if not conditional or not blueprint:
        return {**base, 'automatic_action': 'REQUEST_OWNER_DECISION',
                'owner_intervention_required': True,
                'reason': 'PLAN_DOES_NOT_DEFINE_MISSING_FOLLOW_UP'}

    row = conditional[0]
    prerequisite = row.get('applicability_prerequisites') or []
    blocked = []
    if remaining < policy.max_targeted_qg_questions:
        blocked.append('CONFIRMED_POOL_CAPACITY_EXHAUSTED')
    if not generation_authorized:
        blocked.append('GENERATION_CONSENT_NOT_COVERED')
    if not budget_available:
        blocked.append('AUTHORIZED_BUDGET_NOT_AVAILABLE')
    if unknown and policy.stop_on_unknown_outcome:
        blocked.append('UNKNOWN_PROVIDER_OUTCOME')

    suggested = {
        **base,
        'path': PATH_2_TARGETED,
        'automatic_action': 'GENERATE_ONLY_MISSING_FOLLOW_UP',
        'targeted_qg_dispatch': not blocked,
        'ar_reevaluation': not blocked,
        'owner_intervention_required': bool(blocked),
        'blocking_reasons': blocked,
        'affected_research_objective': next(
            (r.get('objective_id') for r in rows
             if r.get('measurement_id') == blueprint.get('source_measurement_id')), None),
        'existing_primary_measurement_id': blueprint.get('source_measurement_id'),
        'missing_follow_up': {
            'measurement_id': row.get('measurement_id'),
            'intent_id': row.get('intent_id'),
            'construct': row.get('construct'),
            'purpose': row.get('purpose'),
            'target_population': row.get('target_population'),
            'evidence_tier': row.get('evidence_tier'),
            'response_semantics': row.get('expected_response_semantics'),
        },
        'scientific_justification': row.get('construct'),
        'intended_target_population': row.get('target_population'),
        'proposed_applicability_prerequisite': {
            'fact_id': blueprint.get('fact_id'),
            'relationship': blueprint.get('relationship'),
            'trigger_selector': blueprint.get('trigger_selector'),
            'trigger_code_hints': blueprint.get('trigger_code_hints'),
            'trigger_exclusion_hints': blueprint.get('trigger_exclusion_hints'),
            'approval_ref': blueprint.get('approval_ref'),
            'nonresponse_rule': blueprint.get('nonresponse_rule'),
            'plan_prerequisites': prerequisite,
        },
        'additional_questions_required': policy.max_targeted_qg_questions,
        'preserve_unaffected_approved_questions': True,
        'regenerate_entire_questionnaire': False,
        'owner_classification_required': False,
        'owner_routing_expression_required': False,
        'follow_up_steps': (
            'GENERATE_MISSING_FOLLOW_UP',
            'REUSE_QUESTION_REVIEW_AND_CONFIRMATION',
            'REEVALUATE_UPDATED_POOL_WITH_REAL_AR',
            'VALIDATE_ADAPTIVE_DESIGN',
            'PREPARE_EGD_CS_INTEGRATION',
        ),
    }
    return suggested


__all__ = [
    'DEFAULT_POLICY', 'MAX_CONFIRMED_QUESTIONS', 'PATH_1_INITIAL', 'PATH_2_TARGETED',
    'BoundedRecoveryPolicy', 'build_recovery_plan',
]
