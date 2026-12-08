"""Source-level compatibility for the governed adaptive prompt version."""
from sitewise.project1.qg_contract import ConfirmedFacts
from sitewise.project1.qg_explanation_contract import QGExplanationInput
from sitewise.project1.prompts import PROMPTS
from sitewise.services.legacy_qg_generation import active_prompt_key


def _facts() -> ConfirmedFacts:
    return ConfirmedFacts(
        assessment_id='00000000-0000-0000-0000-000000000001',
        objective_text='Assess weekday lunch demand.',
        uncertainty_id='U1',
        uncertainty_version='1',
        uncertainty_text='How many lunch customers visit on weekdays?',
        bcb_version='BCB-1',
        context_hash='0' * 64,
        m2_answer_revision_ids=['r1'],
        source_refs=['source-1'],
    )


def test_active_adaptive_prompt_version_binds_to_qg_explanation_input():
    prompt = PROMPTS[active_prompt_key()]
    assert len(prompt.version) > 64, prompt.version
    payload = QGExplanationInput(
        candidate_id='00000000-0000-0000-0000-000000000002',
        assessment_id='00000000-0000-0000-0000-000000000001',
        output_sha256='0' * 64,
        response_format='SINGLE_CHOICE',
        decision='DRAFT',
        execution_mode='LIVE_PROVIDER_EXECUTION',
        prompt_version=prompt.version,
        prompt_sha256=prompt.fingerprint,
        context_packet_hash='0' * 64,
        candidate={'question': 'How often do you buy lunch nearby?'},
        confirmed_facts=_facts(),
    )
    assert payload.prompt_version == prompt.version
    assert payload.fingerprint


def test_oversized_prompt_versions_are_still_refused():
    try:
        QGExplanationInput.model_fields['prompt_version']
    except AttributeError:  # pragma: no cover - pydantic v1 compatibility guard
        return
    field = QGExplanationInput.model_fields['prompt_version']
    assert field.metadata[-1].max_length == 256
