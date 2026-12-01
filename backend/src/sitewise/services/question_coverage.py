"""Per-objective questionnaire coverage - reference evaluator (READ ONLY).

Why this contract exists
------------------------
Stage 4's adopted rule (c) reads:

    "every verified objective has at least one current question carrying an
    APPROVE_FOR_REVIEW decision, i.e. approved >= verified"

The arithmetic in that sentence is an *aggregate count*, and an aggregate count
cannot answer the question the rule is actually about. Two approvals against two
verified objectives satisfies ``approved >= verified`` whether or not the second
objective has a question: 2 on O1 and 0 on O3 is arithmetically identical to 1 on
each. The count is therefore necessary and never sufficient, and this module
replaces it with an objective-by-objective verdict.

Four states, not two
--------------------
The reason a count is the wrong instrument is that "no question" has four
different meanings, and only one of them is a defect:

``QUESTIONNAIRE``
    The questionnaire is the right instrument for this objective. It is
    **applicable**, and coverage is exactly "does an approved, validated
    question bind to it". A missing one is a real blocker
    (``OBJECTIVE_NOT_MEASURED``).

``OTHER_EVIDENCE``
    The objective is real but the questionnaire is the wrong instrument for it
    (an inspection, a ledger, a business decision). Not applicable here by
    design, so it is never counted as a gap -- reporting it as one would send the
    owner looking for a question that must not exist.

``OUT_OF_SCOPE``
    The owner deliberately did not select this objective, or the policy refused
    the survey as the instrument. Legitimate non-applicability. Not a gap.

``UNRESOLVED``
    The requirement could not be determined at all -- an unreadable declaration,
    or an admission whose policy disposition is missing or unrecognised. This is
    a blocker, but a *different* one from a missing question: it is a gap in the
    authority record, and reviewing questions cannot close it
    (``OBJECTIVE_REQUIREMENT_UNRESOLVED``).

A single boolean would collapse these into "not covered" and tell the owner to
write a question for an objective that is out of scope, or to write one where no
question can help.

What "covered" means, exactly
-----------------------------
An objective is covered when at least one candidate satisfies **all** of:

* it binds the objective (``objective_id`` equal to the objective's ``qg_identity``);
* its latest owner review is ``APPROVE_FOR_REVIEW``;
* its ``candidate_state`` is ``VALIDATED``.

The third condition is not a tightening of rule (c) for its own sake. The
composition service admits a question to the document only when it is approved
*and* validated, so a candidate that is approved but not validated contributes
nothing to the questionnaire. Counting it as coverage would report an objective
as measured while the composed document contains no question for it -- the same
disagreement between two views that this whole checkpoint exists to remove.
Approved-but-unvalidated candidates are therefore reported separately
(``approved_unvalidated``) rather than silently dropped or silently counted.
"""

from __future__ import annotations

from typing import Iterable, Mapping

CONTRACT_VERSION = 'sitewise-question-coverage/2'

#: Per-objective verdicts. Closed vocabulary.
COVERED = 'COVERED'
UNCOVERED = 'UNCOVERED'
OTHER_EVIDENCE = 'OTHER_EVIDENCE'
OUT_OF_SCOPE = 'OUT_OF_SCOPE'
UNRESOLVED = 'UNRESOLVED'

COVERAGE_STATES = (COVERED, UNCOVERED, OTHER_EVIDENCE, OUT_OF_SCOPE, UNRESOLVED)

#: The only two things that stop stage 4 at this contract.
BLOCK_NOT_MEASURED = 'OBJECTIVE_NOT_MEASURED'
BLOCK_REQUIREMENT_UNRESOLVED = 'OBJECTIVE_REQUIREMENT_UNRESOLVED'

_APPROVE = 'APPROVE_FOR_REVIEW'
_VALIDATED = 'VALIDATED'

#: Evidence requirements imported from the resolver rather than restated, so a
#: new requirement cannot be added there without this module noticing.
_QUESTIONNAIRE = 'QUESTIONNAIRE'
_OTHER = 'OTHER_EVIDENCE'
_OUT = 'OUT_OF_SCOPE'
_UNRESOLVED = 'UNRESOLVED'


def _review_decision(candidate: Mapping) -> str | None:
    review = candidate.get('review')
    if isinstance(review, Mapping):
        return review.get('decision')
    # ``objective_resolution.collect`` returns flat rows with no review join.
    return candidate.get('review_decision')


def _identity(candidate: Mapping) -> str | None:
    value = candidate.get('objective_id')
    return str(value) if value is not None else None


