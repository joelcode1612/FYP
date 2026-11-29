"""Whether a generated objective is one the assessment already holds.

Why this exists
---------------
``validate_objective_proposal`` refuses a response that repeats *itself*
(``BDJ_OBJECTIVE_DUPLICATE_RECOMMENDATION``). That protects one pass from
padding its output. It says nothing about the pass after it, and with more than
one generation pass now permitted per confirmation, the gap matters:

    "Preserve duplicate detection against previously approved, pending and
     rejected objectives."
    "Do not repeatedly propose an unchanged rejected objective without
     legitimate reconsideration."
                                            -- owner instruction, 2026-11-28

All three states block. They block for different reasons, which is why the
refusal carries the state rather than a generic "duplicate":

* ``APPROVED`` -- the objective is the committed research scope. A second copy
  would let one direction occupy two slots of a three-slot budget.
* ``CANDIDATE`` -- the owner is already deciding on it. A second copy would ask
  them to decide the same question twice, with no way to tell the copies apart.
* ``REJECTED`` -- re-proposing it unchanged is a re-ask, not a new idea. The
  owner said no; repeating the same sentence does not make it a different
  question.

What counts as "legitimate reconsideration"
-------------------------------------------
A changed confirmation. Existing rows are only compared when they are *current*
for the source being read -- the route filters on source fingerprint, context id
and context packet hash before calling :func:`find`. So editing the Business
Description starts a new capacity window in which the earlier objective is not
current, is not compared, and may legitimately be proposed again against the new
source. That is the reconsideration: new evidence, not a repeated request.

What this deliberately does not do
----------------------------------
It does not compare ``source_refs``, ``problem`` or ``reason``. Two objectives
citing the same declaration are not the same objective -- one uncertainty can
support several distinct research directions -- and treating a shared citation as
identity would suppress a genuine second question. Identity is the objective
sentence, normalised by :func:`signature`.

It also does not try to detect a *paraphrase*. A model that restates a rejected
objective in different words passes this check. Catching that reliably needs
semantic comparison, which is a different mechanism with a different failure
mode; the prompt constraint (the pass is shown the objectives already on record)
is what reduces it, and it is stated as a constraint rather than pretended to be
an enforcement.
"""
from __future__ import annotations

#: Contract identity, so a stored or logged report can name its own rule set.
CONTRACT = 'bdj-objective-duplicates/1'

#: The states whose rows a new pass may not re-propose.
BLOCKING_STATES = ('APPROVED', 'CANDIDATE', 'REJECTED')

#: Refusal code. Distinct from ``BDJ_OBJECTIVE_DUPLICATE_RECOMMENDATION``, which
#: describes one response repeating itself rather than a pass repeating history.
DUPLICATE = 'BDJ_OBJECTIVE_DUPLICATE_EXISTING'

#: Field name inside the model-facing source packet. Shared with the prompt text
#: by name, so a prompt that reads the field cannot drift from the code that
#: writes it.
MODEL_FIELD = 'existing_objectives'

#: How many existing objectives the packet shows. One pass proposes one, so the
#: model needs only enough to recognise a repeat; sending the whole history would
#: spend tokens on rows that cannot affect a one-item answer. Approved and
#: pending come first because they are the ones a new pass must not shadow.
BRIEF_LIMIT = 12


def brief(rows) -> list[dict]:
    """The bounded, model-facing view of the objectives already on record.

    Only the sentence and the state, because those are the two facts that decide
    whether the next proposal is a repeat: the text is the identity, and the
    state tells the model why it may not be repeated (approved scope, a decision
    in progress, or a decision already made against it).

    Ordered approved, then pending, then rejected, so a truncation at
    :data:`BRIEF_LIMIT` drops the least load-bearing entries rather than
    whichever rows happened to be read last.
    """
    order = {'APPROVED': 0, 'CANDIDATE': 1, 'REJECTED': 2}
    kept = []
    for row in (rows or ()):
        state = (row or {}).get('review_state')
        state = state.strip().upper() if isinstance(state, str) else ''
        if state not in BLOCKING_STATES:
            continue
        text = row.get('research_objective')
        if not isinstance(text, str) or not text.strip():
            continue
        kept.append({'research_objective': text, 'review_state': state})
    kept.sort(key=lambda entry: order[entry['review_state']])
    return kept[:BRIEF_LIMIT]


def signature(text) -> str:
    """The identity of an objective for duplicate purposes.

    Case, leading and trailing whitespace, internal runs of whitespace and a
    single trailing full stop are removed; nothing else is. Punctuation inside
    the sentence is kept, because "would buy coffee" and "would buy coffee, not
    tea" are different objectives, and a looser rule would suppress a genuine
    refinement as though it were a repeat.

    Returns ``''`` for anything that is not a string. An empty signature never
    matches, because an unreadable objective is not evidence of a duplicate.
    """
    if not isinstance(text, str):
        return ''
    flat = ' '.join(text.casefold().split())
    if flat.endswith('.'):
        flat = flat[:-1].rstrip()
    return flat


def index_existing(rows) -> dict[str, dict]:
    """Map signature -> the row that already holds that objective.

    Only :data:`BLOCKING_STATES` are indexed. Any other state (an unrecognised
    one, or ``None``) is not compared in either direction: guessing would either
    suppress a legitimate new objective or let a repeat through.

    The first row wins when two rows share a signature. That cannot happen
    through this module -- a duplicate is refused before it is written -- but a
    historical row set may already contain one, and the report needs a stable
    answer rather than an arbitrary last-writer.
    """
    index: dict[str, dict] = {}
    for row in (rows or ()):
        state = (row or {}).get('review_state')
        state = state.strip().upper() if isinstance(state, str) else ''
        if state not in BLOCKING_STATES:
            continue
        key = signature(row.get('research_objective'))
        if not key:
            continue
        index.setdefault(key, {
            'proposal_id': str(row.get('proposal_id') or ''),
            'review_state': state,
        })
    return index


def find(recommendations, rows) -> list[dict]:
    """Every recommendation that repeats an objective already on record.

    Returns one entry per duplicate, in the order the recommendations arrived::

        {'index': 0, 'existing_proposal_id': '…', 'review_state': 'REJECTED'}

    ``index`` is the position in ``recommendations``, so the caller can drop
    exactly those items and persist the rest. Returning the index rather than the
    recommendation keeps this module free of the pydantic type, which is what lets
    it be used on a raw model response as well as a bound proposal.
    """
    index = index_existing(rows)
    if not index:
        return []
    found = []
    for position, rec in enumerate(recommendations or ()):
        text = getattr(rec, 'research_objective', None)
        if text is None and isinstance(rec, dict):
            text = rec.get('research_objective')
        key = signature(text)
        if not key:
            continue
        match = index.get(key)
        if match is not None:
            found.append({'index': position, **match})
    return found


__all__ = ['BLOCKING_STATES', 'BRIEF_LIMIT', 'CONTRACT', 'DUPLICATE',
           'MODEL_FIELD', 'brief', 'find', 'index_existing', 'signature']
