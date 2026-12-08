"""Compatibility view of the prior QG V7 reliability prompt (rollback).

The prompt itself is defined in ``prompts.py`` so the registry, integrity
manifest, execution services and this experiment helper all resolve the same
object. This module only exports a stable name for tooling and rollbacks.

The original prompt ``QG_FIXED_OPTION_COMPACT`` remains registered unchanged.
To roll back, set ``PROMPT_KEY`` in ``legacy_qg_generation.py`` and
``qg_v7_execution.py`` back to ``BASE_KEY``.
"""
from __future__ import annotations

from sitewise.project1.prompts import (
    RELIABILITY_AMENDMENT, PROMPTS, Prompt,
)

BASE_KEY = 'QG_FIXED_OPTION_COMPACT'
CANDIDATE_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_1'
CANDIDATE_VERSION = 'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1'

CANDIDATE_PROMPT = PROMPTS[CANDIDATE_KEY]

__all__ = [
    'BASE_KEY', 'CANDIDATE_KEY', 'CANDIDATE_PROMPT', 'CANDIDATE_VERSION',
    'RELIABILITY_AMENDMENT', 'PROMPTS', 'Prompt',
]
