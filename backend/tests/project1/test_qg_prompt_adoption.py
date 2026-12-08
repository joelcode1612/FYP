"""Compatibility guards for the adopted QG V7 P05-quality prompt."""
from types import SimpleNamespace

from sitewise.project1.prompts import (
    P05_COMPATIBLE_QUALITY_AMENDMENT, PROMPTS, RELIABILITY_AMENDMENT,
)
from sitewise.project1.research_artifacts import validate_manifest
from sitewise.services import legacy_qg_generation, qg_v7_execution


ORIGINAL_KEY = 'QG_FIXED_OPTION_COMPACT'
PRIOR_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_1'
ADOPTED_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1'


def test_execution_services_use_the_same_adopted_prompt():
    assert legacy_qg_generation.PROMPT_KEY == ADOPTED_KEY
    assert qg_v7_execution.PROMPT_KEY == ADOPTED_KEY
    assert legacy_qg_generation.ROLLBACK_PROMPT_KEY == PRIOR_KEY
    assert qg_v7_execution.ROLLBACK_PROMPT_KEY == PRIOR_KEY
    assert legacy_qg_generation.HISTORICAL_ROLLBACK_PROMPT_KEY == ORIGINAL_KEY
    assert qg_v7_execution.HISTORICAL_ROLLBACK_PROMPT_KEY == ORIGINAL_KEY


def test_original_prompt_is_retained_unchanged_for_rollback():
    original = PROMPTS[ORIGINAL_KEY]
    assert original.version == 'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2'
    assert original.fingerprint == (
        'f423d63676093945564e879a48c2300c7e9bf03c09c6187b3f0a7b4bceeae6c5')


def test_prior_reliability_prompt_is_retained_for_immediate_rollback():
    prior = PROMPTS[PRIOR_KEY]
    assert prior.version == (
        'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1')
    assert prior.fingerprint == (
        'f04e7a07b32a42b13ff7317f7f345db5f97c6ac91f998d45eebb9f9eb8dd98f8')
    assert prior.instruction == (
        PROMPTS[ORIGINAL_KEY].instruction + ' ' + RELIABILITY_AMENDMENT)
    manifest = validate_manifest()
    assert manifest['artifacts'][PRIOR_KEY]['purpose'] == 'historical-rollback'
    assert manifest['artifacts'][PRIOR_KEY]['sha256'] == prior.fingerprint


def test_adopted_prompt_is_registered_and_pinned_in_integrity_manifest():
    adopted = PROMPTS[ADOPTED_KEY]
    assert adopted.version == (
        'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1')
    assert adopted.fingerprint == (
        '5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30')
    manifest = validate_manifest()
    active = manifest['artifacts'][ADOPTED_KEY]
    assert active['purpose'] == 'active-integrity'
    assert active['sha256'] == adopted.fingerprint
    assert active['version'] == adopted.version
    assert manifest['artifacts'][ORIGINAL_KEY]['purpose'] == 'historical-rollback'


def test_adopted_prompt_appends_only_compatible_p05_quality_guidance():
    prior = PROMPTS[PRIOR_KEY].instruction
    adopted = PROMPTS[ADOPTED_KEY].instruction
    assert adopted == prior + ' ' + P05_COMPATIBLE_QUALITY_AMENDMENT
    for preserved in ('HARD LENGTH LIMITS', 'OPTION RULES',
                      'Never relax a measurement, source-bound or abstention rule'):
        assert preserved in adopted
    for incompatible in ('segment_linkage', 'Return six objective rows',
                         'PROPOSED_UNVERIFIED', '{"questions":'):
        assert incompatible not in adopted
    assert 'O01 is stated likelihood, not observed visits' in adopted
    assert 'exact offer terms are required but missing' in adopted
    assert 'never use neutral as a synonym for uncertainty' in adopted


def test_consent_slot_descriptor_binds_adopted_prompt():
    source = SimpleNamespace(
        binding=SimpleNamespace(
            assessment_id='a', confirmation_id='c', revision=1,
            bcb_fingerprint='h'),
        policy=SimpleNamespace(selected_objective_ids=['O01']))
    provenance = {'context_id': 'ctx'}
    authority = {'registry_authority_id': 'reg'}
    call = qg_v7_execution.call_binding(
        source, provenance, authority, 'deepseek-v4.1-flash-1017',
        objective_id='O01', round_index=1, purpose='VALIDATION', ordinal=0)
    # The maintained path binds whatever the governed switch marks active.
    # The default is the verified adaptive-aware prompt; the P05 prompt remains
    # the rollback target when the switch is disabled.
    active = PROMPTS[legacy_qg_generation.active_prompt_key()]
    assert call['prompt_version'] == active.version
    assert call['prompt_sha256'] == active.fingerprint
    assert call['round'] == 1
