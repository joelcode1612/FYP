"""Stage 4 readback for persisted Direct-QG candidates.

This is the surface that closes the gap the N04-A audit found: a generated
question lived in ``public.m2_qg_candidates`` while Stage 4 read
``public.m2_review_question_versions``, so the candidate could never appear.

Design decisions, stated once so the routes cannot drift:

* **One authoritative question.** The candidate row is not copied anywhere. This
  router reads it, and writes the *judgement* about it to
  ``public.m2_qg_candidate_reviews``. There is no second mutable copy of the
  wording.
* **Owner-scoped by predicate, not only by RLS.** Every statement joins
  ``public.m2_assessments`` on ``owner_user_id``. A foreign owner's candidate id
  returns the same 404 as a missing one, so the route is not an existence oracle.
* **No authority is granted.** A review records an opinion; every response pins
  ``fielding_authorized``, ``publication_authorized`` and
  ``scientifically_accepted`` to false.
* **Stale is refused, not ignored.** A candidate raised against an assessment
  revision that has since moved cannot be reviewed, because the judgement would
  be about a question the reviewer is no longer looking at.
"""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from sitewise.api.v1.m2_route import M2SourceRoute
from sitewise.dependencies import AuthenticatedUser, M2Session, require_entrepreneur
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1 import qg_candidate_read as readback
from sitewise.project1 import qg_explanation_audit as explanation_audit

router = APIRouter(route_class=M2SourceRoute)
Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]


@router.get('/assessments/{assessment_id}/qg-candidate03-evaluation')
def read_candidate03_evaluation(assessment_id: UUID, user: Owner,
                                session: M2Session, response: Response):
    """Current-confirmation candidate03 result; read only, no cloud dispatch."""
    from sitewise.project1.qg_candidate_v03 import read_latest
    response.headers['Cache-Control'] = 'no-store'
    try:
        return read_latest(_engine(session), actor_id=user.user_id,
                           assessment_id=assessment_id)
    except WorkflowHeld as exc:
        if str(exc) == 'QG03_ASSESSMENT_NOT_FOUND':
            raise HTTPException(status_code=404, detail={'code': str(exc)}) from None
        raise HTTPException(status_code=409, detail={'code': str(exc)}) from None
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail={'code': 'QG03_READ_UNAVAILABLE'}) from None

NO_STORE = {'Cache-Control': 'no-store'}

#: Refusal codes that mean "the record moved under you". They are 409, not 404:
#: the caller's identity is fine, the state is not.
CONFLICT_CODES = frozenset({
    'QG_CANDIDATE_REVISION_STALE',
})

#: DD-171, owner decision 2026-11-26. The intended option cannot be cleared
#: while the question remains approved. This is a conflict, not a server
#: failure: the request is well-formed, the caller is the owner, and the record
#: simply does not permit it. It used to fall through to 503, which told the
#: caller "try again later" about a state that will never change on its own —
#: the owner has to record a new decision first.
LOCKED_BY_APPROVAL_CODES = frozenset({
    'QG_OWNER_INTENTION_LOCKED_BY_APPROVAL',
})

#: How an additional objective is spelled as an objective identity. A registry
#: objective keeps its ``O``-code; an additional one is identified by the
#: proposal the owner approved, so it never has to be forced into a mandatory
#: code (DD-036). Must match ``qg_generation_eligibility.objective_identity``.
_PROPOSAL_PREFIX = 'proposal:'

#: Refusal codes that mean "the request itself is not acceptable". The
#: owner-intention codes belong here: each names a defect in what was submitted
#: (no intention with an approval, the wrong number of values, a repeat, an
#: option that contradicts another), and every one of them is something the
#: caller can fix without reloading the record.
INVALID_CODES = frozenset({
    'QG_CANDIDATE_REVIEW_DECISION_INVALID',
    # The request model still admits ``REQUEST_REVISION`` for wire
    # compatibility, but the service retires it: a revision is a new authorised
    # attempt, not a decision about this candidate. Without this entry the
    # refusal fell through to the generic 503, which told the caller to retry a
    # request that can never succeed — the exact framing the objective refusals
    # below were fixed to avoid.
    'QG_CANDIDATE_REVIEW_REVISION_RETIRED',
    'QG_CANDIDATE_REVIEW_RATIONALE_TOO_LONG',
    'QG_CANDIDATE_OPTION_NOT_AVAILABLE',
    'QG_OWNER_INTENTION_REQUIRED',
    'QG_OWNER_INTENTION_CARDINALITY',
    'QG_OWNER_INTENTION_DUPLICATE',
    'QG_OWNER_INTENTION_EXCLUSIVE_VIOLATED',
    'EXPECTED_ANSWER_NOT_APPLICABLE',
})


