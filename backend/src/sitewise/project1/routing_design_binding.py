"""Derive an adoption binding from authoritative state, never from the caller.

Why this is a module and not three lines in the route
-----------------------------------------------------
The directive requires that the backend "derive authoritative identities and
statuses" and that the frontend's claims about them be ignored. A binding is the
set of facts that decides *what a rule applies to*: the assessment, its revision,
the business context, the objective, the question and the question version. If a
request could supply any of those, an adopted rule could be aimed at an
assessment the caller does not own, at a revision that no longer exists, or at a
question the design never addressed.

So every component is read from the database or from the governed catalogue:

===========================  ====================================================
``assessment_id``            path parameter, ownership verified against
                             ``public.m2_assessments.owner_user_id``
``assessment_revision``      ``m2_assessments.revision`` at read time
``business_context_id``      ``m2_business_contexts.context_id`` for that
                             assessment at that revision
``objective_id``             the candidate's own recorded objective
``question_id``              the single question its routing effects address
``question_version``         the governed catalogue version for a fixed-core
                             question, else the candidate's recorded version
===========================  ====================================================

Nothing here guesses. When a component has no authoritative source the resolver
returns ``None`` for it and :func:`unresolved` names what is missing; the caller
refuses with that code. A binding assembled from a guess is worse than no
binding, because it looks like an answer.

Two things this deliberately does *not* do
------------------------------------------
It does not verify that the caller is authorised — that is the route's job, using
the authenticated session. And it does not decide whether a rule is scientifically
adoptable — that is the store's job, from ``semantic_state``. A resolver that
quietly refused unsound designs would make it impossible to tell "we could not
bind this" from "we could not justify this".
"""
from __future__ import annotations

from sqlalchemy import text

#: Binding components, in the order a refusal should report them. A caller fixing
#: a binding needs the first missing one, not a set.
BINDING_KEYS = ('assessment_id', 'assessment_revision', 'business_context_id',
                'objective_id', 'question_id', 'question_version')

#: Refusal codes, one per missing component, plus the aggregate.
MISSING_CODES = {
    'assessment_id': 'RD_BINDING_ASSESSMENT_MISSING',
    'assessment_revision': 'RD_BINDING_REVISION_MISSING',
    'business_context_id': 'RD_BINDING_CONTEXT_MISSING',
    'objective_id': 'RD_BINDING_OBJECTIVE_MISSING',
    'question_id': 'RD_BINDING_QUESTION_MISSING',
    'question_version': 'RD_BINDING_QUESTION_VERSION_MISSING',
}

_OWNED_ASSESSMENT = text("""
SELECT id, owner_user_id, revision, confirmed_revision, instrument_id
  FROM public.m2_assessments
 WHERE id = CAST(:assessment_id AS uuid)
""")

_CURRENT_CONTEXT = text("""
SELECT context_id, assessment_revision, packet_hash, lifecycle_status
  FROM public.m2_business_contexts
 WHERE assessment_id = CAST(:assessment_id AS uuid)
   AND assessment_revision = :revision
 ORDER BY created_at DESC
 LIMIT 1
""")


def load_assessment(session, *, assessment_id, owner_user_id):
    """The assessment row, or ``None`` when it is not this caller's.

    ``None`` covers both "does not exist" and "belongs to someone else", because
    a route that distinguishes them tells an unauthorised caller that an
    assessment exists. The route reports ``RD_ASSESSMENT_NOT_FOUND`` either way.
    """
    row = session.execute(_OWNED_ASSESSMENT,
                          {'assessment_id': str(assessment_id)}).mappings().first()
    if row is None:
        return None
    if str(row['owner_user_id']) != str(owner_user_id):
        return None
    return dict(row)


def current_context(session, *, assessment_id, revision):
    """The business context in force for this assessment at this revision.

    Absent means the assessment has no confirmed business context at the current
    revision, which is a legitimate state — the questionnaire can exist before the
    context is built. It is reported as a missing binding component rather than
    substituted with an older context, because a rule bound to a superseded
    context would apply a design to a business it was not written for.
    """
    return session.execute(
        _CURRENT_CONTEXT,
        {'assessment_id': str(assessment_id), 'revision': revision},
    ).mappings().first()


