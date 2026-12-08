"""F-01 — integrity coverage for the adopted adaptive prompts.

Why these tests exist
---------------------
`research_artifacts.json` pinned the Question Generation *fallback* prompt
(`QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1`) but not the prompt the generator
actually uses by default: `adaptive_qg_enabled` is `True`, so the effective key
is `QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2`. An adopted
prompt that no manifest entry covers can be edited with no integrity alarm.

The Adaptive Routing application instruction has the same shape of gap for a
different reason: it is not a registry entry at all. It is composed at call
time as ``pool_instruction(POOL_PROMPT_VERSION) + FULL_POOL_AMENDMENT``, so the
base was pinned while both amendments were not.

These tests bind the missing content without touching it. They assert the
pinned digests equal the authoritative values computed from the live prompt
objects and module constants — not values regenerated to match a manifest.
"""

from __future__ import annotations

import json

import pytest

from sitewise.project1.research_artifacts import (
    ArtifactIntegrityError,
    validate_manifest,
)

ADAPTIVE_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_ADAPTIVE_AWARE_2'
BASE_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1'
AR_MODULE = 'sitewise.services.adaptive_full_pool_ar'


def _manifest_with(tmp_path, artifacts: dict) -> 'object':
    path = tmp_path / 'manifest.json'
    path.write_text(
        json.dumps({'schema_version': 'sitewise-research-artifacts/1',
                    'artifacts': artifacts}),
        encoding='utf-8',
    )
    return path


def _constant_entry(module: str, attribute: str, sha256: str) -> dict:
    return {'kind': 'text-constant', 'module': module, 'attribute': attribute,
            'version': 'test', 'sha256': sha256, 'purpose': 'active-integrity'}


# --------------------------------------------------------------------------
# The effective QG prompt is pinned, and only append-only guidance was added.
# --------------------------------------------------------------------------

def test_adaptive_aware_prompt_is_pinned_in_integrity_manifest():
    from sitewise.project1.prompts import PROMPTS

    adaptive = PROMPTS[ADAPTIVE_KEY]
    assert adaptive.version == (
        'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1-AA-2')
    assert adaptive.fingerprint == (
        'dafb391446a07dae2b993c466a9843bdca4218ccdd386be9c57008c016122978')

    entry = validate_manifest()['artifacts'][ADAPTIVE_KEY]
    assert entry['kind'] == 'prompt-content'
    assert entry['purpose'] == 'active-integrity'
    assert entry['version'] == adaptive.version
    assert entry['sha256'] == adaptive.fingerprint


def test_adaptive_prompt_only_appends_guidance_and_preserves_the_base():
    """Pinning the adaptive prompt must not have rewritten prompt content.

    The adaptive instruction is the adopted base instruction with an appended
    adaptive-aware measurement section. If this ever stops being a strict
    append, the two prompts have diverged and the fallback is no longer a
    faithful rollback for the adaptive one.
    """
    from sitewise.project1.prompts import PROMPTS

    base = PROMPTS[BASE_KEY]
    adaptive = PROMPTS[ADAPTIVE_KEY]
    assert adaptive.instruction.startswith(base.instruction)
    assert len(adaptive.instruction) > len(base.instruction)
    assert adaptive.role == base.role
    assert adaptive.examples == base.examples


def test_both_qg_prompts_remain_pinned_with_their_own_identity():
    """The fallback keeps its historical pin; the adaptive prompt gains one."""
    manifest = validate_manifest()
    base = manifest['artifacts'][BASE_KEY]
    adaptive = manifest['artifacts'][ADAPTIVE_KEY]
    assert base['sha256'] == (
        '5d3f3fb2e23b807b9a82435d14296ed2e0df4a2bf2e08146b070f442a9a16d30')
    assert base['sha256'] != adaptive['sha256']
    assert base['purpose'] == adaptive['purpose'] == 'active-integrity'


# --------------------------------------------------------------------------
# The Adaptive Routing application instruction is bound by two pins.
# --------------------------------------------------------------------------