def failure(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code,
                         detail={'code': code, 'message': message},
                         headers=NO_STORE)


def _raise_for(exc: WorkflowHeld) -> None:
    code = str(exc)
    if code == 'QG_CANDIDATE_NOT_FOUND':
        raise failure(404, code, 'Candidate not found for this assessment.')
    if code in CONFLICT_CODES:
        raise failure(409, code,
                      'The candidate was raised against an assessment revision '
                      'that is no longer current. Reload before deciding.')
    if code in LOCKED_BY_APPROVAL_CODES:
        raise failure(409, code,
                      'This question is approved, so its intended option cannot '
                      'be cleared. Record a new decision first; approval is '
                      'never withdrawn on your behalf.')
    if code in INVALID_CODES:
        raise failure(422, code, 'The review request is not acceptable.')
    # Objective-authority refusals. A rejected, stale or unapproved objective is
    # a state the owner resolves at Stage 3, not a server fault: answering 503
    # would invite a retry that can never succeed and would hide the reason. The
    # code is passed through unchanged so the caller can tell
    # QG_OBJECTIVE_DECISION_NOT_APPROVED from QG_OBJECTIVE_REVISION_STALE.
    if code.startswith('QG_OBJECTIVE_'):
        raise failure(409, code,
                      'The research objective for this question is no longer '
                      'current. Resolve it at Stage 3 before deciding again.')
    # Selection refusals are conflicts about the record's state, not server
    # faults: a second selection, a non-VALIDATED candidate, a binding mismatch
    # or a fixed objective are all answers the caller can act on.
    if code.startswith(('QG_ACTIVE_QUESTION_', 'QG_SELECTION_')):
        raise failure(409, code, 'This question cannot be selected as requested.')
    raise failure(503, code, 'The candidate review could not be completed.')


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Literal['APPROVE_FOR_REVIEW', 'REJECT', 'REQUEST_REVISION']
    rationale: str = Field(default='', max_length=1000)
    expected_revision: int | None = Field(default=None, ge=0)
    #: The owner's intended option(s), written by the same statement as the
    #: decision. ``record_review`` has always required an approval to carry one,
    #: but no route passed it, so every approval through this surface was
    #: refused with ``QG_OWNER_INTENTION_REQUIRED`` and there was no way to
    #: supply the missing half. The service refuses a *decision* that contradicts
    #: its intention, so both spellings are accepted here and validated against
    #: the candidate's own option set server-side.
    expected_option_codes: list[str] | None = Field(default=None, max_length=64)
    expected_option_code: str | None = Field(default=None, max_length=100)


class ExpectedAnswerRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    option_code: str | None = Field(default=None, max_length=100)
    #: The set form. A multi-select question cannot be answered with one code,
    #: so an intention for one could not be expressed through this route at all
    #: even though the storage and the service both support it.
    option_codes: list[str] | None = Field(default=None, max_length=64)
    expected_revision: int | None = Field(default=None, ge=0)


def _selection(option_codes, option_code) -> list[str] | None:
    """One selection from the two spellings, or a 422 if they disagree.

    Both are accepted because two existing callers speak different ones, but a
    request that says two different things is not resolvable: silently letting
    one win would record an intention the caller did not necessarily state.
    """
    if option_codes is not None:
        if option_code is not None and [option_code] != list(option_codes):
            raise failure(422, 'QG_OWNER_INTENTION_CARDINALITY',
                          'The review request names two different selections.')
        return list(option_codes)
    return None if option_code is None else [option_code]


def _engine(session: M2Session):
    bind = session.get_bind()
    return getattr(bind, 'engine', bind)


@router.get('/assessments/{assessment_id}/qg-candidates')
def list_qg_candidates(
        assessment_id: UUID, user: Owner, session: M2Session, response: Response,
        limit: Annotated[int, Query(ge=1, le=200)] = 50):
    """Every persisted Direct-QG candidate for this assessment, newest first."""
    response.headers.update(NO_STORE)
    try:
        return readback.list_candidates(_engine(session), actor_id=user.user_id,
                                        assessment_id=assessment_id, limit=limit)
    except WorkflowHeld as exc:
        _raise_for(exc)
    except SQLAlchemyError:
        raise failure(503, 'QG_CANDIDATE_READ_UNAVAILABLE',
                      'Candidate storage is not available.') from None


