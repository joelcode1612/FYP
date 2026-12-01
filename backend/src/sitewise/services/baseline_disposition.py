"""The RETAIN/REVISE/EXCLUDE/HOLD decision, as a rule rather than a sentence.

The counts reported for Q01–Q13 (REVISE 5 · HOLD 5 · EXCLUDE 3 · RETAIN 0) are
not constants. They are the result of applying this mapping to each item's own
``status`` and ``disposition`` in the sealed questionnaire contract. Encoding it
means the number can be recomputed by anyone, and a change in the source shows
up as a changed tally instead of a stale paragraph in a report.

The mapping is deliberately mechanical:

* ``RESEARCH_ONLY`` — the item is not a measurement instrument; it is excluded.
* ``RESTORED_FROM_ORIGINAL_*`` — a separate construct by decree; excluded from
  this objective's measurement.
* ``NON_EQUIVALENT_REPLACEMENT_BLOCKED_SOURCE`` — no construct and no anchor
  exist, so there is nothing to revise *towards*; excluded.
* ``REWRITE_BLOCKED_SOURCE`` — a rewrite is specified but its source is
  unapproved; held until the source exists.
* ``NEW_ITEM`` / ``OPTIONAL_CONTEXT`` — held: no approved bank or only
  contextual value.
* ``REWRITE_*`` / ``NON_EQUIVALENT_*`` — a repair is specified and achievable;
  revise.

``RETAIN`` is never returned: no item in the contract carries an approving
status, so nothing survives as written. If a future release marks an item
approved, this function must gain that branch — and the tally will move, which
is the point.
"""
from __future__ import annotations

from collections import Counter
from typing import Iterable, Mapping

RETAIN = 'RETAIN'
REVISE = 'REVISE'
EXCLUDE = 'EXCLUDE'
HOLD = 'HOLD'

#: Statuses that mean "this item is already authorised as written". None of the
#: 13 currently carries one; the branch exists so an approval cannot be silently
#: mapped to REVISE when it finally happens.
APPROVED_STATUSES = frozenset({
    'APPROVED', 'AUTHORIZED', 'AUTHORISED', 'RELEASED',
})


def classify(status: str | None, disposition: str | None) -> str:
    """One item's class, from the source's own two fields."""
    status = str(status or '').upper()
    disposition = str(disposition or '').upper()

    if status in APPROVED_STATUSES:
        return RETAIN
    if disposition == 'RESEARCH_ONLY':
        return EXCLUDE
    if disposition.startswith('RESTORED_FROM_ORIGINAL'):
        return EXCLUDE
    if disposition.startswith('NON_EQUIVALENT_REPLACEMENT_BLOCKED'):
        return EXCLUDE
    if disposition.startswith('REWRITE_BLOCKED_SOURCE'):
        return HOLD
    if disposition in ('NEW_ITEM', 'OPTIONAL_CONTEXT'):
        return HOLD
    if disposition.startswith('REWRITE') or disposition.startswith('NON_EQUIVALENT'):
        return REVISE
    # An unknown disposition is not promoted to a decision. HOLD says "needs a
    # human", which is true of anything this mapping has not seen before.
    return HOLD


def tally(items: Iterable[Mapping]) -> dict[str, int]:
    """Counts per class, with every class present so a zero is explicit."""
    counts = Counter(classify(i.get('status'), i.get('disposition')) for i in items)
    return {name: counts.get(name, 0) for name in (RETAIN, REVISE, EXCLUDE, HOLD)}


def rows(items: Iterable[Mapping]) -> list[dict]:
    """Per-item basis, for a report that has to show its working."""
    return [{'question_id': i.get('id'), 'status': i.get('status'),
             'disposition': i.get('disposition'),
             'class': classify(i.get('status'), i.get('disposition'))}
            for i in items]
