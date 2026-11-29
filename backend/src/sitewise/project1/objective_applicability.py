"""Whether an approved additional objective still applies to the current source.

Why this module exists
----------------------
The read path used to decide this with whole-packet equality::

    row['source_fingerprint'] == packet['source_fingerprint']

``source_fingerprint`` is a hash over the entire confirmed business context, so a
change to *any* declaration changed it and every objective approved under the old
fingerprint vanished from scope at once. On this assessment that is exactly what
happened: the trading area moved from Johor to W.P. Kuala Lumpur and all three
approved objectives disappeared, without any of them being evaluated. That is
blanket exclusion, not applicability.

This module replaces that with a per-objective decision.

The four outcomes
-----------------
``STILL_APPLICABLE``
    Every declaration the objective was generated from still holds its approved
    value, and no other declaration changed in a way this module cannot rule out.

``AFFECTED``
    A declaration the objective explicitly rests on has a newer answer. The
    objective is not wrong, but it was written against a superseded value and a
    human must look at it.

``NO_LONGER_APPLICABLE``
    A declaration the objective rests on was withdrawn -- the answer no longer
    answers. The objective has no ground left to stand on. This is deliberately
    *not* inferred from a changed value: a new price does not by itself mean the
    objective is void, only that it must be reviewed (``AFFECTED``).

``CANNOT_ESTABLISH``
    The recorded dependencies cannot support a decision: either the objective
    records none at all, or a declaration changed that the objective does not
    mention and that this module has no standing to call irrelevant.

Why ``CANNOT_ESTABLISH`` is the default rather than ``STILL_APPLICABLE``
----------------------------------------------------------------------
A naive reading would be "the objective does not reference the changed item, so
the change cannot affect it". That reading fails open. Concretely: none of the
three revision-24 objectives references ``M2V2-01`` (trading area), yet an
objective about *"nearby shoplot foot traffic across the working day in the area
under consideration"* plainly depends on it. Treating "not mentioned" as
"unaffected" would keep Johor-scoped research active against a Kuala Lumpur
assessment.

So a change that is not covered by the objective's own dependencies is treated as
*unresolved*, not as irrelevant -- unless the caller declares the item as
context-defining for every objective (``context_items``). Declaring that set is a
policy decision, and it is empty by default precisely so that silence fails
closed.

What this module does not do
----------------------------
It does not read a database, a clock or a network. It does not write anything. It
does not change ``review_state`` or any decision row: an original APPROVED
decision stays APPROVED forever, and applicability is a *current* judgement about
the source, reported alongside the decision rather than replacing it.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

#: Contract identity, versioned so a stored or displayed result can be read back
#: against the rule that produced it.
#:
#: ``/2`` renames the capacity field. ``/1`` called it
#: ``reserves_capacity``, which was read -- reasonably -- as "this objective
#: occupies a slot", and that was wrong for a rejected row: a REJECTED objective
#: with ``STILL_APPLICABLE`` reported ``true`` while the approved count was zero.
#: The flag never meant that. It means "this applicability outcome does not
#: release the slot the objective holds". Decision state is a separate axis and is
#: composed by the caller: an objective holds a slot when it is APPROVED **and**
#: its applicability reserves capacity.
CONTRACT = 'bdj-objective-applicability/2'

STILL_APPLICABLE = 'STILL_APPLICABLE'
AFFECTED = 'AFFECTED'
NO_LONGER_APPLICABLE = 'NO_LONGER_APPLICABLE'
CANNOT_ESTABLISH = 'CANNOT_ESTABLISH'

#: Closed vocabulary. A caller that receives anything else is looking at a bug,
#: not at a new state.
OUTCOMES = (STILL_APPLICABLE, AFFECTED, NO_LONGER_APPLICABLE, CANNOT_ESTABLISH)

#: Which outcomes free a slot, and which hold one.
#:
#: This started out inverted, and the error is worth recording. The first version
#: counted only ``STILL_APPLICABLE`` toward the cap, on the reasoning that an
#: ``AFFECTED`` objective is "held for review" and so should not occupy a slot the
#: entrepreneur could otherwise use. That reasoning fails **open**: with three
#: approved-but-affected objectives the count reads zero, the page offers three
#: more approvals, and the assessment ends up with six additional objectives --
#: which is precisely the invariant ``APPROVED_CAP`` exists to prevent.
#:
#: Capacity measures **committed scope**, not *verified* scope. An objective the
#: entrepreneur approved is committed scope until something releases it. The only
#: outcome that releases it is ``NO_LONGER_APPLICABLE`` -- a declaration it stands
#: on was withdrawn, so there is no ground left to stand on. ``AFFECTED`` and
#: ``CANNOT_ESTABLISH`` are unresolved: the objective may well still hold, and a
#: dependency the system cannot read is not evidence that the scope is free.
#:
#: So the default direction of the whole module is the same in both places: an
#: unreadable or unmoved fact holds the slot and holds the objective, and only a
#: positive, recorded withdrawal lets go.
RELEASES_CAPACITY = frozenset({NO_LONGER_APPLICABLE})
CAPACITY_OUTCOMES = frozenset(set(OUTCOMES) - RELEASES_CAPACITY)


@dataclass(frozen=True)
class Dependency:
    """One declaration an objective was generated from.

    ``item_version_id`` identifies the declaration; ``answer_revision_id``
    identifies the exact answer row that was current when the objective was
    generated. ``superseded`` and ``withdrawn`` are computed by the caller from
    the answer history -- this module deliberately does not read it.
    """

    item_version_id: str
    answer_revision_id: str | None = None
    item_key: str | None = None
    superseded: bool = False
    withdrawn: bool = False


@dataclass(frozen=True)
class ChangedItem:
    """A declaration whose answer changed after the objective was generated."""

    item_version_id: str
    item_key: str | None = None


def _ids(items: Iterable[ChangedItem]) -> set[str]:
    return {str(item.item_version_id) for item in items}


def _labels(items: Iterable[ChangedItem]) -> dict[str, str]:
    """Readable label per declaration, preferring the item key over the version id.

    The owner has to see *which* declaration moved, and ``M2V2-01`` is what the
    business description calls it. The version id is the fallback, never the
    preferred label.
    """
    return {str(item.item_version_id): str(item.item_key or item.item_version_id)
            for item in items or ()}


def classify(
    *,
    dependencies: Iterable[Dependency],
    changed_items: Iterable[ChangedItem] = (),
    context_items: Iterable[str] = (),
) -> dict:
    """Decide one objective's current applicability.

    ``context_items`` is the set of declaration ids the caller asserts affect
    *every* objective. It is empty by default: an undeclared change leaves the
    objective ``CANNOT_ESTABLISH`` rather than ``STILL_APPLICABLE``, because
    guessing "irrelevant" is the failure this module exists to prevent.
    """
    deps = list(dependencies or ())
    changed_list = list(changed_items or ())
    changed = _ids(changed_list)
    labels = _labels(changed_list)
    context = {str(item) for item in (context_items or ())}

    if not deps:
        # No recorded dependency is not the same as no dependency. The objective
        # may rest on the whole business description; without references there is
        # nothing to check, so it cannot be established.
        return _answer(CANNOT_ESTABLISH, reason='NO_RECORDED_DEPENDENCIES',
                       dependencies=0, changed=len(changed))

    covered = {str(dep.item_version_id) for dep in deps}

    withdrawn = sorted(
        str(dep.item_key or dep.item_version_id) for dep in deps if dep.withdrawn)
    if withdrawn:
        return _answer(NO_LONGER_APPLICABLE, reason='DEPENDENCY_WITHDRAWN',
                       dependencies=len(deps), changed=len(changed),
                       items=withdrawn)

    superseded = sorted(
        str(dep.item_key or dep.item_version_id) for dep in deps if dep.superseded)
    if superseded:
        return _answer(AFFECTED, reason='DEPENDENCY_SUPERSEDED',
                       dependencies=len(deps), changed=len(changed),
                       items=superseded)

    uncovered = sorted(changed - covered - context)
    if uncovered:
        # A declaration moved and this objective never mentioned it. That is not
        # proof of irrelevance -- it is absence of proof either way.
        return _answer(CANNOT_ESTABLISH, reason='UNCOVERED_CHANGE',
                       dependencies=len(deps), changed=len(changed),
                       items=[labels.get(item, item) for item in uncovered])

    return _answer(STILL_APPLICABLE, reason='DEPENDENCIES_CURRENT',
                   dependencies=len(deps), changed=len(changed))


def _answer(outcome: str, *, reason: str, dependencies: int, changed: int,
            items: Iterable[str] = ()) -> dict:
    return {
        'contract': CONTRACT,
        'outcome': outcome,
        'reason': reason,
        'reserves_capacity': outcome in CAPACITY_OUTCOMES,
        'dependency_count': dependencies,
        'changed_count': changed,
        # Named declarations only, never a free-text explanation: the UI renders
        # these beside the objective so the owner can see what moved.
        'items': list(items),
    }


def unavailable(reason: str = 'SOURCE_UNAVAILABLE') -> dict:
    """The answer to give when the history could not be read at all.

    Separate from :func:`classify` because it is not a judgement about the
    objective -- it is the absence of one. It still resolves to
    ``CANNOT_ESTABLISH``, so a caller that ignores the distinction cannot
    accidentally read it as applicable, and the slot stays held.
    """
    return _answer(CANNOT_ESTABLISH, reason=str(reason), dependencies=0,
                   changed=0)


def summarise(results: Iterable[Mapping]) -> dict:
    """Counts by outcome, for a page that has to state scope in one line."""
    tally = {outcome: 0 for outcome in OUTCOMES}
    for row in results or ():
        outcome = row.get('outcome')
        if outcome in tally:
            tally[outcome] += 1
    tally['contract'] = CONTRACT
    tally['reserves_capacity'] = sum(
        1 for row in (results or ()) if row.get('reserves_capacity'))
    return tally


__all__ = [
    'AFFECTED', 'CANNOT_ESTABLISH', 'CAPACITY_OUTCOMES', 'CONTRACT',
    'ChangedItem', 'Dependency', 'NO_LONGER_APPLICABLE', 'OUTCOMES',
    'RELEASES_CAPACITY', 'STILL_APPLICABLE', 'classify', 'summarise',
    'unavailable',
]
