"""The proposed 2.1 candidate, defined only for the evaluation harness.

Why this file exists
--------------------
V6 asks the model for ``abstention_code``. Production ``FixedOptionCandidate``
forbids extra fields, so a schema built from it does not offer that key, and a
strict-schema provider will not emit it. The first V6 dispatch proved this the
honest way: the model abstained correctly and simply omitted the field, which the
harness scored as a prompt failure. It was a harness failure.

So the harness declares the 2.1 candidate itself. This is the same shape D1 would
add to production, which means a V6 result here measures the prompt against the
*proposed* contract and never against the live one. Every record says so.

Production files are not modified by this module, and nothing in
``sitewise.project1`` imports it.
"""
from __future__ import annotations

from typing import Literal

from sitewise.project1.qg_fixed_options import FixedOptionCandidate

ABSTENTION_CODES = ('QG_OBJECTIVE_NOT_RESEARCH_SUITABLE',
                    'QG_OBJECTIVE_NOT_MEASURABLE')


class FixedOptionCandidateV6(FixedOptionCandidate):
    """``FixedOptionCandidate`` plus the closed abstention reason.

    Optional rather than required, because a DRAFT answer must leave it null and
    a required field with a null allowance is the same thing expressed worse.
    """

    abstention_code: Literal['QG_OBJECTIVE_NOT_RESEARCH_SUITABLE',
                             'QG_OBJECTIVE_NOT_MEASURABLE'] | None = None


__all__ = ['ABSTENTION_CODES', 'FixedOptionCandidateV6']
