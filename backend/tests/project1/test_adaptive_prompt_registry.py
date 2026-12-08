"""Pure registry check for the verified adaptive-aware QG prompt.

No provider call, database session or publication authority is used here. The
assertion protects the exact fingerprint that all accepted two-path and
normalized full-pool AR evidence was generated against.
"""
from sitewise.project1 import adaptive_aware_qg_experiment as experiment
from sitewise.project1.prompts import PROMPTS

PROMPT_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2'
EXPECTED_VERSION = (
    'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2')
EXPECTED_FINGERPRINT = (
    'dafb391446a07dae2b993c466a9843bdca4218ccdd386be9c57008c016122978')


def test_adaptive_prompt_is_registered_with_verified_fingerprint():
    prompt = PROMPTS[PROMPT_KEY]
    assert prompt.version == EXPECTED_VERSION
    assert prompt.fingerprint == EXPECTED_FINGERPRINT


def test_experiment_module_uses_the_registered_prompt_object():
    assert experiment.PROMPT_KEY == PROMPT_KEY
    assert experiment.PROMPT_VERSION == EXPECTED_VERSION
    assert experiment.PROMPT is PROMPTS[PROMPT_KEY]
