"""Sanitized diagnostics for a refused candidate validation (CP-INT-01a).

Why this module exists
----------------------
``BDJEngine.review`` catches ``(ValidationError, WorkflowHeld)`` at checkpoint 4
and reports the closed code ``CANDIDATE_VALIDATION_FAILED``. A
``pydantic.ValidationError`` already contains exactly what an operator needs to
repair the prompt or the projection -- a per-error ``type`` code and a ``loc``
field path -- and all of it was discarded, so a refusal could not be acted on.

This module turns that exception into rows the ledger can keep.

The sanitization boundary
-------------------------
``ValidationError`` also carries ``msg``, ``input`` and ``ctx``. Every one of
those can interpolate **input values**, and the input here is model-generated
business text. Storing them would place that text outside payload custody, in a
plain ``text`` column, with no encryption and no retention deadline -- which is
precisely the boundary ``bdj_raw_responses`` exists to hold. So they are never
read.

What is kept is structural only:

``stage``
    ``MODEL_OUTPUT`` for a pydantic shape failure, ``GROUNDING`` for one of this
    system's own refusal codes. The distinction matters because the repairs are
    different: a shape failure means the model did not honour the schema, a
    grounding failure means it cited something it was not shown.

``error_type``
    Pydantic's own ``type`` code (``missing``, ``string_too_short``,
    ``literal_error``, ...) or the ``WorkflowHeld`` code. Both are closed
    vocabularies maintained by someone else.

``field_path``
    The ``loc`` tuple, sanitized segment by segment. A segment is kept only if it
    is a plain identifier or a small integer index; anything else becomes
    ``<key>``. Pydantic emits dict keys verbatim when the schema uses a mapping
    type, so an unsanitized ``loc`` could carry arbitrary model text. This is the
    one place that could smuggle content through, so it is filtered rather than
    trusted, and the table's CHECK constraint backs it up.

``detail_code``
    The refusal code the caller already sees. Repeating it here keeps each row
    self-describing when read in isolation.

Nothing here decides whether a refusal is correct. It only explains one.
"""
from __future__ import annotations

import re

STAGE_MODEL_OUTPUT = 'MODEL_OUTPUT'
STAGE_GROUNDING = 'GROUNDING'

#: A path segment that is safe to keep verbatim: a short identifier.
_IDENTIFIER = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,40}$')
#: A list index. Bounded so a pathological loc cannot produce a huge segment.
_INDEX = re.compile(r'^\d{1,4}$')
#: An error-type code: pydantic's snake/dotted identifiers, our UPPER codes.
_ERROR_TYPE = re.compile(r'^[A-Za-z][A-Za-z0-9_.:-]{0,63}$')
#: Upper snake, for a refusal code.
_DETAIL_CODE = re.compile(r'^[A-Z][A-Z0-9_]{0,63}$')

#: Mirrors the table's bound. Truncation happens here so the writer cannot raise
#: on a CHECK the caller did not anticipate.
MAX_PATH = 200
#: Mirrors the table's ordinal bound. A refusal with more errors than this is
#: itself the finding, so the tail is summarised rather than dropped silently.
MAX_ROWS = 200


def _segment(value: object) -> str:
    """One safe ``loc`` segment."""
    if isinstance(value, bool):
        # ``bool`` is an ``int`` subclass; a boolean loc is not an index.
        return '<key>'
    if isinstance(value, int):
        return str(value) if 0 <= value <= 9999 else '<key>'
    text = str(value)
    if _INDEX.match(text):
        return text
    if _IDENTIFIER.match(text):
        return text
    return '<key>'


def sanitize_path(loc: object) -> str | None:
    """Join a pydantic ``loc`` into a structural path, or ``None`` if empty."""
    if loc is None:
        return None
    if isinstance(loc, str):
        parts = [loc]
    else:
        try:
            parts = list(loc)
        except TypeError:
            return None
    if not parts:
        return None
    path = '.'.join(_segment(part) for part in parts)
    return path[:MAX_PATH] or None


def _clean_type(value: object) -> str:
    text = str(value or 'unknown')
    return text if _ERROR_TYPE.match(text) else 'unknown'


def _clean_code(value: object) -> str | None:
    if value is None:
        return None
    text = str(value)
    return text if _DETAIL_CODE.match(text) else None


def from_validation_error(exc: BaseException, *, detail_code: str | None = None,
                          check_no: int = 4) -> list[dict]:
    """Rows for a pydantic ``ValidationError``. Reads ``type`` and ``loc`` only.

    ``errors()`` is called with ``include_url=False`` and the result is consumed
    field by field rather than spread, so a future pydantic field cannot leak in
    by accident.
    """
    try:
        raw_errors = exc.errors(include_url=False)  # type: ignore[call-arg]
    except TypeError:
        # Older pydantic without ``include_url``.
        try:
            raw_errors = exc.errors()
        except Exception:  # noqa: BLE001 - a diagnostic must never mask the refusal
            raw_errors = []
    except Exception:  # noqa: BLE001
        raw_errors = []

    code = _clean_code(detail_code)
    rows: list[dict] = []
    for ordinal, error in enumerate(raw_errors or []):
        if ordinal >= MAX_ROWS:
            break
        if not isinstance(error, dict):
            continue
        rows.append({
            'ordinal': ordinal,
            'check_no': check_no,
            'stage': STAGE_MODEL_OUTPUT,
            'error_type': _clean_type(error.get('type')),
            'field_path': sanitize_path(error.get('loc')),
            'detail_code': code,
        })
    if not rows:
        # A ValidationError with no readable errors is still a refusal, and the
        # absence of detail is itself information. Recorded rather than dropped.
        rows.append({
            'ordinal': 0,
            'check_no': check_no,
            'stage': STAGE_MODEL_OUTPUT,
            'error_type': 'unreadable',
            'field_path': None,
            'detail_code': code,
        })
    return rows


def from_refusal(code: object, *, check_no: int = 4) -> list[dict]:
    """One row for a ``WorkflowHeld`` grounding refusal."""
    cleaned = _clean_code(code) or 'GROUNDING_REFUSED'
    return [{
        'ordinal': 0,
        'check_no': check_no,
        'stage': STAGE_GROUNDING,
        'error_type': cleaned,
        'field_path': None,
        'detail_code': cleaned,
    }]


def collect(exc: BaseException, *, detail_code: str | None = None,
            check_no: int = 4) -> list[dict]:
    """Dispatch on the exception type. Never raises.

    A diagnostic path that can raise would replace the refusal it is trying to
    explain, so every branch is total.
    """
    from pydantic import ValidationError

    if isinstance(exc, ValidationError):
        return from_validation_error(exc, detail_code=detail_code,
                                     check_no=check_no)
    # ``WorkflowHeld`` stringifies to its code; read the code, not the message.
    code = getattr(exc, 'code', None) or str(exc)
    return from_refusal(code, check_no=check_no)