def catalogue_version(question_id: str) -> str | None:
    """The governed catalogue version, when ``question_id`` is a fixed-core one.

    Only fixed-core questions have a governed version. A pretest question
    (``TESTQ-…``) has none, and inventing the catalogue version for it would
    label a test design with the authority of the production question set.
    """
    try:
        from sitewise.cq_successor.preview_catalogue import (
            CATALOGUE_VERSION, PreviewQuestionCatalogue)
    except Exception:  # noqa: BLE001 - catalogue unavailable is not a crash here
        return None
    try:
        catalogue = PreviewQuestionCatalogue.load()
    except Exception:  # noqa: BLE001
        return None
    if question_id not in {q.question_id for q in catalogue.questions()}:
        return None
    return CATALOGUE_VERSION


def resolve(session, *, assessment, candidate) -> dict:
    """Assemble the binding for one candidate of one assessment.

    ``assessment`` is the row returned by :func:`load_assessment`; ``candidate``
    is the persisted candidate row. The result always has every key of
    :data:`BINDING_KEYS`; a ``None`` value means "no authoritative source", which
    :func:`unresolved` turns into a refusal code.
    """
    revision = assessment['revision']
    context = current_context(session, assessment_id=assessment['id'],
                              revision=revision)

    question_id = candidate.get('question_id')
    version = candidate.get('question_version')
    if question_id:
        version = version or catalogue_version(question_id)
    if question_id and question_id.startswith('v7:'):
        from sitewise.db.m2_session import get_m2_engine
        from sitewise.services.routing_pool_integration import prepare
        from sitewise.project1.contracts import WorkflowHeld
        current=prepare(get_m2_engine(),actor_id=assessment['owner_user_id'],
            assessment_id=assessment['id'],expected_revision=revision)
        prompt=current.get('prompt')
        # An adaptive packet keeps its identity beside the body rather than inside
        # it (the body's digest covers the semantic content only), so reading only
        # ``prompt['context_digest']`` raised instead of comparing.
        prompt_digest=((prompt or {}).get('context_digest')
                       or current.get('adaptive_context_digest'))
        question=next((q for q in (current.get('context') or {}).get('questions',[])
                       if q['question_id']==question_id),None)
        if (not question or question['question_version']!=version
            or not prompt_digest or candidate.get('context_digest')!=prompt_digest
            or candidate.get('assessment_revision')!=revision):
            raise WorkflowHeld('RD_BINDING_CONFIRMED_POOL_STALE')

    return {
        'assessment_id': str(assessment['id']),
        'assessment_revision': revision,
        'business_context_id': str(context['context_id']) if context else None,
        'objective_id': candidate.get('objective_id'),
        'question_id': question_id,
        'question_version': version,
    }


def unresolved(binding: dict) -> str | None:
    """The refusal code for the first missing component, or ``None``.

    First, not all: a caller fixing a binding needs the next thing to supply, and
    a list of six codes for one request is noise. The order is
    :data:`BINDING_KEYS`, which runs from "which assessment" to "which version of
    the question", i.e. from the outermost fact to the innermost.
    """
    for key in BINDING_KEYS:
        if binding.get(key) in (None, ''):
            return MISSING_CODES[key]
    return None


def stimulus_versions(candidate) -> dict:
    """The stimulus versions a candidate's conditions depend on.

    Empty when the design declares no stimulus dependency. A rule that does depend
    on a stimulus but names no version is not silently treated as version-free:
    the caller passes this through to ``adopt``, and the fingerprint then covers
    ``{}`` — which will not match a later read that supplies a real version, so
    the rule goes STALE rather than being applied to a stimulus it never saw.
    """
    declared = (candidate.get('payload') or {}).get('stimulus_versions')
    return dict(declared) if isinstance(declared, dict) else {}
