"""Canonical research-objective identity at the application boundary.

Why this module exists
----------------------
The Restored V3 objective catalogue is the authority for the six permanent
objectives and spells them ``O01``..``O06``.  Older M2 tables and the legacy
objective registry spell the same objectives ``O1``..``O6``.  Both spellings are
real historical database values: neither is to be rewritten.

This module provides a single, read-only normalisation boundary.  It never
writes to PostgreSQL and never invents an objective.  An unknown identity is a
refusal; a duplicate or conflicting definition is a defect.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, Mapping

from sitewise.project1.objective_registry import REGISTRY_VERSION as LEGACY_REGISTRY_VERSION

CONTRACT = 'sitewise-objective-identity/2'

_CATALOGUE_PATH = (
    Path(__file__).resolve().parents[1]
    / 'modules' / 'decision_engine' / 'domain' / 'restored_v3_objectives.json'
)
_CATALOGUE = json.loads(_CATALOGUE_PATH.read_text(encoding='utf-8'))
SOURCE_SHA256 = str(_CATALOGUE['source_sha256'])
REGISTRY_VERSION = f'{SOURCE_SHA256[:12]}/{LEGACY_REGISTRY_VERSION}'

_PERMANENT = tuple(
    obj for obj in _CATALOGUE['objectives'] if obj.get('scope') == 'Permanent'
)
CANONICAL_IDS: tuple[str, ...] = tuple(str(obj['id']) for obj in _PERMANENT)
ADDITIONAL_IDS: tuple[str, ...] = tuple(str(obj['id']) for obj in _CATALOGUE['objectives']
                                      if str(obj.get('id','')).startswith('AO'))
LEGACY_IDS: tuple[str, ...] = tuple(f'O{i}' for i in range(1, 7))

LEGACY_TO_CANONICAL: dict[str, str] = dict(zip(LEGACY_IDS, CANONICAL_IDS))
CANONICAL_TO_LEGACY: dict[str, str] = {v: k for k, v in LEGACY_TO_CANONICAL.items()}

ADDITIONAL_IDENTITY = re.compile(
    r'^proposal:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')


class ObjectiveIdentityError(ValueError):
    """A supplied identity cannot be resolved without inventing a mapping."""

    def __init__(self, code: str, detail: str = '') -> None:
        self.code = code
        self.detail = detail
        super().__init__(f'{code}: {detail}' if detail else code)


def permanent_definitions() -> dict[str, dict]:
    """A copy of the six authoritative permanent objective definitions."""
    return {str(obj['id']): dict(obj) for obj in _PERMANENT}


def canonical(value: object) -> str:
    """Normalise one permanent objective id; pass a proposal id through."""
    raw = str(value or '').strip()
    if not raw:
        raise ObjectiveIdentityError('UNKNOWN_OBJECTIVE_IDENTITY', 'empty value')
    if raw in CANONICAL_IDS or raw in ADDITIONAL_IDS:
        return raw
    if raw in LEGACY_TO_CANONICAL:
        return LEGACY_TO_CANONICAL[raw]
    if ADDITIONAL_IDENTITY.match(raw):
        return raw
    raise ObjectiveIdentityError('UNKNOWN_OBJECTIVE_IDENTITY', raw)


def catalogue_identity(value: object) -> str:
    """Identity for new questions; a proposal reference is provenance only.

    ``canonical`` still reads historical proposal identities without rewriting
    them. New generation/selection uses the predefined catalogue boundary.
    """
    resolved=canonical(value)
    if resolved not in CANONICAL_IDS and resolved not in ADDITIONAL_IDS:
        raise ObjectiveIdentityError('OBJECTIVE_CATALOGUE_MAPPING_REQUIRED',resolved)
    return resolved


def additional_definitions() -> dict[str, dict]:
    return {str(obj['id']):dict(obj) for obj in _CATALOGUE['objectives']
            if str(obj['id']) in ADDITIONAL_IDS}


def legacy(value: object) -> str | None:
    """The historical spelling used by legacy M2 tables, when one exists."""
    canon = canonical(value)
    return CANONICAL_TO_LEGACY.get(canon)


def canonical_set(values: Iterable[object]) -> frozenset[str]:
    """Normalise a set, refusing two raw ids that collapse to one identity."""
    seen: dict[str, str] = {}
    for value in values:
        raw = str(value or '').strip()
        target = canonical(raw)
        if target in seen and seen[target] != raw:
            raise ObjectiveIdentityError(
                'DUPLICATE_OBJECTIVE_IDENTITY', f'{seen[target]} and {raw}')
        seen[target] = raw
    return frozenset(seen)


def validate_definitions(definitions: Mapping[str, Mapping]) -> bool:
    """Fail closed on duplicate, conflicting or unknown authoritative rows."""
    found = canonical_set(definitions)
    if found != frozenset(CANONICAL_IDS):
        missing = sorted(set(CANONICAL_IDS) - found)
        extra = sorted(found - set(CANONICAL_IDS))
        raise ObjectiveIdentityError(
            'CONFLICTING_OBJECTIVE_CATALOGUE',
            f'missing={missing}, extra={extra}')
    names = [str(definitions[key].get('name') or '').strip() for key in found]
    if len(names) != len(set(names)) or not all(names):
        raise ObjectiveIdentityError('CONFLICTING_OBJECTIVE_CATALOGUE',
                                     'duplicate or empty objective name')
    return True


validate_definitions(permanent_definitions())

__all__ = [
    'ADDITIONAL_IDENTITY', 'ADDITIONAL_IDS', 'CANONICAL_IDS', 'CANONICAL_TO_LEGACY',
    'CONTRACT', 'LEGACY_IDS', 'LEGACY_TO_CANONICAL', 'REGISTRY_VERSION', 'SOURCE_SHA256',
    'ObjectiveIdentityError', 'canonical', 'canonical_set', 'legacy',
    'permanent_definitions', 'additional_definitions', 'catalogue_identity', 'validate_definitions',
]
