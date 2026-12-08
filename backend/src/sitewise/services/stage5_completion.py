"""Stage 5 completion contract - reference evaluator (PURE, READ ONLY).

What was wrong
--------------
Stage 5 could never complete. Its only positive branch read

    preview["status"] == "READY"

and ``assessment_progress.preview_status`` has no path that returns ``READY``: it
returns ``UNAVAILABLE`` or, at best, ``DRAFT_AVAILABLE`` with reason
``QUESTIONNAIRE_SOURCE_PROJECTION_UNVERIFIED``. The stage was therefore blocked by
a *constant* wearing a status's clothes. ``STAGE_5_PROPOSED_RULE`` recorded the
rule we would need the owner to approve, and applying it silently would have been
fabrication -- but so was leaving the stage permanently unreachable.

This contract replaces that constant with predicates over evidence that exists
today. Nothing here invents authority: S5-05 reads a persisted release, but it
never grants fielding permission.

Three questions that must stay separate
---------------------------------------
1. **Completion** (this module). Is a questionnaire assembled for the current
   confirmation, from a consistent document, covering every applicable objective,
   with nothing still unresolved, **and** has a successful release for that
   revision actually been persisted and integrity-verified?
2. **Publication readiness** (``project1.questionnaire_readiness``). Are the four
   release prerequisites satisfied? Derived from the same composed document and
   reported beside completion; readiness alone never completes Stage 5.
3. **Release authorization** (external). Has a human with authority authorised
   fielding? This module always reports it absent, because no code path can grant
   it and no completion verdict may imply it.

A ready questionnaire with no persisted release is a finished draft, not a
completed Stage 5. That distinction is what keeps a 100% progress bar honest.

Predicates
----------
``S5-01`` Stage 4 complete
    Read from ``evidence["stage4_complete"]``, which the caller takes from the
    Stage 4 verdict itself. Never re-derived here: two derivations of one rule
    eventually disagree, and then the bar moves without work.

``S5-02`` Composition valid
    ``composition_status == VALID``. The document does not contradict itself
    (duplicate stem, colliding option code, an item claiming authority).

``S5-03`` No blocking composition requirement
    Every blocking ``unresolved_requirements`` entry is cleared. This is the
    predicate that separates "assembled" from "usable": a document with an
    unresolved population slot is composed, valid, and not yet a questionnaire.

``S5-04`` Every applicable objective covered
    ``question_coverage`` complete. Per objective, not an aggregate count --
    ``OTHER_EVIDENCE`` and ``OUT_OF_SCOPE`` objectives are legitimately not
    applicable and never block.

``S5-05`` Successful publication persisted and verified
    The owner-scoped ``cq_publication_metadata`` projection reports PUBLISHED,
    release_complete and is_current_for_revision. A missing, integrity-failed,
    incomplete or historical release is a stated hold, never 100%.

The Assessment Report is **reported, not gated**. ``report_composition.compose``
degrades every missing input to a named state and always returns its nine
sections, so it cannot fail; a predicate that cannot fail is not a predicate. Its
shape is attached as evidence so the report surface and this verdict can be seen
together.
"""

from __future__ import annotations

from typing import Any, Mapping

CONTRACT_VERSION = 'sitewise-stage5-completion/2'

PREDICATES = ('S5-01', 'S5-02', 'S5-03', 'S5-04', 'S5-05')

PREDICATE_TITLES = {
    'S5-01': 'Stage 4 complete',
    'S5-02': 'Composition valid',
    'S5-03': 'No blocking composition requirement',
    'S5-04': 'Every applicable objective covered',
    'S5-05': 'Successful publication persisted and verified',
}

#: Completion outcomes. ``COMPLETE`` is about assembly only.
COMPLETE = 'COMPLETE'
INCOMPLETE = 'INCOMPLETE'
UNAVAILABLE = 'UNAVAILABLE'

