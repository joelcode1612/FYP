"""Tooling view of adopted candidate C.

Candidate C is the prior reliability prompt plus only those P05
questionnaire-quality instructions that are compatible with the existing
individual ``CompactFixedOptionCandidate`` contract. After the bounded A/B/C
comparison and production adoption verification it is the active execution
prompt. Prompt B is the immediate rollback and prompt A is historical.
"""
from __future__ import annotations

from sitewise.project1.prompts import (
    P05_COMPATIBLE_QUALITY_AMENDMENT, PROMPTS, Prompt,
)

BASE_KEY = 'QG_FIXED_OPTION_COMPACT'
RELIABILITY_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_1'
CANDIDATE_C_KEY = 'QG_FIXED_OPTION_COMPACT_RELIABILITY_P05_1'
CANDIDATE_C_VERSION = (
    'QG-FIXED-OPTION-4-CAND-COMPACT-BCB-2-RELIABILITY-1-P05-QUALITY-1'
)

CANDIDATE_C_PROMPT = PROMPTS[CANDIDATE_C_KEY]

__all__ = [
    'BASE_KEY', 'RELIABILITY_KEY', 'CANDIDATE_C_KEY', 'CANDIDATE_C_VERSION',
    'CANDIDATE_C_PROMPT', 'P05_COMPATIBLE_QUALITY_AMENDMENT', 'PROMPTS',
    'Prompt',
]
