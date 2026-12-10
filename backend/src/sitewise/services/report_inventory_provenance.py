"""Provenance of every identity a report may show, and what each may claim.

Why this module exists
----------------------
Two different kinds of identity reach report composition, and each carries a
different authority.  They are kept on two independent axes because they answer
two independent questions — *which objective* and *which question*.

Objective provenance (``objective_provenance``)
-----------------------------------------------
* **PERMANENT_OBJECTIVE** — one of the six fixed research objectives
  (``O01``..``O06``, spelled ``O1``..``O6`` in legacy tables).  Present for every
  assessment; not the owner's to remove.
* **APPROVED_ADDITIONAL_OBJECTIVE** — an admitted objective from the additional
  objective catalogue (``AO01``..``AO07``).  The owner admitted one more research
  objective.
* **PROPOSAL_REFERENCE** — a ``proposal:<uuid>`` identity.  It is provenance for
  a *future* objective, not an objective in its own right; an unadmitted
  proposal is not an objective.
* **UNRESOLVED_OBJECTIVE** — the value cannot be resolved without inventing a
  mapping.

Question provenance (``question_provenance``)
---------------------------------------------
* **RELEASED_QUESTION** — the identity is present in the *published* release
  manifest.  This is the only class a respondent may have been asked.
* **CONFIRMED_QUESTION** — the owner confirmed it into the current revision's
  pool, but it is not in a published release.  A design record: nobody answered
  it.
* **RESEARCH_DESIGN_RECORD** — a Section B design record (an admitted
  objective's candidate with wording but no confirmation).  It may never be
  presented as respondent evidence.

Why a separate module
---------------------
The earlier Section 06 body decided "is this an admitted objective?" with a
``startswith('proposal:')`` string test and reported one "additional questions"
total.  That collapsed a permanent objective, an admitted additional objective
and an unadmitted proposal into a single count, and let a design record read as a
released question.  Two consumers doing that classification twice is how the two
answers drift.  This module classifies each identity **once**, from the record.

What it never does
------------------
* It never invents an objective identity.  ``objective_identity`` remains the
  only authority; this module only names what that authority already decided.
* It never promotes one class to another.  A design record does not become a
  released question because it carries wording.
* It never assumes a fixed number of questions per objective.  The six permanent
  objectives may each carry zero, one or many questions, and one question may
  serve several objectives.
* It never reads the database.  Every function is pure so a test can pin the
  classification without a live store.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from sitewise.project1 import objective_identity

CONTRACT = 'sitewise-report-inventory-provenance/1'

# -- objective provenance ---------------------------------------------------
#: One of the six fixed research objectives. Present for every assessment.
PERMANENT_OBJECTIVE = 'PERMANENT_OBJECTIVE'
#: An admitted objective from the additional objective catalogue (``AO..``).
APPROVED_ADDITIONAL_OBJECTIVE = 'APPROVED_ADDITIONAL_OBJECTIVE'
#: A ``proposal:<uuid>`` identity — provenance for a future objective, not one.
PROPOSAL_REFERENCE = 'PROPOSAL_REFERENCE'
#: The identity cannot be resolved without inventing a mapping.
UNRESOLVED_OBJECTIVE = 'UNRESOLVED_OBJECTIVE'

OBJECTIVE_PROVENANCE = (
    PERMANENT_OBJECTIVE, APPROVED_ADDITIONAL_OBJECTIVE, PROPOSAL_REFERENCE,
    UNRESOLVED_OBJECTIVE,
)

# -- question provenance ----------------------------------------------------
#: Present in the published release manifest. The only class a respondent may
#: have been asked.
RELEASED_QUESTION = 'RELEASED_QUESTION'
#: Confirmed into the current revision but not released. A design record.
CONFIRMED_QUESTION = 'CONFIRMED_QUESTION'
#: A Section B design record that was never confirmed. Never respondent evidence.
RESEARCH_DESIGN_RECORD = 'RESEARCH_DESIGN_RECORD'

QUESTION_PROVENANCE = (
    RELEASED_QUESTION, CONFIRMED_QUESTION, RESEARCH_DESIGN_RECORD,
)

#: The only question provenance that may carry a respondent measurement, and so
#: the only class for which a disclosure gate is even meaningful.
RESPONDENT_EVIDENCE = frozenset({RELEASED_QUESTION})
#: Design-stage provenance. It describes what the owner intends to ask, never
#: what a respondent answered.
DESIGN_ONLY = frozenset({CONFIRMED_QUESTION, RESEARCH_DESIGN_RECORD})


def objective_provenance(objective_id: object) -> str:
    """Classify one objective identity, or report that it cannot be resolved.

    The classification is read from :mod:`sitewise.project1.objective_identity`,
    which is the single read-only boundary over the catalogue.  An unknown
    identity is ``UNRESOLVED_OBJECTIVE`` — it is not guessed and not silently
    treated as permanent.
    """
    raw = str(objective_id or '').strip()
    if not raw:
        return UNRESOLVED_OBJECTIVE
    try:
        canon = objective_identity.canonical(raw)
    except objective_identity.ObjectiveIdentityError:
        return UNRESOLVED_OBJECTIVE
    if canon in objective_identity.CANONICAL_IDS:
        return PERMANENT_OBJECTIVE
    if canon in objective_identity.ADDITIONAL_IDS:
        return APPROVED_ADDITIONAL_OBJECTIVE
    if objective_identity.ADDITIONAL_IDENTITY.match(canon):
        return PROPOSAL_REFERENCE
    return UNRESOLVED_OBJECTIVE


def question_provenance(*, question_id: object,
                        released_ids: Iterable[str] = (),
                        confirmed_ids: Iterable[str] = ()) -> str:
    """Classify one question identity against the two available registries.

    ``released_ids`` are the identities in the published release manifest;
    ``confirmed_ids`` are the identities confirmed into the current revision.
    Release wins: a question that is both confirmed and released is a released
    question, because that is the stronger, fielded authority.  An identity in
    neither registry is a research-design record.
    """
    qid = str(question_id or '').strip()
    released = released_ids if isinstance(released_ids, (set, frozenset)) else frozenset(released_ids)
    confirmed = confirmed_ids if isinstance(confirmed_ids, (set, frozenset)) else frozenset(confirmed_ids)
    if qid and qid in released:
        return RELEASED_QUESTION
    if qid and qid in confirmed:
        return CONFIRMED_QUESTION
    return RESEARCH_DESIGN_RECORD


def may_carry_respondent_evidence(provenance: str) -> bool:
    """Whether a question provenance may carry a respondent measurement."""
    return str(provenance or '') in RESPONDENT_EVIDENCE


def objective_class_counts(objective_ids: Iterable[object]) -> dict:
    """Count objectives by provenance and list them — never assume a count.

    Returns per-class counts and a per-identity row.  The permanent count is a
    property of the *catalogue*, not of the input list, so it is reported
    alongside so a reader can see six expected versus how many arrived.  No
    function here requires one question per objective, or six questions in
    total: the input may hold any number of identities.

    De-duplication is by **canonical identity**, not by raw spelling.  ``O01``
    and its legacy spelling ``O1`` are one objective, and counting them twice
    would overstate how many objectives the inventory covers.
    """
    by_class = {name: 0 for name in OBJECTIVE_PROVENANCE}
    rows: list[dict] = []
    seen: set[str] = set()
    for objective_id in objective_ids:
        raw = str(objective_id or '').strip()
        if not raw:
            continue
        canon = _canonical_or_none(raw)
        identity = canon or raw
        if identity in seen:
            continue
        seen.add(identity)
        cls = objective_provenance(raw)
        by_class[cls] += 1
        rows.append({
            'objective_id': raw,
            'canonical_objective_id': canon,
            'objective_provenance': cls,
        })
    return {
        'by_class': by_class,
        'rows': rows,
        'permanent_catalogue_size': len(objective_identity.CANONICAL_IDS),
        'additional_catalogue_size': len(objective_identity.ADDITIONAL_IDS),
        'permanent_present': by_class[PERMANENT_OBJECTIVE],
        'additional_admitted': by_class[APPROVED_ADDITIONAL_OBJECTIVE],
        'proposal_references': by_class[PROPOSAL_REFERENCE],
        'unresolved': by_class[UNRESOLVED_OBJECTIVE],
    }


def _canonical_or_none(objective_id: str) -> str | None:
    try:
        return objective_identity.canonical(objective_id)
    except objective_identity.ObjectiveIdentityError:
        return None


def annotate_rows(rows: Sequence[Mapping], *, released_ids: Iterable[str],
                  confirmed_ids: Iterable[str], id_key: str = 'question_id',
                  objective_key: str = 'objective_id') -> list[dict]:
    """Copy report rows, adding the two provenance fields to each.

    The input rows are never mutated.  A row that is neither released nor
    confirmed is a research-design record, and it is *labelled* as one rather
    than dropped, so a caller cannot mistake an omission for "not applicable".
    """
    released = frozenset(released_ids)
    confirmed = frozenset(confirmed_ids)
    out: list[dict] = []
    for row in rows:
        item = dict(row)
        qid = row.get(id_key)
        item['provenance'] = question_provenance(
            question_id=qid, released_ids=released, confirmed_ids=confirmed)
        item['objective_provenance'] = objective_provenance(row.get(objective_key))
        item['respondent_evidence'] = may_carry_respondent_evidence(item['provenance'])
        out.append(item)
    return out


def build_inventory(*, released_questions: Sequence[Mapping],
                    measured_rows: Sequence[Mapping] = (),
                    confirmed_ids: Iterable[str] = (),
                    design_records: Sequence[Mapping] = ()) -> dict:
    """Assemble the provenance-classified reporting inventory.

    The released core is ordered by the verified release through the existing
    :func:`sitewise.services.report_question_inventory.released_report_rows`,
    which is the single ordering authority and is reused verbatim.  Each row is
    then given its provenance.  Design records that never entered the confirmed
    pool are listed separately, because a report must show them as *design*, not
    as a released questionnaire.

    ``confirmed_ids`` is an *additional* registry: it classifies a row the caller
    already holds (for example a confirmed candidate that has not been released).
    It never causes a design record to be counted as released.
    """
    from sitewise.services.report_question_inventory import released_report_rows

    released = [dict(item) for item in released_questions]
    released_ids = [str(item.get('id') or '') for item in released]
    core = released_report_rows(released, [dict(row) for row in measured_rows])
    core = annotate_rows(
        core, released_ids=released_ids, confirmed_ids=confirmed_ids,
        id_key='question_id', objective_key='objective_id')
    core = [{**row, 'provenance': RELEASED_QUESTION,
             'respondent_evidence': True} for row in core]

    design = annotate_rows(
        design_records, released_ids=released_ids, confirmed_ids=confirmed_ids,
        id_key='candidate_id', objective_key='objective_id')
    # A caller may hand a design record whose id happens to match a released id.
    # That identity is released, so it is not a design record; never present it
    # as one.
    design = [row for row in design if row['provenance'] != RELEASED_QUESTION]

    by_provenance = {name: 0 for name in QUESTION_PROVENANCE}
    for row in core:
        by_provenance[row['provenance']] = by_provenance.get(row['provenance'], 0) + 1
    for row in design:
        by_provenance[row['provenance']] = by_provenance.get(row['provenance'], 0) + 1

    released_objectives = [row.get('objective_id') for row in core]
    design_objectives = [row.get('objective_id') for row in design]
    return {
        'contract_version': CONTRACT,
        'released_questions': core,
        'released_count': len(core),
        'design_records': design,
        'design_record_count': len(design),
        'by_question_provenance': by_provenance,
        'released_objective_provenance': objective_class_counts(released_objectives),
        'design_objective_provenance': objective_class_counts(design_objectives),
        'respondent_evidence_count': sum(
            1 for row in core if row['respondent_evidence']),
    }


def questionnaire_stability(published_questions: Sequence[Mapping],
                            current_confirmed: Sequence[Mapping]) -> dict:
    """Whether a later revision still represents an earlier published release.

    A published report describes a *frozen* questionnaire.  A later Stage 4
    revision must not silently change it.  This compares the published
    identities and their immutable versions against the identities the current
    confirmed pool would release.  It returns ``stable`` true only when the two
    sets are identical in membership **and** every shared question that records a
    version on both sides records the same one.

    A version difference is reported as ``replaced`` only when *both* sides
    record a version.  A confirmed design that carries no version cannot be
    compared on version, so it is not accused of replacing anything — but a
    changed *identity set* is still detected, and that is enough to refuse a
    silent rewrite.

    A difference is not an error in the store — releasing a new questionnaire
    version is legitimate.  It is reported, with ``QUESTIONNAIRE_CHANGED``, so
    the report is regenerated rather than quietly rewritten.  ``published`` empty
    or ``current`` empty is a named unresolved state, never "stable".
    """
    published = {str(item.get('id') or ''): item for item in published_questions}
    current = {str(item.get('id') or ''): item for item in current_confirmed}
    if not published:
        return {'stable': False, 'code': 'NO_PUBLISHED_QUESTIONNAIRE',
                'detail': 'No published release manifest was supplied, so '
                          'stability cannot be established.',
                'added': [], 'removed': [], 'replaced': []}
    if not current:
        return {'stable': False, 'code': 'NO_CURRENT_QUESTIONNAIRE',
                'detail': 'The current confirmed pool was not supplied, so '
                          'stability cannot be established.',
                'added': [], 'removed': [], 'replaced': []}
    added = sorted(set(current) - set(published))
    removed = sorted(set(published) - set(current))
    replaced = sorted(
        qid for qid in set(published) & set(current)
        if _version_replaced(published[qid], current[qid]))
    stable = not (added or removed or replaced)
    return {
        'stable': stable,
        'code': None if stable else 'QUESTIONNAIRE_CHANGED_AFTER_PUBLICATION',
        'detail': ('The current confirmed pool reproduces the published '
                   'questionnaire exactly.' if stable else
                   'The current confirmed pool no longer reproduces the '
                   'published questionnaire. A published report describes the '
                   'release it was generated from; it is not silently rewritten.'),
        'added': added, 'removed': removed, 'replaced': replaced,
        'published_count': len(published), 'current_count': len(current),
    }


def _version_replaced(published_item: Mapping, current_item: Mapping) -> bool:
    """True only when both sides record a version and the two disagree."""
    published_version = _version(published_item)
    current_version = _version(current_item)
    if published_version is None or current_version is None:
        return False
    return published_version != current_version


def _version(item: Mapping) -> str | None:
    value = item.get('version')
    return None if value is None else str(value)


__all__ = [
    'APPROVED_ADDITIONAL_OBJECTIVE', 'CONFIRMED_QUESTION', 'CONTRACT',
    'DESIGN_ONLY', 'OBJECTIVE_PROVENANCE', 'PERMANENT_OBJECTIVE',
    'PROPOSAL_REFERENCE', 'QUESTION_PROVENANCE', 'RELEASED_QUESTION',
    'RESEARCH_DESIGN_RECORD', 'RESPONDENT_EVIDENCE', 'UNRESOLVED_OBJECTIVE',
    'annotate_rows', 'build_inventory', 'may_carry_respondent_evidence',
    'objective_class_counts', 'objective_provenance', 'question_provenance',
    'questionnaire_stability',
]
