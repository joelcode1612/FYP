"""Read the answer history an applicability decision needs.

:mod:`objective_applicability` decides; this module fetches. The split is
deliberate: the decision has to be reproducible from a stored row without a
database, and the query has to be replaceable without re-deriving the rule.

What "changed" means here
-------------------------
An objective records, per declaration, the exact answer row it was generated
from (``source_refs[].answer_revision_id``). A declaration has moved when the
answer row current at the revision being read is not that row.

That is necessary but **not sufficient**, and the first version of this module
stopped there. A row id changes on every save; a business fact does not. Saving
the same form twice produces a new row with an identical value, and treating
that as a changed declaration would mark every objective resting on it
``AFFECTED`` for a reason that is not about the business at all. So the row
comparison is followed by a value comparison, normalised through ``jsonb`` so key
order cannot masquerade as a change.

A declaration therefore counts as changed only when:

* it has no row at the base revision (answered for the first time), or
* the value at the current revision differs from the value at the base revision.

A re-save with an identical value is not a changed business fact.

Withdrawal
----------
There is no ``withdrawn_at`` column in ``m2_answer_revisions``. The recorded
states are ``ANSWERED`` and ``NOT_PROVIDED``, and ``NOT_PROVIDED`` is what the
form writes when the entrepreneur clears a declaration. So a dependency is
withdrawn when the newest answer for it is not ``ANSWERED`` *and* that newest
answer is not the one the objective was generated from -- the second clause
matters, because an objective generated from an already-empty declaration is not
retroactively voided by it.

Fail-closed posture
-------------------
Any failure to read returns :func:`objective_applicability.unavailable` for every
row, never ``STILL_APPLICABLE``. An unreadable history is not evidence that the
scope still holds, and the caller's capacity arithmetic must not treat it as
such.
"""
from __future__ import annotations

from typing import Iterable, Mapping
from uuid import UUID

from sqlalchemy import text

from sitewise.project1 import objective_applicability as applicability

#: Contract identity for the *reader*. Distinct from the decision contract so a
#: stored result can be traced to the query that fed it.
CONTRACT = 'bdj-objective-applicability-reader/1'

#: Answer state that means the declaration still answers. Anything else is
#: treated as the declaration having been cleared.
_ANSWERS = 'ANSWERED'

_NEWEST_SQL = text("""
    SELECT DISTINCT ON (r.item_version_id)
           r.item_version_id::text AS item_version_id,
           iv.item_key             AS item_key,
           r.id::text              AS answer_revision_id,
           r.answer_state          AS answer_state,
           r.value_json::jsonb::text AS answer_value
      FROM public.m2_answer_revisions r
      JOIN public.m2_item_versions iv ON iv.id = r.item_version_id
     WHERE r.assessment_id = :assessment
       AND r.assessment_revision <= :revision
       AND r.item_version_id::text = ANY(:items)
     ORDER BY r.item_version_id, r.assessment_revision DESC, r.created_at DESC
""")

_VALUES_SQL = text("""
    SELECT r.id::text AS answer_revision_id,
           r.value_json::jsonb::text AS answer_value,
           r.answer_state AS answer_state
      FROM public.m2_answer_revisions r
     WHERE r.id::text = ANY(:ids)
""")

_CHANGED_SQL = text("""
    SELECT cur.item_version_id::text AS item_version_id,
           iv.item_key               AS item_key,
           cur.id::text              AS current_id,
           base.id::text             AS base_id,
           cur.value_json::jsonb::text  AS current_value,
           base.value_json::jsonb::text AS base_value
      FROM public.m2_answer_revisions cur
      JOIN public.m2_item_versions iv ON iv.id = cur.item_version_id
      LEFT JOIN public.m2_answer_revisions base
             ON base.assessment_id = cur.assessment_id
            AND base.item_version_id = cur.item_version_id
            AND base.assessment_revision = :base_revision
     WHERE cur.assessment_id = :assessment
       AND cur.assessment_revision = :revision
""")


def _refs(row: Mapping) -> list[dict]:
    refs = row.get('source_refs') or []
    if isinstance(refs, str):
        # ``read_for_assessment`` already parses this, but the adapter is not the
        # only caller and a raw driver row carries text.
        import json
        try:
            refs = json.loads(refs)
        except ValueError:
            return []
    return [ref for ref in refs if isinstance(ref, Mapping)]


def _referenced_items(rows: Iterable[Mapping]) -> list[str]:
    items: list[str] = []
    for row in rows:
        for ref in _refs(row):
            item = ref.get('item_version_id')
            if item and str(item) not in items:
                items.append(str(item))
    return items


def _newest_answers(session, *, assessment_id, revision, items: list[str]) -> dict:
    """Newest answer row per declaration, at or before ``revision``."""
    if not items:
        return {}
    result = session.execute(_NEWEST_SQL, {
        'assessment': str(assessment_id),
        'revision': int(revision),
        'items': items,
    }).mappings().all()
    return {row['item_version_id']: dict(row) for row in result}


def _recorded_values(session, rows: Iterable[Mapping]) -> dict:
    """The value each recorded answer row held, keyed by answer row id.

    Needed because "the row moved" and "the business fact changed" are different
    statements. The objective stores only the row id it was generated from, so
    deciding whether the declaration still says the same thing requires reading
    the recorded row's own value.
    """
    ids: list[str] = []
    for row in rows:
        for ref in _refs(row):
            recorded = ref.get('answer_revision_id')
            if recorded and str(recorded) not in ids:
                ids.append(str(recorded))
    if not ids:
        return {}
    result = session.execute(_VALUES_SQL, {'ids': ids}).mappings().all()
    return {row['answer_revision_id']: dict(row) for row in result}