@router.get('/assessments/{assessment_id}/qg-candidates/{candidate_id}')
def read_qg_candidate(
        assessment_id: UUID, candidate_id: UUID, user: Owner, session: M2Session,
        response: Response):
    response.headers.update(NO_STORE)
    try:
        return readback.read_candidate(_engine(session), actor_id=user.user_id,
                                       assessment_id=assessment_id,
                                       candidate_id=candidate_id)
    except WorkflowHeld as exc:
        _raise_for(exc)
    except SQLAlchemyError:
        raise failure(503, 'QG_CANDIDATE_READ_UNAVAILABLE',
                      'Candidate storage is not available.') from None


@router.get('/assessments/{assessment_id}/qg-eligibility')
def read_qg_eligibility(
        assessment_id: UUID, user: Owner, session: M2Session, response: Response,
        objective_id: Annotated[str | None, Query(max_length=64)] = None,
        proposal_id: Annotated[UUID | None, Query()] = None):
    """Why Direct-QG can or cannot run, requirement by requirement.

    **Contract 2.1 is authoritative for Direct-QG.** When the caller names a
    proposal — explicitly, or by passing the ``proposal:<uuid>`` objective
    identity that Stage 4 derives from it — the report is produced by
    ``qg_generation_eligibility``: the owner's approval *is* the authority, and
    no objective-admission row is required. Reporting ``ADMISSION_NOT_FOUND``
    for such an objective described the removal of a step as a failure.

    The legacy ``sitewise-qg-eligibility/1`` report is still served for an
    ``O1..O6`` objective, because that path is genuinely bound by an admission
    row; publishing it under 2.1 would claim an authority the record does not
    carry. ``contract_version`` in the response states which one was returned,
    so a consumer never has to guess which vocabulary it is reading.

    Read-only in both cases. A ``PASS`` here is not an authorization: the live
    runner re-verifies every condition against the real request before it opens
    a socket.
    """
    from sitewise.project1 import qg_eligibility
    from sitewise.project1 import qg_generation_eligibility as generation

    response.headers.update(NO_STORE)

    resolved_proposal = proposal_id
    if resolved_proposal is None and objective_id:
        if objective_id.startswith(_PROPOSAL_PREFIX):
            try:
                resolved_proposal = UUID(objective_id[len(_PROPOSAL_PREFIX):])
            except ValueError:
                raise failure(
                    422, 'QG_ELIGIBILITY_IDENTITY_INVALID',
                    f'The objective identity {objective_id!r} names a proposal '
                    'that is not a UUID.') from None

    if resolved_proposal is not None:
        engine = _engine(session)
        try:
            # Derived once so G-06 can be answered rather than declined: the
            # objective identity is what an authorization is keyed on.
            authority = generation.derive_objective_authority(
                engine, actor_id=user.user_id, assessment_id=assessment_id,
                proposal_id=resolved_proposal)
            present = generation.live_authorization(
                engine, actor_id=user.user_id, assessment_id=assessment_id,
                objective_id=authority['objective_id'])
            return generation.evaluate(
                engine, actor_id=user.user_id, assessment_id=assessment_id,
                proposal_id=resolved_proposal, authorization_present=present)
        except WorkflowHeld as exc:
            _raise_for(exc)
        except SQLAlchemyError:
            raise failure(503, 'QG_ELIGIBILITY_UNAVAILABLE',
                          'The eligibility report could not be produced.') from None

    try:
        with session.connection() as conn:
            return qg_eligibility.evaluate(
                conn, actor_id=user.user_id, assessment_id=assessment_id,
                objective_id=objective_id, proposal_id=None)
    except WorkflowHeld as exc:
        _raise_for(exc)
    except SQLAlchemyError:
        raise failure(503, 'QG_ELIGIBILITY_UNAVAILABLE',
                      'The eligibility report could not be produced.') from None


