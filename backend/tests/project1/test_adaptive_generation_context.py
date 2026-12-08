"""Pure checks for the maintained Stage 4 adaptive generation context.

No provider call, database row, respondent answer or publication state is
involved. These tests prove that the planner is metadata-only and that the
governed switch selects the registered prompt without changing legacy defaults.
"""
from types import SimpleNamespace

from sitewise.core import config
from sitewise.services import legacy_qg_generation as generation
from sitewise.services.adaptive_generation_context import inject_application_plan


def _source(role='CORE', purpose='VALIDATION'):
    return SimpleNamespace(payload={
        'confirmed_bcb_projection': [
            {'source_ref': 'bcb:F1', 'value': 'Confirmed café concept'},
        ],
        'individual_request': {
            'objective_id': 'O01',
            'question_purpose': purpose,
            'measurement_intent': 'Measure stated visit interest',
            'measurement_role': role,
        },
    })


def test_disabled_default_keeps_legacy_prompt_and_version(monkeypatch):
    monkeypatch.setattr(config.settings, 'adaptive_qg_enabled', False)
    assert generation.active_prompt_key() == generation.PROMPT_KEY
    assert generation.active_service_version() == generation.SERVICE_VERSION


def test_enabled_switch_selects_registered_adaptive_prompt(monkeypatch):
    monkeypatch.setattr(config.settings, 'adaptive_qg_enabled', True)
    assert generation.active_prompt_key() == generation.ADAPTIVE_PROMPT_KEY
    assert generation.active_service_version() == generation.ADAPTIVE_SERVICE_VERSION
    assert generation.PROMPTS[generation.active_prompt_key()].version.endswith('-AA-2')


def test_application_plan_is_metadata_and_preserves_source_facts():
    source = _source()
    info = {
        'objective_id': 'O01',
        'purpose': 'VALIDATION',
        'measurement_intent_id': 'O01-VALIDATION-1',
    }
    provenance = inject_application_plan(source, info)
    payload = source.payload
    plan = payload['questionnaire_measurement_plan']
    individual = payload['individual_request']

    assert provenance['measurement_role'] == 'PRIMARY'
    assert provenance['evidence_tier'] == 'MANDATORY_WHEN_APPLICABLE'
    assert provenance['requires_owner_classification_stage'] is False
    assert plan['plan']['source'] == 'AUTOMATED_FROM_EXISTING_APPROVED_ARTIFACTS'
    assert individual['automated_measurement_plan_id'] == plan['plan']['plan_id']
    assert individual['planned_measurement_role'] == 'PRIMARY'
    assert individual['planned_applicability'] == 'ALL_ELIGIBLE_RESPONDENTS'
    # The confirmed fact remains a source-bound fact, not a generated answer.
    assert source.payload['confirmed_bcb_projection'][0]['value'] == 'Confirmed café concept'
    assert 'answer' not in plan['plan']['measurements'][0]


def test_explicit_conditional_role_is_preserved():
    source = _source(role='CONDITIONAL_FOLLOW_UP', purpose='EXPLORATION')
    provenance = inject_application_plan(source, {
        'objective_id': 'O01',
        'purpose': 'EXPLORATION',
        'measurement_intent_id': 'O01-EXPLORATION-2',
    })
    assert provenance['measurement_role'] == 'CONDITIONAL_FOLLOW_UP'
    assert provenance['evidence_tier'] == 'CONDITIONALLY_MANDATORY_WHEN_APPLICABLE'