def test_ar_application_amendments_are_pinned_by_content():
    import hashlib

    from sitewise.services import adaptive_full_pool_ar as ar

    manifest = validate_manifest()['artifacts']
    for name, attribute, expected in (
        ('AR_APPLICATION_FULL_POOL_AMENDMENT', 'FULL_POOL_AMENDMENT',
         '788671ebc3b7c4356ed7b57dc68d4230daec45154fe5fdf0aee7d482f0bd8630'),
        ('AR_APPLICATION_STRICT_DEPENDENCY_AMENDMENT', 'STRICT_DEPENDENCY_AMENDMENT',
         '8df69320307d456dc2fdd7bef87b54b99d8df1c4150f58a360b9d423c00f3fc0'),
    ):
        entry = manifest[name]
        assert entry['kind'] == 'text-constant'
        assert entry['module'] == AR_MODULE
        assert entry['attribute'] == attribute
        assert entry['purpose'] == 'active-integrity'
        live = hashlib.sha256(
            getattr(ar, attribute).encode('utf-8')).hexdigest()
        assert entry['sha256'] == live == expected


def test_ar_effective_instruction_is_determined_by_two_pinned_inputs():
    """base (pinned) + amendment (pinned) == the instruction actually sent."""
    from sitewise.project1.prompts import PROMPTS
    from sitewise.project1.routing_design_prompt import (
        POOL_PROMPT_VERSION, pool_instruction)
    from sitewise.services import adaptive_full_pool_ar as ar

    manifest = validate_manifest()['artifacts']
    assert manifest['ROUTING_DESIGN_POOL']['version'] == POOL_PROMPT_VERSION

    base = pool_instruction(POOL_PROMPT_VERSION)
    composed = base + ar.FULL_POOL_AMENDMENT
    strict = composed + ar.STRICT_DEPENDENCY_AMENDMENT

    assert composed.startswith(base)
    assert len(composed) > len(base)
    assert strict.startswith(composed)
    assert len(strict) > len(composed)
    # The amendments carry the constraints the application layer relies on.
    assert 'at most four proposals' in ar.FULL_POOL_AMENDMENT
    assert 'declared_dependencies' in ar.STRICT_DEPENDENCY_AMENDMENT


# --------------------------------------------------------------------------
# The new binding fails closed on every malformed entry.
# --------------------------------------------------------------------------

def test_text_constant_tamper_is_rejected(tmp_path):
    path = _manifest_with(tmp_path, {
        'tampered': _constant_entry(AR_MODULE, 'FULL_POOL_AMENDMENT', '0' * 64)})
    with pytest.raises(ArtifactIntegrityError, match='FINGERPRINT_MISMATCH'):
        validate_manifest(path, tmp_path)


def test_text_constant_missing_attribute_is_rejected(tmp_path):
    path = _manifest_with(tmp_path, {
        'gone': _constant_entry(AR_MODULE, 'NOT_A_REAL_ATTRIBUTE', '0' * 64)})
    with pytest.raises(ArtifactIntegrityError, match='CONSTANT_MISSING'):
        validate_manifest(path, tmp_path)


def test_text_constant_non_string_is_rejected(tmp_path):
    """An int constant is not a prompt; treating it as text would be a silent pass."""
    path = _manifest_with(tmp_path, {
        'wrong_type': _constant_entry(AR_MODULE, 'MAX_PROPOSALS', '0' * 64)})
    with pytest.raises(ArtifactIntegrityError, match='CONSTANT_INVALID'):
        validate_manifest(path, tmp_path)


def test_text_constant_missing_module_is_rejected(tmp_path):
    path = _manifest_with(tmp_path, {
        'no_module': _constant_entry(
            'sitewise.services.this_module_does_not_exist', 'X', '0' * 64)})
    with pytest.raises(ArtifactIntegrityError, match='CONSTANT_MODULE_MISSING'):
        validate_manifest(path, tmp_path)


def test_text_constant_requires_module_and_attribute_names(tmp_path):
    path = _manifest_with(tmp_path, {
        'blank': {'kind': 'text-constant', 'module': '', 'attribute': 'X',
                  'version': 'test', 'sha256': '0' * 64,
                  'purpose': 'active-integrity'}})
    with pytest.raises(ArtifactIntegrityError, match='CONSTANT_INVALID'):
        validate_manifest(path, tmp_path)