def _refuse_unless_objective_current(engine, *, actor_id, assessment_id,
                                     candidate_id):
    """Refuse a modifying QG act on an objective that is no longer current.

    Approving a question, rejecting it and recording the owner's intended answer
    are *modifying* acts on the objective that produced it. Generation already
    refuses a rejected or revision-stale objective through
    ``derive_objective_authority``; these two routes did not, so a candidate
    under a rejected or stale objective could still be approved and given an
    intended answer -- the operations Phase 2 requires to be disabled.

    The authority engine is reused rather than reimplemented, so the refusal
    codes stay identical to the generation route's: a caller can tell
    ``QG_OBJECTIVE_DECISION_NOT_APPROVED`` from ``QG_OBJECTIVE_REVISION_STALE``
    without learning a second vocabulary.

    Only the additional-objective identity space is checked. ``O1..O6`` are
    registry objectives with no proposal to derive authority from, and their
    candidates are already bound to a revision by ``record_review`` itself.
    """
    from sitewise.project1.qg_generation_eligibility import (
        derive_objective_authority,
    )

    with engine.connect() as conn:
        conn.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                     {'actor': str(actor_id)})
        row = conn.execute(text("""
            SELECT objective_id
              FROM public.m2_qg_candidates
             WHERE candidate_id = :candidate AND assessment_id = :assessment
        """), {'candidate': str(candidate_id),
               'assessment': str(assessment_id)}).mappings().first()

    # An unknown candidate is left to the service, which already refuses it with
    # its own code. Reporting it here as a governance refusal would name the
    # wrong cause.
    if row is None:
        return
    objective_id = str(row['objective_id'] or '')
    if not objective_id.startswith(_PROPOSAL_PREFIX):
        return
    derive_objective_authority(
        engine, actor_id=actor_id, assessment_id=assessment_id,
        proposal_id=UUID(objective_id[len(_PROPOSAL_PREFIX):]))


@router.post('/assessments/{assessment_id}/qg-candidates/{candidate_id}/review',
             status_code=201)
def review_qg_candidate(
        assessment_id: UUID, candidate_id: UUID, payload: ReviewRequest,
        user: Owner, session: M2Session, response: Response):
    """Record the owner's judgement. Approving here is **not** fielding."""
    response.headers.update(NO_STORE)
    codes = _selection(payload.expected_option_codes, payload.expected_option_code)
    try:
        _refuse_unless_objective_current(
            _engine(session), actor_id=user.user_id,
            assessment_id=assessment_id, candidate_id=candidate_id)
        receipt = readback.record_review(
            _engine(session), actor_id=user.user_id, assessment_id=assessment_id,
            candidate_id=candidate_id, decision=payload.decision,
            rationale=payload.rationale,
            expected_revision=payload.expected_revision,
            expected_option_codes=codes)
    except WorkflowHeld as exc:
        _raise_for(exc)
    except SQLAlchemyError as exc:
        if getattr(getattr(exc, 'orig', None), 'pgcode', None) in ('42P01', '42703'):
            raise failure(503, 'QG_CANDIDATE_REVIEW_SCHEMA_UNAVAILABLE',
                          'Question review is unavailable until its versioned '
                          'storage schema is provisioned.') from None
        raise failure(503, 'QG_CANDIDATE_REVIEW_UNAVAILABLE',
                      'The review could not be recorded.') from None

    # OWNER_REVIEWED is proof that a person judged this explanation, and it is the
    # only place that fact can come from: an approval is an act, not a side effect
    # of reading. Recorded after the review has committed, so a refused decision
    # never leaves an event claiming a review that did not happen. A no-op until
    # the audit migration is installed, and it can never fail the review.
    return {**receipt, 'audit': _record_owner_review(
        user=user, assessment_id=assessment_id, candidate_id=candidate_id,
        decision=payload.decision)}


def _record_owner_review(*, user, assessment_id, candidate_id, decision) -> dict:
    store = explanation_audit.engine_from_settings()
    if store is None:
        return explanation_audit.AuditRecord(
            False, reason=explanation_audit.TARGET_UNDECLARED).as_dict()
    audit_id = explanation_audit.latest_audit_id(
        store, actor_id=user.user_id, candidate_id=candidate_id)
    if not audit_id:
        # No explanation has been generated for this candidate, so there is
        # nothing for the review to attach to. That is a fact, not a failure.
        return explanation_audit.AuditRecord(
            False, reason=explanation_audit.NOTHING_TO_RECORD,
            detail='no explanation audit row for this candidate').as_dict()
    return explanation_audit.record_event(
        store, actor_id=user.user_id, audit_id=audit_id,
        event_kind=explanation_audit.EVENT_OWNER_REVIEWED,
        detail={'decision': decision, 'assessment_id': str(assessment_id)}).as_dict()