#: Reason codes. Each names a different owner action, which is why they are not
#: collapsed into one "not complete".
REASON_STAGE_4_INCOMPLETE = 'STAGE_4_INCOMPLETE'
REASON_COMPOSITION_INVALID = 'QUESTIONNAIRE_COMPOSITION_INVALID'
REASON_COMPOSITION_UNAVAILABLE = 'QUESTIONNAIRE_COMPOSITION_UNAVAILABLE'
REASON_BLOCKING_REQUIREMENT = 'QUESTIONNAIRE_REQUIREMENT_UNRESOLVED'
REASON_COVERAGE_INCOMPLETE = 'OBJECTIVE_COVERAGE_INCOMPLETE'
REASON_COVERAGE_UNAVAILABLE = 'QUESTION_COVERAGE_UNAVAILABLE'
#: S5-05. A ready-but-unpublished questionnaire is a finished draft, not a
#: completed Stage 5. Each reason names a distinct owner or system action.
REASON_PUBLICATION_UNAVAILABLE = 'QUESTIONNAIRE_PUBLICATION_METADATA_UNAVAILABLE'
REASON_PUBLICATION_NOT_PERSISTED = 'QUESTIONNAIRE_PUBLICATION_NOT_PERSISTED'
REASON_PUBLICATION_INTEGRITY_FAILED = 'QUESTIONNAIRE_PUBLICATION_INTEGRITY_FAILED'
REASON_PUBLICATION_INCOMPLETE = 'QUESTIONNAIRE_PUBLICATION_RELEASE_INCOMPLETE'
REASON_PUBLICATION_NOT_CURRENT = 'QUESTIONNAIRE_PUBLICATION_NOT_CURRENT_REVISION'


def _pred(code: str, satisfied: bool, reason: str | None, **evidence: Any) -> dict:
    return {
        'predicate': code,
        'title': PREDICATE_TITLES[code],
        'satisfied': bool(satisfied),
        'reason': reason,
        'evidence': evidence,
    }


def _publication_predicate(publication: Mapping) -> dict:
    """Apply S5-05 to the owner-scoped, read-only publication projection.

    ``publication`` is the per-assessment record from
    ``cq_publication_metadata``. A successful publication means a persisted
    release whose manifest/policy hashes verify, whose assignments cover every
    released question, and which was built from the assessment's current
    confirmed revision. Readiness alone is deliberately insufficient.
    """
    state = publication.get('state')
    if state == 'UNAVAILABLE':
        return _pred('S5-05', False, REASON_PUBLICATION_UNAVAILABLE,
                     detail=publication.get('reason'))
    if state == 'NOT_PUBLISHED':
        return _pred('S5-05', False, REASON_PUBLICATION_NOT_PERSISTED)
    if state == 'INTEGRITY_FAILED':
        return _pred('S5-05', False, REASON_PUBLICATION_INTEGRITY_FAILED)
    if state != 'PUBLISHED':
        return _pred('S5-05', False, REASON_PUBLICATION_NOT_PERSISTED,
                     state=state)
    if publication.get('release_complete') is not True:
        return _pred('S5-05', False, REASON_PUBLICATION_INCOMPLETE,
                     release_complete=False)
    if publication.get('is_current_for_revision') is not True:
        return _pred('S5-05', False, REASON_PUBLICATION_NOT_CURRENT,
                     published_at_revision=publication.get('published_at_revision'),
                     current_revision=publication.get('current_revision'))
    return _pred('S5-05', True, None,
                 release_id=publication.get('release_id'),
                 manifest_hash=publication.get('manifest_hash'),
                 release_created_at=publication.get('release_created_at'),
                 question_count=publication.get('question_count'))