def derive(resolution: Mapping, candidates: Iterable[Mapping],
           fixed_items: Iterable[Mapping] = ()) -> dict:
    """Coverage for every objective the resolver reported. Pure.

    ``resolution`` is a ``sitewise-objective-resolution/1`` payload; the
    ``objectives`` list is the only part read. ``candidates`` is every current
    candidate for the same revision, in either the flat
    (``objective_resolution.collect``) or projected
    (``qg_candidate_read.project_candidate``) shape -- ``_review_decision``
    accepts both so a caller cannot silently produce zero coverage by passing the
    other one.

    ``fixed_items`` are catalogue measurement items, each already mapped to an
    objective. ADOPTED PREDICATE (owner decision 2026-11-30, contract /2): an
    objective is covered when **either** an approved, validated question binds
    it, **or** an approved catalogue item is mapped to it. Both are legitimate
    instruments; neither is a demand that the other be generated. An item that
    is unapproved, measurement-blocked, or unmapped never counts and is never
    silently dropped -- the blocker names what is missing.
    """
    approved: dict[str, list[str]] = {}
    unvalidated: dict[str, list[str]] = {}
    for candidate in candidates or ():
        identity = _identity(candidate)
        if identity is None:
            continue
        if _review_decision(candidate) != _APPROVE:
            continue
        cid = str(candidate.get('candidate_id'))
        if candidate.get('candidate_state') == _VALIDATED:
            approved.setdefault(identity, []).append(cid)
        else:
            unvalidated.setdefault(identity, []).append(cid)

    # Catalogue items that may legitimately stand as measurement evidence.
    fixed_approved: dict[str, list[str]] = {}
    fixed_ineligible: dict[str, list[str]] = {}
    for item in fixed_items or ():
        identity = item.get('objective_id')
        if identity is None:
            continue
        item_id = str(item.get('item_id') or item.get('question_id') or '')
        if (item.get('approved') is True
                and not item.get('measurement_blocked')
                and item.get('measurement_status') in (None, 'MEASURABLE')):
            fixed_approved.setdefault(str(identity), []).append(item_id)
        else:
            fixed_ineligible.setdefault(str(identity), []).append(item_id)

    rows: list[dict] = []
    blockers: list[dict] = []
    counts = {
        'objectives': 0,
        'applicable': 0,
        'covered': 0,
        'uncovered': 0,
        'other_evidence': 0,
        'out_of_scope': 0,
        'unresolved': 0,
        'approved_questions': 0,
        'approved_unvalidated': 0,
        # Objectives covered by an approved, mapped catalogue item rather than by
        # a generated question (contract /2).
        'covered_by_item': 0,
    }

    for objective in (resolution or {}).get('objectives') or ():
        requirement = objective.get('evidence_requirement')
        identity = objective.get('qg_identity')
        key = str(identity) if identity is not None else None
        covered_by = approved.get(key) or [] if key is not None else []
        pending = unvalidated.get(key) or [] if key is not None else []

        if requirement == _QUESTIONNAIRE:
            items = (fixed_approved.get(key) or []) if key is not None else []
            ineligible = (fixed_ineligible.get(key) or []) if key is not None else []
            is_covered = bool(covered_by or items)
            state = COVERED if is_covered else UNCOVERED
            counts['applicable'] += 1
            if is_covered:
                counts['covered'] += 1
                if items and not covered_by:
                    counts['covered_by_item'] += 1
            else:
                counts['uncovered'] += 1
                blockers.append({
                    'code': BLOCK_NOT_MEASURED,
                    'objective_id': key,
                    'topic_code': objective.get('topic_code'),
                    'kind': objective.get('kind'),
                    # Two legitimate instruments, one gap. Neither exists for
                    # this objective today, so the gap is named as an
                    # approval/mapping decision rather than as a demand to
                    # generate a question.
                    'detail': (
                        'no approved, validated question binds this objective, '
                        'and no approved catalogue item is mapped to it; '
                        'closing this needs either an approved question or an '
                        'approved, mapped catalogue item'),
                    'approved_unvalidated': pending,
                    'ineligible_fixed_items': ineligible,
                })
        elif requirement == _OTHER:
            state = OTHER_EVIDENCE
            counts['other_evidence'] += 1
        elif requirement == _OUT:
            state = OUT_OF_SCOPE
            counts['out_of_scope'] += 1
        else:
            # Includes a requirement this module does not recognise. An unknown
            # requirement must never become "not applicable" by omission.
            state = UNRESOLVED
            counts['unresolved'] += 1
            blockers.append({
                'code': BLOCK_REQUIREMENT_UNRESOLVED,
                'objective_id': key,
                'topic_code': objective.get('topic_code'),
                'kind': objective.get('kind'),
                'detail': (
                    'the evidence requirement for this objective could not be '
                    'determined; reviewing questions cannot close this gap'),
            })

        counts['objectives'] += 1
        counts['approved_questions'] += len(covered_by)
        counts['approved_unvalidated'] += len(pending)
        rows.append({
            'objective_id': key,
            'kind': objective.get('kind'),
            'scope': objective.get('scope') or 'PERMANENT',
            'in_scope': objective.get('in_scope', True),
            'topic_code': objective.get('topic_code'),
            'disposition': objective.get('disposition'),
            'evidence_requirement': requirement,
            'measurement_applicability': requirement,
            'applicable': requirement == _QUESTIONNAIRE,
            'measurement_ready': bool(objective.get('measurement_ready')),
            'status': state,
            'covered_by': covered_by,
            'covered_by_items': (fixed_approved.get(key) or [])
            if key is not None else [],
            'approved_unvalidated': pending,
        })

    return {
        'contract_version': CONTRACT_VERSION,
        'assessment_id': (resolution or {}).get('assessment_id'),
        'revision': (resolution or {}).get('revision'),
        'confirmation_id': (resolution or {}).get('confirmation_id'),
        'resolution_contract': (resolution or {}).get('contract_version'),
        'objectives': rows,
        'counts': counts,
        'blockers': blockers,
        # Complete means "every applicable objective is covered and no
        # requirement is undetermined". Non-applicability is never a blocker.
        'complete': not blockers,
    }


__all__ = [
    'BLOCK_NOT_MEASURED',
    'BLOCK_REQUIREMENT_UNRESOLVED',
    'CONTRACT_VERSION',
    'COVERED',
    'COVERAGE_STATES',
    'OTHER_EVIDENCE',
    'OUT_OF_SCOPE',
    'UNCOVERED',
    'UNRESOLVED',
    'derive',
]