@router.put('/assessments/{assessment_id}/qg-candidates/{candidate_id}/expected-answer')
def set_expected_answer(
        assessment_id: UUID, candidate_id: UUID, payload: ExpectedAnswerRequest,
        user: Owner, session: M2Session, response: Response):
    """Record the entrepreneur's expectation. Never a respondent answer."""
    response.headers.update(NO_STORE)
    codes = _selection(payload.option_codes, payload.option_code)
    try:
        _refuse_unless_objective_current(
            _engine(session), actor_id=user.user_id,
            assessment_id=assessment_id, candidate_id=candidate_id)
        return readback.set_expected_answer(
            _engine(session), actor_id=user.user_id, assessment_id=assessment_id,
            candidate_id=candidate_id,
            # The set is forwarded, not the singular: the service normalises the
            # two spellings in one place, and passing the set means a multi-select
            # intention is representable through this route instead of being
            # truncated to its first code. ``None`` still clears.
            option_codes=codes,
            expected_revision=payload.expected_revision)
    except WorkflowHeld as exc:
        _raise_for(exc)
    except SQLAlchemyError as exc:
        if getattr(getattr(exc, 'orig', None), 'pgcode', None) in ('42P01', '42703'):
            raise failure(503, 'QG_CANDIDATE_REVIEW_SCHEMA_UNAVAILABLE',
                          'Question review is unavailable until its versioned '
                          'storage schema is provisioned.') from None
        raise failure(503, 'QG_CANDIDATE_REVIEW_UNAVAILABLE',
                      'The expected answer could not be recorded.') from None