def decide(*, stage4_complete: bool,
           composition: Mapping | None,
           coverage: Mapping | None,
           publication: Mapping | None = None,
           readiness: Mapping | None = None,
           report: Mapping | None = None) -> dict:
    """Apply S5-01..S5-05. No I/O, no clock, no randomness.

    ``readiness`` and ``report`` are carried through as reported evidence; neither
    can change ``complete``. ``publication`` is different: Stage 5 completion now
    requires a successful, persisted and integrity-verified release for the
    current revision. Publication *authority* (fielding) remains outside this
    module and is still always false.
    """
    composition = composition or {}
    coverage = coverage or {}
    predicates: dict[str, dict] = {}

    # ---- S5-01 -----------------------------------------------------------
    predicates['S5-01'] = _pred(
        'S5-01', stage4_complete,
        None if stage4_complete else REASON_STAGE_4_INCOMPLETE)

    # ---- S5-02 -----------------------------------------------------------
    status = composition.get('status')
    # ``UNAVAILABLE`` is the caller's verdict that the document could not be built
    # at all, not that it contradicts itself. Reporting it as INVALID would tell
    # the owner to fix a document that does not exist.
    if status is None or status == UNAVAILABLE:
        predicates['S5-02'] = _pred(
            'S5-02', False,
            composition.get('reason') or REASON_COMPOSITION_UNAVAILABLE)
    else:
        valid = status == 'VALID'
        predicates['S5-02'] = _pred(
            'S5-02', valid,
            None if valid else REASON_COMPOSITION_INVALID,
            composition_status=status,
            population_status=composition.get('population_status'))

    # ---- S5-03 -----------------------------------------------------------
    blocking = list(composition.get('blocking_requirements') or ())
    predicates['S5-03'] = _pred(
        'S5-03', not blocking,
        None if not blocking else REASON_BLOCKING_REQUIREMENT,
        blocking_count=len(blocking),
        codes=[b.get('code') for b in blocking])

    # ---- S5-04 -----------------------------------------------------------
    if not coverage:
        predicates['S5-04'] = _pred(
            'S5-04', False,
            coverage.get('reason') or REASON_COVERAGE_UNAVAILABLE)
    else:
        covered = coverage.get('complete') is True
        predicates['S5-04'] = _pred(
            'S5-04', covered,
            None if covered else REASON_COVERAGE_INCOMPLETE,
            counts=coverage.get('counts') or {},
            blockers=[b.get('code') for b in coverage.get('blockers') or ()])

    # ---- S5-05 -----------------------------------------------------------
    publication = publication or {}
    predicates['S5-05'] = _publication_predicate(publication)

    complete = all(p['satisfied'] for p in predicates.values())

    # The first unsatisfied predicate in order names the reason, so the stage
    # reason is stable and the earliest gap is the one reported.
    reason = next((predicates[c]['reason'] for c in PREDICATES
                   if not predicates[c]['satisfied']), None)

    report = report or {}
    # Accept either the composed document or its projected shape: the caller
    # attaches a summary, not the whole nine-section payload.
    section_count = report.get('section_count')
    if section_count is None:
        section_count = len(report.get('sections') or ())

    return {
        'contract_version': CONTRACT_VERSION,
        'status': COMPLETE if complete else INCOMPLETE,
        'complete': complete,
        'reason': reason,
        'predicates': predicates,
        'predicate_order': list(PREDICATES),
        # S5-05's authoritative evidence. ``verified`` is the same verdict that
        # drives ``complete``; the projection is carried so a reader can see
        # which release was accepted without re-reading respondent data.
        'publication': {
            'state': publication.get('state'),
            'verified': predicates['S5-05']['satisfied'],
            'reason': predicates['S5-05']['reason'],
            'release_id': publication.get('release_id'),
            'manifest_hash': publication.get('manifest_hash'),
            'release_created_at': publication.get('release_created_at'),
            'published_at_revision': publication.get('published_at_revision'),
            'current_revision': publication.get('current_revision'),
            'question_count': publication.get('question_count'),
            'note': ('A completed Stage 5 requires a persisted, integrity-verified '
                     'release for the current revision. This is an execution fact, '
                     'not fielding authority.'),
        },
        # Reported, never folded into `complete`.
        'publication_readiness': {
            'ready': bool((readiness or {}).get('ready_for_publication')),
            'composition_blockers': list(
                (readiness or {}).get('composition_blockers') or ()),
            'questionnaire_available': bool(
                (readiness or {}).get('questionnaire_available')),
            'note': ('Publication readiness is derived from the same composed '
                     'document and remains a separate decision from S5-05. A '
                     'ready questionnaire with no persisted release is a finished '
                     'draft, not a completed Stage 5.'),
        },
        'release_authorization': {
            'granted': False,
            'note': ('No code path grants release authority, and completion is '
                     'not authorization. Fielding and publication stay false.'),
        },
        'fielding_authorized': False,
        'publication_authorized': False,
        'scientifically_accepted': False,
        'customer_fielding_enabled': False,
        'report': {
            'composed': bool(report),
            'section_count': int(section_count or 0),
            'contract_version': report.get('contract_version'),
            'note': ('Reported only. report_composition degrades every missing '
                     'input to a named state and always returns its sections, so '
                     'it cannot be a completion predicate.'),
        },
    }


__all__ = [
    'COMPLETE',
    'CONTRACT_VERSION',
    'INCOMPLETE',
    'PREDICATES',
    'PREDICATE_TITLES',
    'REASON_BLOCKING_REQUIREMENT',
    'REASON_COMPOSITION_INVALID',
    'REASON_COMPOSITION_UNAVAILABLE',
    'REASON_COVERAGE_INCOMPLETE',
    'REASON_COVERAGE_UNAVAILABLE',
    'REASON_PUBLICATION_INCOMPLETE',
    'REASON_PUBLICATION_INTEGRITY_FAILED',
    'REASON_PUBLICATION_NOT_CURRENT',
    'REASON_PUBLICATION_NOT_PERSISTED',
    'REASON_PUBLICATION_UNAVAILABLE',
    'REASON_STAGE_4_INCOMPLETE',
    'UNAVAILABLE',
    'decide',
]
