"""Measurement authority: an approved measurement spec governs the response format.

N-1 closed the loop the wrong way for too long: the benchmark judged prompts
against formats no packet ever requested. This module makes the authority
explicit and one-directional.

An approved ``MeasurementSpec`` (``m2_measurement_specs``, contract
``P1-QG-MEASUREMENT``) already carries ``response_format``. What was missing was
propagation: the QG input packet never said which format the measurement
requires, so the model chose freely and was then scored against an expectation
it had never received.

Rules, in priority order:

1. **Requirement present** (an approved measurement spec resolved for the
   objective): its format is authoritative. A DRAFT whose measurement uses a
   different format is withheld with ``QG_REQUESTED_FORMAT_VIOLATED``. An
   unsupported format name is rejected **before dispatch** with
   ``QG_REQUESTED_FORMAT_UNSUPPORTED``. An ABSTAIN carries no measurement, so
   the requirement does not apply to it.
2. **Requirement absent**: QG chooses. Its choice is a *recommendation* —
   documented by the justification the contract already requires — never an
   approved measurement requirement. The packet records
   ``requested_format_authoritative: False`` so no downstream reader can mistake
   the two.

Nothing here writes a row, creates a table, or changes an existing packet's
shape: the requirement block is an **optional** packet key. A packet without it
is byte-identical to the pre-authority packets, so every historical fingerprint
and stored record stays interpretable, and absent fields never silently
invalidate old records.
"""
from __future__ import annotations

from sitewise.project1.contracts import WorkflowHeld

#: Version of the requirement block itself. A behavioural change to what the
#: block means is a new version; adding optional keys is not.
REQUIREMENTS_CONTRACT = 'P1-QG-MEASUREMENT-REQ-1.0'

#: The five formats the measurement DDL and the candidate CHECK both admit.
#: Source of truth is the migration's CHECK constraint; this frozenset must
#: match it exactly.
SUPPORTED_FORMATS = frozenset({
    'SINGLE_CHOICE', 'BINARY_CHOICE', 'MULTIPLE_CHOICE',
    'ORDERED_SCALE', 'NUMERIC_RANGE_OPTIONS',
})

#: The packet key carrying the requirement block, and the field-authority flag
#: that keeps a recommendation from being mistaken for a requirement.
REQUIREMENTS_FIELD = 'measurement_requirements'
FORMAT_AUTHORITY_FIELD = 'requested_format_authoritative'

UNSUPPORTED = 'QG_REQUESTED_FORMAT_UNSUPPORTED'
VIOLATED = 'QG_REQUESTED_FORMAT_VIOLATED'


def measurement_requirements(spec, *, narrowing_permitted: bool = False) -> dict:
    """Build the governed requirement block from an approved measurement spec.

    ``spec`` is a ``MeasurementSpec`` or any mapping with the same keys. Pure:
    nothing is read, nothing is written, and nothing here grants approval —
    the caller must already have resolved a spec whose ``approval_state`` is
    scientifically approved (``qg_policy_resolver`` enforces that gate).
    """
    fmt = str((spec.get('response_format') if isinstance(spec, dict)
               else spec.response_format) or '').strip()
    get = (lambda k: spec.get(k)) if isinstance(spec, dict) else \
        (lambda k: getattr(spec, k, None))
    requirements = {
        'requirements_contract': REQUIREMENTS_CONTRACT,
        'requested_format': fmt,
        'approved_construct': str(get('construct') or '').strip(),
        'approved_population': str(get('population') or '').strip(),
        'measurement_id': str(get('measurement_id') or ''),
        'measurement_version': str(get('measurement_version') or ''),
        'content_digest': str(get('content_digest') or ''),
        # Narrowing is an owner decision (CP-QG-03 Case B), never a model one.
        'construct_narrowing_permitted': bool(narrowing_permitted),
    }
    # Reject before dispatch: an unsupported name must fail here, at the
    # authority layer, not surface later as a candidate validation code.
    if fmt not in SUPPORTED_FORMATS:
        raise WorkflowHeld(UNSUPPORTED)
    return requirements


def verify_before_dispatch(requirements: dict | None) -> None:
    """Pre-dispatch gate. Absent requirements are a no-op."""
    if not requirements:
        return
    fmt = requirements.get('requested_format')
    if fmt not in SUPPORTED_FORMATS:
        raise WorkflowHeld(UNSUPPORTED)


def packet_fields(requirements: dict | None) -> dict:
    """The two optional packet fields, or the backward-compatible defaults.

    With ``requirements=None`` the returned dict is empty, so callers spread it
    into the packet and the packet keeps its historical shape (and fingerprint).
    """
    if not requirements:
        return {}
    return {REQUIREMENTS_FIELD: dict(requirements),
            FORMAT_AUTHORITY_FIELD: True}


def enforce_requested_format(candidate, requirements: dict | None) -> None:
    """Post-generation gate for a DRAFT candidate.

    Runs inside ``validate_fixed_candidate`` after the measurement itself has
    passed structural validation, so the comparison is against a parsed, typed
    format value — never against raw text. An abstention is exempt: it carries
    no measurement by contract, and refusing to answer is compliant with any
    format requirement.
    """
    if not requirements:
        return
    fmt = requirements.get('requested_format')
    if fmt not in SUPPORTED_FORMATS:
        raise WorkflowHeld(UNSUPPORTED)
    measurement = getattr(candidate, 'fixed_measurement', None)
    if measurement is None:
        return  # abstention path: handled by the abstention rules
    if measurement.response_format != fmt:
        raise WorkflowHeld(VIOLATED)


__all__ = [
    'FORMAT_AUTHORITY_FIELD', 'REQUIREMENTS_CONTRACT', 'REQUIREMENTS_FIELD',
    'SUPPORTED_FORMATS', 'UNSUPPORTED', 'VIOLATED',
    'enforce_requested_format', 'measurement_requirements', 'packet_fields',
    'verify_before_dispatch',
]