class SelectionRequest(BaseModel):
    """The only field a selection takes from the caller.

    Every authority binding -- objective, decision, confirmation, revision,
    context, packet hash, source fingerprint -- is read from the server's own
    candidate and authorization rows. Accepting any of them from the body would
    let a caller assert an authority it was never granted.
    """
    model_config = ConfigDict(extra='forbid')
    # The append-only selection record requires a non-empty, non-whitespace
    # reason. Validate it here so a blank UI submission is a readable 422,
    # never a database integrity error disguised as M2_SOURCE_UNAVAILABLE.
    rationale: str = Field(min_length=1, max_length=1000)

    @field_validator('rationale')
    @classmethod
    def _rationale_required(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError('A reason is required to select a question.')
        return trimmed


def _selection_bindings(conn, *, actor_id, assessment_id, candidate_id):
    """Server-owned bindings for one selection, or a refusal.

    ``m2_qg_active_question.context_id`` is NOT NULL, and
    ``derive_objective_authority()`` returns ``context_id=None`` when it is not
    given one, so the context must come from a record. The record is
    ``m2_qg_authorizations``: the row that authorised the generation attempt
    which produced this candidate, reached through
    ``m2_qg_candidates.qg_authorization_id``. It carries the same seven bindings
    the selection table requires, so no value has to be invented or trusted.

    The candidate's columns and the authorization's columns are then required to
    agree. They were written by different statements, so a disagreement means the
    candidate is not the one that authorization produced -- which is exactly the
    case where a selection must not be committed.
    """
    row = conn.execute(text("""
        SELECT c.objective_id, c.confirmation_id, c.assessment_revision,
               c.owner_user_id, c.candidate_state, c.qg_authorization_id,
               r.decision              AS review_decision,
               a.context_id, a.context_packet_hash, a.source_fingerprint,
               a.objective_id          AS auth_objective_id,
               a.confirmation_id       AS auth_confirmation_id,
               a.assessment_revision   AS auth_revision,
               a.objective_decision_id AS auth_decision_id
          FROM public.m2_qg_candidates c
          LEFT JOIN public.m2_qg_authorizations a
                 ON a.authorization_id = c.qg_authorization_id
          LEFT JOIN public.m2_qg_candidate_reviews r
                 ON r.candidate_id = c.candidate_id AND r.reviewer_id = :actor
         WHERE c.candidate_id = :candidate
           AND c.assessment_id = :assessment
    """), {'candidate': str(candidate_id),
           'assessment': str(assessment_id),
           'actor': str(actor_id)}).mappings().first()

    if row is None:
        raise WorkflowHeld('QG_CANDIDATE_NOT_FOUND')
    if str(row['owner_user_id']) != str(actor_id):
        raise WorkflowHeld('QG_ACTIVE_QUESTION_OWNER_REQUIRED')
    if str(row['candidate_state'] or '') != 'VALIDATED':
        # VALIDATED is the technical gate, not the selection: an abstention has
        # no question, and a non-terminal state has not been judged yet.
        raise WorkflowHeld('QG_ACTIVE_QUESTION_CANDIDATE_NOT_VALIDATED')
    # Technical validation is not the owner's approval, and it must not stand in
    # for it. A candidate can be VALIDATED — structurally sound, semantically
    # clean, provenance intact — and still be one the owner has never accepted.
    # Selecting it would put an unapproved question into the questionnaire on
    # the strength of a machine check, which is the substitution this refusal
    # exists to prevent. `APPROVE_FOR_REVIEW` is the only decision that counts;
    # `REJECT` and `REQUEST_REVISION` do not, and neither does the absence of
    # any decision.
    if str(row['review_decision'] or '') != 'APPROVE_FOR_REVIEW':
        raise WorkflowHeld('QG_SELECTION_REQUIRES_APPROVAL')
    if row['qg_authorization_id'] is None or row['context_id'] is None:
        raise WorkflowHeld('QG_SELECTION_AUTHORIZATION_NOT_RECORDED')

    pairs = (
        ('objective_id', row['objective_id'], row['auth_objective_id']),
        ('confirmation_id', row['confirmation_id'], row['auth_confirmation_id']),
        ('assessment_revision', row['assessment_revision'], row['auth_revision']),
    )
    for name, mine, theirs in pairs:
        if str(mine) != str(theirs):
            raise WorkflowHeld('QG_SELECTION_BINDING_MISMATCH')

    return {
        'objective_id': str(row['objective_id']),
        'confirmation_id': row['confirmation_id'],
        'assessment_revision': int(row['assessment_revision']),
        'context_id': row['context_id'],
        'context_packet_hash': row['context_packet_hash'],
        'source_fingerprint': row['source_fingerprint'],
        'objective_decision_id': row['auth_decision_id'],
    }


@router.post('/assessments/{assessment_id}/qg-candidates/{candidate_id}/select',
             status_code=201)
def select_qg_candidate(
        assessment_id: UUID, candidate_id: UUID, payload: SelectionRequest,
        user: Owner, session: M2Session, response: Response):
    """Record the entrepreneur's explicit selection of one question (DD-186).

    Selection is a separate act from approval, but it is **not independent of
    it**: ``APPROVE_FOR_REVIEW`` is required first, and only this act puts the
    question in scope. The two were previously disconnected — a candidate could
    be selected on ``VALIDATED`` alone, so a technically sound but never-reviewed
    question could become the active question. Technical validation is a machine
    check; approval is the owner's decision; only the second may authorise the
    first. The database still allows exactly one live selection per additional
    objective.
    """
    response.headers.update(NO_STORE)
    engine = _engine(session)
    try:
        from sitewise.project1.qg_generation_eligibility import (
            derive_objective_authority,
        )
        from sitewise.project1 import qg_active_question as active_question

        with engine.connect() as conn:
            active_question.bind_actor(conn, user.user_id)
            bindings = _selection_bindings(
                conn, actor_id=user.user_id, assessment_id=assessment_id,
                candidate_id=candidate_id)

        objective_id = bindings['objective_id']
        if not objective_id.startswith(_PROPOSAL_PREFIX):
            # The cap is scoped to the additional-objective identity space.
            raise WorkflowHeld(
                'QG_ACTIVE_QUESTION_REQUIRES_ADDITIONAL_OBJECTIVE')

        # Re-verified here, not merely trusted from the candidate: the objective
        # may have been rejected, or the revision superseded, between generation
        # and selection. Read on its own connection, so this check cannot be
        # nested inside the transaction that writes the selection.
        authority = derive_objective_authority(
            engine, actor_id=user.user_id, assessment_id=assessment_id,
            proposal_id=UUID(objective_id[len(_PROPOSAL_PREFIX):]))

        if (str(authority['confirmation_id'])
                != str(bindings['confirmation_id'])
                or str(authority['source_fingerprint'])
                != str(bindings['source_fingerprint'])):
            raise WorkflowHeld('QG_SELECTION_BINDING_MISMATCH')

        with engine.begin() as conn:
            active_question.bind_actor(conn, user.user_id)
            return active_question.select(
                conn, assessment_id=assessment_id, objective_id=objective_id,
                candidate_id=candidate_id, actor_id=user.user_id,
                confirmation_id=bindings['confirmation_id'],
                assessment_revision=bindings['assessment_revision'],
                context_id=bindings['context_id'],
                context_packet_hash=bindings['context_packet_hash'],
                source_fingerprint=bindings['source_fingerprint'],
                rationale=payload.rationale,
                objective_decision_id=bindings['objective_decision_id'])
    except WorkflowHeld as exc:
        _raise_for(exc)


__all__ = ['router']