def _changed_between(session, *, assessment_id, base_revision,
                     revision) -> list[dict]:
    """Declarations whose *value* differs from the base revision.

    Three cases, and only two of them are a changed business fact:

    * no row at the base revision -- the declaration is answered for the first
      time here, so the value is new: changed;
    * a row at the base revision with a different value: changed;
    * a row at the base revision with the **same** value under a new row id: a
      re-save that changed nothing about the business. Reported as unchanged.

    The third case is why this compares ``value_json`` and not row identity. A
    row id changes on every save; a business fact does not.
    """
    if base_revision == revision:
        return []
    rows = session.execute(_CHANGED_SQL, {
        'assessment': str(assessment_id),
        'base_revision': int(base_revision),
        'revision': int(revision),
    }).mappings().all()
    changed = []
    for row in rows:
        if row['base_id'] is None:
            changed.append({'item_version_id': row['item_version_id'],
                            'item_key': row['item_key']})
            continue
        if row['base_value'] is None or row['current_value'] is None:
            # An unreadable value cannot be shown to be unchanged.
            if row['base_value'] != row['current_value']:
                changed.append({'item_version_id': row['item_version_id'],
                                'item_key': row['item_key']})
            continue
        if row['base_value'] != row['current_value']:
            changed.append({'item_version_id': row['item_version_id'],
                            'item_key': row['item_key']})
    return changed


def _dependencies(row: Mapping, newest: Mapping,
                  recorded: Mapping) -> list[applicability.Dependency]:
    deps = []
    for ref in _refs(row):
        item = ref.get('item_version_id')
        if not item:
            continue
        item = str(item)
        recorded_id = ref.get('answer_revision_id')
        recorded_id = str(recorded_id) if recorded_id else None
        current = newest.get(item)
        recorded_row = recorded.get(recorded_id) if recorded_id else None
        superseded = withdrawn = False
        if current is None:
            # The declaration this objective rests on has no answer at all at the
            # revision being read. Nothing was said, so nothing can be checked.
            superseded = True
        elif current['answer_revision_id'] != recorded_id:
            # The row moved. Whether the *business fact* moved is a separate
            # question, and only the values can answer it.
            same_value = (recorded_row is not None
                          and current.get('answer_value') is not None
                          and current.get('answer_value') == recorded_row.get('answer_value'))
            if same_value:
                superseded = withdrawn = False
            elif current['answer_state'] == _ANSWERS:
                superseded = True
            else:
                withdrawn = True
        deps.append(applicability.Dependency(
            item_version_id=item,
            answer_revision_id=recorded_id,
            item_key=ref.get('item_key') or (current or {}).get('item_key'),
            superseded=superseded,
            withdrawn=withdrawn))
    return deps


def evaluate(session, *, assessment_id, revision, rows) -> dict:
    """Per-proposal applicability for ``rows``, plus a summary.

    ``rows`` is the proposal readback already scoped to this assessment
    revision. Each row must carry ``proposal_id``, ``confirmation_revision`` and
    ``source_refs``.
    """
    rows = list(rows or ())
    if not rows:
        return {'contract': CONTRACT, 'available': True,
                'by_proposal': {}, 'changed_items': [],
                'summary': applicability.summarise(())}

    try:
        items = _referenced_items(rows)
        newest = _newest_answers(session, assessment_id=assessment_id,
                                 revision=revision, items=items)
        recorded = _recorded_values(session, rows)
        # Rows can come from more than one confirmation revision -- a page read
        # after a reconfirmation sees the new rows while an older decision is
        # still in the window. Each group is compared against its own base, so
        # one row's generation point cannot be applied to another's.
        bases: dict[int, list[dict]] = {}
        for base in {int(row.get('confirmation_revision') or revision)
                     for row in rows}:
            bases[base] = _changed_between(
                session, assessment_id=assessment_id,
                base_revision=base, revision=revision)
    except Exception:
        unavailable = applicability.unavailable('HISTORY_QUERY_FAILED')
        return {
            'contract': CONTRACT, 'available': False,
            'by_proposal': {str(row['proposal_id']): dict(unavailable)
                            for row in rows},
            'changed_items': [],
            'summary': applicability.summarise(
                [unavailable for _ in rows]),
        }

    by_proposal: dict[str, dict] = {}
    for row in rows:
        base = int(row.get('confirmation_revision') or revision)
        changed = [applicability.ChangedItem(c['item_version_id'],
                                            c['item_key'])
                   for c in bases.get(base, ())]
        by_proposal[str(row['proposal_id'])] = applicability.classify(
            dependencies=_dependencies(row, newest, recorded),
            changed_items=changed)

    all_changed = {}
    for group in bases.values():
        for item in group:
            all_changed[item['item_version_id']] = item

    return {
        'contract': CONTRACT,
        'available': True,
        'by_proposal': by_proposal,
        'changed_items': [all_changed[key] for key in sorted(all_changed)],
        'summary': applicability.summarise(by_proposal.values()),
    }


def counted(rows: Iterable[Mapping], by_proposal: Mapping) -> list[dict]:
    """The rows that still hold approval capacity.

    ``objective_cardinality.approved_count`` counts ``review_state``. This
    narrows that to rows whose applicability has not released them, so the
    capacity the page shows and the capacity the decision route enforces are the
    same number even after the source has moved.

    A row with no applicability entry is kept. Dropping it would free a slot on
    the strength of a missing answer, which is the failure mode the whole module
    exists to avoid.
    """
    kept = []
    for row in rows or ():
        result = (by_proposal or {}).get(str(row.get('proposal_id')))
        if result is None or result.get('reserves_capacity'):
            kept.append(row)
    return kept


__all__ = ['CONTRACT', 'counted', 'evaluate']
