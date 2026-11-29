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

import re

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

#: A model's own bookkeeping, appended to the sentence it returns. Production
#: output contains ``(generation pass 4)``; the shorter ``(pass 4)`` is accepted
#: for the same reason. Anchored at the end and restricted to the "pass"
#: vocabulary, so a sentence that legitimately ends in a parenthetical -- for
#: example one naming an area or a cohort -- is still compared in full.
_PROVENANCE_SUFFIX = re.compile(r'\s*\((?:generation\s+)?pass\s+\d+\)\s*$')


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


def brief_history(rows, limit: int = BRIEF_LIMIT) -> list[dict]:
    """The model-facing view of objectives from *earlier* confirmations (E7).

    Same shape as :func:`brief`, plus ``origin_revision`` and ``in_force``, and
<<<<<<< Updated upstream
    deliberately a separate function because the two lists mean different
=======
    deliberately kept a separate function because the two lists mean different
>>>>>>> Stashed changes
    things:

    * ``brief`` is the current confirmation's set. Those rows hold capacity and
      are what the pass may not shadow.
    * ``brief_history`` is earlier confirmations' set. Those rows hold **no**
      capacity here -- a confirmed revision is a rebuild -- so they must never be
      read as approvals in force. They are shown only because a new confirmation
      used to start blind: with nothing on record, a deterministic model
      re-derived the same objective from the same declarations, and five
      near-identical approvals accumulated across revisions 29 to 37.

    ``in_force`` is always ``False`` and is stated rather than implied, so a
<<<<<<< Updated upstream
    reader cannot mistake comparison material for live scope.
=======
    reader (model or human) cannot mistake comparison material for live scope.
>>>>>>> Stashed changes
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
        entry = {'research_objective': text, 'review_state': state,
                 'in_force': False}
        revision = row.get('origin_revision', row.get('confirmation_revision'))
        if isinstance(revision, int) and not isinstance(revision, bool):
            entry['origin_revision'] = revision
        kept.append(entry)
    kept.sort(key=lambda entry: (order[entry['review_state']],
                                 entry.get('origin_revision') or 0))
    return kept[:limit]


def signature(text) -> str:
    """The identity of an objective for duplicate purposes.

    Case, leading and trailing whitespace, internal runs of whitespace, a single
    trailing full stop and one trailing **provenance marker** are removed;
    nothing else is. Punctuation inside the sentence is kept, because "would buy
    coffee" and "would buy coffee, not tea" are different objectives, and a
    looser rule would suppress a genuine refinement as though it were a repeat.

    The provenance marker is the one concession, and it is narrowly stated: a
    model asked for "one additional objective" has been observed to append its
    own bookkeeping to the sentence, e.g.::

        To investigate what the confirmed M2V2-01 declaration leaves unresolved
        for the proposed concept. (generation pass 4)

    Two objectives that differ only in that marker are the same objective. Without
    this rule the guard is defeated by the marker itself: the pass that repeats an
    approved objective looks like a new one, and the repeat consumes a slot of the
    three-slot budget. Only ``(pass N)`` / ``(generation pass N)`` at the very end
    is stripped, so a sentence that genuinely ends in a parenthetical is unaffected.

    Returns ``''`` for anything that is not a string. An empty signature never
    matches, because an unreadable objective is not evidence of a duplicate.
    """
    if not isinstance(text, str):
        return ''
    flat = ' '.join(text.casefold().split())
    without_marker = _PROVENANCE_SUFFIX.sub('', flat)
    # Never let stripping the marker empty a real sentence: an objective that is
    # *only* "(generation pass 4)" is not a duplicate of anything, and returning
    # '' here would make it silently unmatchable in both directions.
    if without_marker.strip():
        flat = without_marker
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

        {'index': 0, 'proposal_id': '…', 'review_state': 'REJECTED'}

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


#: Contract identity for the construct-level rule (DD-201).
CONSTRUCT_CONTRACT = 'bdj-objective-construct-duplicates/1'

#: States the construct rule compares against. Narrower than
#: :data:`BLOCKING_STATES` on purpose -- see the note inside ``find_construct``.
_CONSTRUCT_BLOCKING_STATES = ('APPROVED', 'CANDIDATE')


#: Containment at or above which two objectives that already share a construct
#: key are the same research need rather than two questions about one declaration.
#:
#: Governed constant, not a tuned fudge: the rule below only ever compares
#: objectives that cite the *same* declarations under the *same* problem type, so
#: this threshold only has to separate "reworded" from "genuinely different
#: question". Measured against the pair that motivated DD-201 (containment 0.67)
#: and against same-declaration-different-question pairs (well below 0.4), 0.60
#: separates them without suppressing legitimate refinements, which the brief
#: forbids. It is a floor, not a semantic model: paraphrase detection without an
#: embedding signal cannot be exact, and this rule says so rather than pretending.
CONSTRUCT_SIMILARITY = 0.60

#: Function words removed before comparison, so overlap measures subject matter
#: rather than phrasing. Deliberately short: an aggressive list would make two
#: different questions look alike.
_CONSTRUCT_STOPWORDS = frozenset({
    'a', 'an', 'the', 'and', 'or', 'of', 'to', 'for', 'in', 'on', 'at', 'by',
    'how', 'what', 'which', 'whether', 'that', 'this', 'these', 'those', 'is',
    'are', 'be', 'would', 'could', 'should', 'will', 'may', 'might', 'do',
    'does', 'with', 'from', 'as', 'it', 'its', 'their', 'they', 'them',
    'investigate', 'explore', 'understand', 'determine', 'identify',
    'proposed', 'planned', 'concept',
})

_WORD = re.compile(r"[a-z0-9']+")


def _cited_items(rec) -> tuple[str, ...]:
    """The declaration keys an objective cites, sorted and de-duplicated."""
    refs = getattr(rec, 'source_refs', None)
    if refs is None and isinstance(rec, dict):
        refs = rec.get('source_refs')
    keys = []
    for ref in (refs or ()):
        key = getattr(ref, 'item_key', None)
        if key is None and isinstance(ref, dict):
            key = ref.get('item_key')
        if isinstance(key, str) and key.strip():
            keys.append(key.strip())
    return tuple(sorted(set(keys)))


def _problem_type(rec) -> str:
    value = getattr(rec, 'problem_type', None)
    if value is None and isinstance(rec, dict):
        value = rec.get('problem_type')
    return value if isinstance(value, str) else ''


def construct_key(rec) -> tuple[tuple[str, ...], str]:
    """The governed identity of a research *need*, as opposed to its wording.

    The key is the pair (cited declarations, problem type). Two objectives that
    cite different declarations, or that pursue a different kind of problem, are
    never compared at all -- so sharing an M2 declaration can never, on its own,
    make an objective a duplicate. That is the brief's explicit requirement and
    it is enforced structurally here rather than by a similarity score.
    """
    return (_cited_items(rec), _problem_type(rec))


def _tokens(text) -> frozenset[str]:
    flat = signature(text)
    return frozenset(word for word in _WORD.findall(flat)
                     if word not in _CONSTRUCT_STOPWORDS)


def _similarity(left: frozenset[str], right: frozenset[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def _containment(left: frozenset[str], right: frozenset[str]) -> float:
    """How much of the *smaller* objective is present in the larger one.

    Used for the construct rule instead of Jaccard because a restatement is
    typically shorter than the objective it restates, and Jaccard punishes that
    for its length difference alone. The real pair this rule was built from --
    "how ... study and work routines relate to candidate trading areas" versus
    "which candidate trading areas could serve ..." -- shares six of thirteen
    tokens (Jaccard 0.46, below any safe threshold) but six of nine of the
    shorter one (containment 0.67). Length is not evidence of a different need;
    absent subject matter is.
    """
    if not left or not right:
        return 0.0
    return len(left & right) / min(len(left), len(right))


def find_construct(recommendations, rows, *,
                   threshold: float = CONSTRUCT_SIMILARITY) -> list[dict]:
    """Recommendations that restate a research need already on record.

    :func:`find` compares sentences. This compares *needs*: it only considers an
    existing row when the candidate and the row cite the same declarations under
    the same problem type, and it then requires the wording to overlap at or above
    ``threshold``. Both conditions must hold, which is what keeps the rule narrow
    enough to be safe:

    * same declarations but a different question -> different wording, not matched;
    * different declarations -> never compared, whatever the wording;
    * same declarations and reworded -> matched, which is DD-201.

    Returns the same shape as :func:`find`, plus ``basis``, ``similarity`` and
    ``matched_objective`` so the caller can report *why* it was withheld rather
    than reporting a bare count.
    """
    existing = []
    for row in (rows or ()):
        state = (row or {}).get('review_state')
        state = state.strip().upper() if isinstance(state, str) else ''
        # Deliberately narrower than ``find``: a *rejected* objective is not scope
        # and holds no capacity, so a reworded retry after a rejection is a
        # legitimate second attempt, not a repeat. The exact repeat of a rejected
        # objective is still refused -- by ``find``, on the text -- which is what
        # the prompt's "a rejected objective may only be returned after the source
        # changes" actually means in practice.
        if state not in _CONSTRUCT_BLOCKING_STATES:
            continue
        text = row.get('research_objective')
        if not isinstance(text, str) or not text.strip():
            continue
        existing.append((construct_key(row), _tokens(text),
                         str(row.get('proposal_id') or ''), state, text))
    if not existing:
        return []

    found = []
    for position, rec in enumerate(recommendations or ()):
        key = construct_key(rec)
        # No cited declaration means no construct to compare. The exploratory
        # SUGGESTED shape is exactly that, and it must not be swept up here.
        if not key[0]:
            continue
        text = getattr(rec, 'research_objective', None)
        if text is None and isinstance(rec, dict):
            text = rec.get('research_objective')
        tokens = _tokens(text)
        for existing_key, existing_tokens, proposal_id, state, existing_text in existing:
            if existing_key != key:
                continue
            similarity = _containment(tokens, existing_tokens)
            if similarity >= threshold:
                found.append({
                    'index': position,
                    'proposal_id': proposal_id,
                    'review_state': state,
                    'basis': 'CONSTRUCT',
                    'similarity': round(similarity, 4),
                    'matched_objective': existing_text,
                })
                break
    return found


#: Fixed-objective overlap vocabulary threshold (DD-202). Higher than the
#: construct threshold because the comparison is weaker: a fixed objective is a
#: short construct phrase, not a sentence.
FIXED_OVERLAP_SIMILARITY = 0.5


def fixed_overlap(recommendations, *, threshold: float = FIXED_OVERLAP_SIMILARITY) -> list[dict]:
    """Recommendations that appear to restate one of the six fixed objectives.

    **Advisory, never blocking** -- and that is a deliberate governance choice,
    not an omission. The fixed objectives are broad constructs ("Concept
    Interest", "Price Acceptability"), so an automatic refusal on construct
    vocabulary would suppress the legitimate additional objectives the brief
    requires: "price expectations among students for the latte" is a real,
    distinct need that *extends* O3 rather than repeating it. A guard that
    cannot tell those apart must not refuse; it must say what it saw.

    Before this, the fixed objectives were never compared at all: the route's
    ``existing_rows`` holds only persisted proposals, and the six fixed
    objectives are not proposals. The only protection was prompt text.
    """
    from sitewise.project1.objective_registry import OBJECTIVES

    found = []
    for position, rec in enumerate(recommendations or ()):
        text = getattr(rec, 'research_objective', None)
        if text is None and isinstance(rec, dict):
            text = rec.get('research_objective')
        tokens = _tokens(text)
        if not tokens:
            continue
        for objective in OBJECTIVES:
            construct_tokens = _tokens(f"{objective.name} {objective.construct}")
            similarity = _similarity(tokens, construct_tokens)
            if similarity >= threshold:
                found.append({
                    'index': position,
                    'objective_id': objective.objective_id,
                    'objective_name': objective.name,
                    'basis': 'FIXED_OBJECTIVE',
                    'similarity': round(similarity, 4),
                })
    return found


__all__ = ['BLOCKING_STATES', 'BRIEF_LIMIT', 'CONSTRUCT_CONTRACT',
           'CONSTRUCT_SIMILARITY', 'CONTRACT', 'DUPLICATE',
           'FIXED_OVERLAP_SIMILARITY', 'MODEL_FIELD', 'brief', 'brief_history',
           'construct_key', 'find', 'find_construct', 'fixed_overlap',
           'index_existing', 'signature']
