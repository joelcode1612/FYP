"""Versioned artifact integrity, independent of deployment and approval evidence.

The manifest describes bytes/content only. It cannot authorize an instrument,
provider dispatch, evidence catalogue, participant collection or publication.
Those decisions remain in their existing authenticated database contracts.
"""
from __future__ import annotations

import hashlib
import importlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = Path(__file__).with_name('research_artifacts.json')


class ArtifactIntegrityError(RuntimeError):
    pass


def validate_manifest(manifest_path: Path = MANIFEST, root: Path = ROOT) -> dict:
    """Check every pinned artifact; fail closed on missing or changed content."""
    from sitewise.project1.prompts import PROMPTS

    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('schema_version') != 'sitewise-research-artifacts/1':
        raise ArtifactIntegrityError('RESEARCH_ARTIFACT_MANIFEST_INVALID')
    for name, entry in manifest['artifacts'].items():
        if entry['kind'] == 'file-lf':
            path = (root / entry['path']).resolve()
            if not path.is_relative_to(root.resolve()):
                raise ArtifactIntegrityError('RESEARCH_ARTIFACT_PATH_INVALID')
            try:
                raw = path.read_bytes().replace(b'\r\n', b'\n')
            except OSError:
                raise ArtifactIntegrityError(f'RESEARCH_ARTIFACT_MISSING:{name}') from None
            actual = hashlib.sha256(raw).hexdigest()
        elif entry['kind'] == 'prompt-content':
            prompt = PROMPTS[entry['key']]
            if prompt.version != entry['version']:
                raise ArtifactIntegrityError(f'RESEARCH_ARTIFACT_VERSION_MISMATCH:{name}')
            actual = prompt.fingerprint
        elif entry['kind'] == 'text-constant':
            #: Some adopted prompts are not registry entries: the Adaptive
            #: Routing application instruction is composed at call time as
            #: ``pool_instruction(POOL_PROMPT_VERSION) + FULL_POOL_AMENDMENT``.
            #: The base is pinned as ``ROUTING_DESIGN_POOL``, so pinning the
            #: amendment by content binds the effective instruction without
            #: inventing a registry entry or regenerating a fingerprint.
            actual = _text_constant_digest(entry, name)
        else:
            raise ArtifactIntegrityError('RESEARCH_ARTIFACT_KIND_INVALID')
        if actual != entry['sha256']:
            raise ArtifactIntegrityError(f'RESEARCH_ARTIFACT_FINGERPRINT_MISMATCH:{name}')
    return manifest


def _text_constant_digest(entry: dict, name: str) -> str:
    """SHA-256 of a module-level string constant, normalised to LF.

    Fails closed: a missing module, a missing attribute, or a non-string value
    is an integrity error, never a silent pass. The import is lazy so this
    module keeps working while ``research_artifacts`` is itself being imported.
    """
    module_name = entry.get('module')
    attribute = entry.get('attribute')
    if not isinstance(module_name, str) or not module_name.strip():
        raise ArtifactIntegrityError(f'RESEARCH_ARTIFACT_CONSTANT_INVALID:{name}')
    if not isinstance(attribute, str) or not attribute.strip():
        raise ArtifactIntegrityError(f'RESEARCH_ARTIFACT_CONSTANT_INVALID:{name}')
    try:
        module = importlib.import_module(module_name)
    except ImportError:
        raise ArtifactIntegrityError(
            f'RESEARCH_ARTIFACT_CONSTANT_MODULE_MISSING:{name}') from None
    try:
        value = getattr(module, attribute)
    except AttributeError:
        raise ArtifactIntegrityError(
            f'RESEARCH_ARTIFACT_CONSTANT_MISSING:{name}') from None
    if not isinstance(value, str):
        raise ArtifactIntegrityError(f'RESEARCH_ARTIFACT_CONSTANT_INVALID:{name}')
    return hashlib.sha256(value.replace('\r\n', '\n').encode('utf-8')).hexdigest()


def historical_ruleset_identity(instrument: str) -> dict:
    """Identity comparison for historical readback; grants no execution authority."""
    manifest = validate_manifest()
    family = instrument.split('-')[0]
    entry = manifest['artifacts'].get(f'historical-bdj-{family}')
    if not entry:
        raise ArtifactIntegrityError('HISTORICAL_RULESET_UNVERIFIED')
    return entry
