"""Governed HTTP surface for adaptive routing designs: review, adoption, rules.

Scope
-----
This module exposes the *review and adoption* lifecycle, not the generation of
designs. Recording a candidate is deliberately **not** a route: an endpoint that
accepted a design from a caller would let anyone inject a rule into the review
queue, and the evidence for a candidate is a provider call made by the offline
harness under its own call identity. Persistence of candidates stays in
``routing_design_store.record_admitted``, called by the harness.

Nine operations
---------------
==============================================  ============================
``GET  …/candidates``                           the review queue
``GET  …/candidates/{candidate_id}``            one candidate in full
``POST …/candidates/{candidate_id}/review``     CANDIDATE → UNDER_REVIEW
``POST …/candidates/{candidate_id}/adopt``      UNDER_REVIEW → ADOPTED + rule
``POST …/candidates/{candidate_id}/reject``     → REJECTED
``POST …/candidates/{candidate_id}/withdraw``   → WITHDRAWN
``POST …/candidates/{candidate_id}/supersede``  → SUPERSEDED
``POST …/candidates/{candidate_id}/stale``      → STALE
``GET  …/rules``                                ACTIVE rules, with currentness
==============================================  ============================

A tenth, read-only operation, added for CP-ARD-36's corrected requirement:

``GET  …/designs``
    The individual Adaptive Questionnaire Design cards — one per design, with
    its title, objectives, questions, rule, contribution and limitation. It
    reads the CUST03 fixed core and the persisted records and composes nothing
    that is not in one of them.

What the caller may not decide
------------------------------
The request body carries a receipt, an expected revision and (for a fixture) a
test-only flag. It does not carry a status, an assessment id, a revision to bind
to, an objective, a question or a version. Every one of those is derived from
authoritative state by ``routing_design_binding``. A route that accepted a status
would be a way to adopt a model output by POSTing to it.

Two sessions, two principals
----------------------------
The ownership and revision facts live in ``public.m2_assessments``, which is
row-level-secured on ``project1.actor_id`` and therefore needs the owner-scoped
M2 session. The routing-design tables live in ``project1`` and are granted to the
application role. They are separate sessions on purpose: the M2 runtime role is
not given write access to routing designs, and the application role is not given
the ability to impersonate an actor.

Consequence, stated because it is real: the revision is read in one transaction
and the rule is written in another. If the assessment advances in between, the
rule is bound to a revision that has already moved — its fingerprint will not
match, ``is_current`` reports STALE, and it is never applied. That failure is
fail-closed and detectable, which is the correct trade for not holding a
transaction open across two principals.
"""
from __future__ import annotations

from typing import Annotated,Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from sitewise.db.m2_session import m2_session_for
from sitewise.db.routing_session import routing_session_for
from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
from sitewise.project1 import adaptive_design_cards as design_cards
from sitewise.project1 import routing_design_binding as binding_resolver
from sitewise.project1 import routing_design_store as store
from sitewise.project1.routing_design_context import question_fact_token
from sitewise.project1.contracts import WorkflowHeld

router = APIRouter()

Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]


def get_routing_db(user: Owner):
    try:
        with routing_session_for(user.user_id, write=True) as session:
            yield session
    except WorkflowHeld as exc:
        if str(exc).startswith('ROUTING_'):
            raise HTTPException(503, detail={'code':str(exc)}) from None
        raise
    except SQLAlchemyError:
        raise HTTPException(503, detail={'code':'ROUTING_STORAGE_UNAVAILABLE'}) from None


AppSession = Annotated[Session, Depends(get_routing_db)]

#: ``WorkflowHeld`` codes and the HTTP status each one means. Everything not
#: listed is a 409: the request was well formed, the lifecycle refused it. A 400
#: would tell the caller to change the request, and changing the request is
#: exactly what the safeguards are designed to make useless.
_STATUS_BY_CODE = {
    store.NOT_FOUND: 404,
    store.UNBOUND: 409,
}

#: Codes that mean "this is not yours". Reported as 404 rather than 403 so an
#: unauthorised caller cannot use the error to discover that a candidate exists.
_NOT_FOUND_CODES = frozenset({store.NOT_FOUND})

#: Every status a candidate may be in, for the queue filter.
_STATUSES = frozenset(store.STATUSES)


def _refused(code: str, status: int = 409) -> HTTPException:
    return HTTPException(status_code=status, detail={'code': code})


def _held(exc: WorkflowHeld) -> HTTPException:
    """Translate a lifecycle refusal into a governed HTTP response."""
    code = str(exc)
    status = _STATUS_BY_CODE.get(code, 409)
    if code in _NOT_FOUND_CODES:
        status = 404
    return _refused(code, status)


class ReviewRequest(BaseModel):
    """Evidence that a named reviewer looked at the candidate."""

    model_config = ConfigDict(extra='forbid')

    receipt: str = Field(min_length=store.MIN_RECEIPT_LENGTH, max_length=200)
    semantic_verdict: Literal['VALID','INVALID','UNRESOLVED'] | None = None


class AdoptionRequest(BaseModel):
    """The reviewer's decision. Note what is *absent*: no status, no binding."""

    model_config = ConfigDict(extra='forbid')

    expected_revision: int = Field(ge=0)
    receipt: str = Field(min_length=store.MIN_RECEIPT_LENGTH, max_length=200)
    test_only: bool = False
    #: The active rule this adoption replaces, when one already holds the
    #: one-active-rule-per-question slot. The store supersedes that exact rule in
    #: the same transaction; naming a different rule is refused rather than
    #: treated as permission to ignore the index. Exposed here because a
    #: confirmed-pool change leaves the predecessor rule ACTIVE but unreachable,
    #: and without this an otherwise valid replacement could never be adopted.
    replaces: UUID | None = None


class TransitionRequest(BaseModel):
    """Evidence for a terminal transition (reject, withdraw, supersede, stale)."""

    model_config = ConfigDict(extra='forbid')

    receipt: str = Field(min_length=store.MIN_RECEIPT_LENGTH, max_length=200)


def _owned_assessment(user: AuthenticatedUser, assessment_id: UUID) -> dict:
    """Read the assessment through the owner-scoped M2 session.

    Returns the row, or raises 404. The explicit ownership comparison is a second
    check behind RLS, so a policy change cannot silently widen the read.
    """
    with m2_session_for(user.user_id) as session:
        assessment = binding_resolver.load_assessment(
            session, assessment_id=assessment_id, owner_user_id=user.user_id)
    if assessment is None:
        raise _refused('RD_ASSESSMENT_NOT_FOUND', 404)
    return assessment


def _candidate(session: Session, *, assessment_id: UUID, candidate_id: UUID) -> dict:
    """One candidate, scoped to the assessment named in the path.

    A candidate bound to a different assessment is reported as not found. That is
    the cross-assessment isolation check: without it, a caller who owns *any*
    assessment could adopt a design belonging to someone else's by naming their
    own assessment in the path.
    """
    row = session.execute(
        text("""
            SELECT * FROM project1.routing_design_candidates
             WHERE id = CAST(:id AS uuid)
        """), {'id': str(candidate_id)}).mappings().first()
    if row is None:
        raise _refused('RD_CANDIDATE_NOT_FOUND', 404)
    row = dict(row)
    if row.get('assessment_id') is None:
        raise _refused(store.UNBOUND, 409)
    if str(row['assessment_id']) != str(assessment_id):
        raise _refused('RD_CANDIDATE_NOT_FOUND', 404)
    return row


def _transition(session: Session, fn, candidate_id: UUID, *, actor: str,
                receipt: str) -> dict:
    """Run one lifecycle transition, translating a refusal to HTTP."""
    try:
        fn(session, str(candidate_id), actor=actor, receipt=receipt)
        session.commit()
    except WorkflowHeld as exc:
        session.rollback()
        raise _held(exc) from None
    return {'candidate_id': str(candidate_id), 'status': _current_status(session, candidate_id)}


def _current_status(session: Session, candidate_id: UUID) -> str:
    return session.execute(
        text('SELECT status FROM project1.routing_design_candidates '
             'WHERE id = CAST(:id AS uuid)'),
        {'id': str(candidate_id)}).scalar_one()


def _answer_option_labels(session: Session, assessment_id: UUID) -> dict:
    """Authoritative option labels, keyed by question id and by question version.

    A resolved routing condition names a source question and the exact answer
    codes it triggers on. The codes are what the engine evaluates; the label is
    what a reader needs. Both come from the same stored question version, so the
    label can never describe a different wording than the code was reviewed
    against.
    """
    rows = session.execute(
        text("""
            SELECT question_row_id, question_sha256, question_json
              FROM public.m2_qg_v7_questions
             WHERE assessment_id = CAST(:assessment_id AS uuid)
               AND state <> 'REJECTED'
        """), {'assessment_id': str(assessment_id)}).mappings().all()
    by_question: dict[str, dict] = {}
    by_version: dict[str, dict] = {}
    for row in rows:
        body = row['question_json'] or {}
        labels = {str(o.get('code')): str(o.get('label') or '')
                  for o in (body.get('options') or []) if isinstance(o, dict)}
        if not labels:
            continue
        by_question['v7:' + str(row['question_row_id'])] = labels
        by_question[str(row['question_row_id'])] = labels
        if row['question_sha256']:
            by_version[str(row['question_sha256'])] = labels
    return {'by_question': by_question, 'by_version': by_version}


def _annotate_conditions(conditions, labels: dict):
    """Add the resolved label beside each condition value, never replacing it."""
    if not isinstance(conditions, list):
        return conditions
    out = []
    for condition in conditions:
        if not isinstance(condition, dict):
            out.append(condition)
            continue
        annotated = dict(condition)
        source = str(condition.get('source_ref') or '')
        codes = labels['by_question'].get(source)
        basis = 'CONFIRMED_QUESTION'
        if codes is None:
            codes = labels['by_version'].get(source)
            basis = 'CONFIRMED_QUESTION_VERSION'
        codes = codes or {}
        values = [str(v) for v in (condition.get('values') or [])]
        resolved = [{'code': code, 'label': codes[code]} for code in values if code in codes]
        if resolved:
            annotated['value_labels'] = resolved
            annotated['label_basis'] = basis
        out.append(annotated)
    return out


# ---------------------------------------------------------------------------
# Reads
# ---------------------------------------------------------------------------

@router.get('/assessments/{assessment_id}/candidates')
def list_candidates(
        assessment_id: UUID,
        user: Owner,
        session: AppSession,
        response: Response,
        status: Annotated[str | None, Query()] = None,
) -> dict:
    """The review queue for one assessment.

    Returns lifecycle state and the semantic finding, not the model's prose. The
    queue is for deciding *what to look at*, and a list is the wrong place to put
    five paragraphs per row.
    """
    response.headers['Cache-Control'] = 'no-store'
    _owned_assessment(user, assessment_id)

    if status is not None and status not in _STATUSES:
        raise _refused('RD_STATUS_UNKNOWN', 400)

    rows = session.execute(
        text("""
            SELECT id, candidate_id, call_id, configuration_id, decision, status,
                   semantic_state, reference_rule_id, reference_outcome,
                   reference_match, question_id, question_version, objective_id,
                   context_digest, payload->>'abstention_code' AS abstention_code,
                   created_at
              FROM project1.routing_design_candidates
             WHERE assessment_id = CAST(:assessment_id AS uuid)
               AND (:status IS NULL OR status = :status)
             ORDER BY created_at, candidate_id
        """), {'assessment_id': str(assessment_id), 'status': status}).mappings().all()

    return {
        'assessment_id': str(assessment_id),
        'candidates': [dict(r) for r in rows],
        'counts': _counts(rows),
        # Stated in every response because it is the one thing a reader of a
        # review queue must not assume.
        'adoption_is_automatic': False,
    }


def _counts(rows) -> dict:
    tally: dict[str, int] = {}
    for row in rows:
        tally[row['status']] = tally.get(row['status'], 0) + 1
    return tally


@router.get('/assessments/{assessment_id}/candidates/{candidate_id}')
def candidate_detail(
        assessment_id: UUID,
        candidate_id: UUID,
        user: Owner,
        session: AppSession,
        response: Response,
) -> dict:
    """One candidate, including the findings that decided its fate.

    The presentation prose is included because a reviewer needs it to judge the
    design. The raw provider response is not: it is the harness's evidence, it is
    not needed to decide, and reproducing it here would make the review surface a
    second copy of the transcript.
    """
    response.headers['Cache-Control'] = 'no-store'
    _owned_assessment(user, assessment_id)
    row = _candidate(session, assessment_id=assessment_id, candidate_id=candidate_id)

    events = store.events_for(session, str(candidate_id))
    return {
        'id': str(row['id']),
        'candidate_id': row['candidate_id'],
        'call_id': row['call_id'],
        'configuration_id': row['configuration_id'],
        'decision': row['decision'],
        'status': row['status'],
        'semantic_state': row['semantic_state'],
        'presentation': row['presentation'],
        # Codes stay authoritative; the label is added beside each resolved code
        # from the same confirmed question version, so the review surface can say
        # "Dine in at the outlet" without changing what the engine evaluates.
        'conditions': _annotate_conditions(row['conditions'],
                                           _answer_option_labels(session, assessment_id)),
        'logical_operator': row['logical_operator'],
        'routing_effects': row['routing_effects'],
        'validation_findings': row['validation_findings'],
        'reference': {
            'rule_id': row['reference_rule_id'],
            'outcome': row['reference_outcome'],
            'qualified': row['reference_match'],
        },
        'provenance': {
            'prompt_version': row['prompt_version'],
            'prompt_fingerprint': row['prompt_fingerprint'],
            'contract_version': row['contract_version'],
            'context_digest': row['context_digest'],
            'request_sha256': row['request_sha256'],
        },
        'binding': {
            'assessment_id': str(row['assessment_id']),
            'assessment_revision': row['assessment_revision'],
            'business_context_id': row['business_context_id'],
            'objective_id': row['objective_id'],
            'question_id': row['question_id'],
            'question_version': row['question_version'],
        },
        'history': [{'from': e['from_status'], 'to': e['to_status'],
                     'actor': e['actor'], 'receipt': e['receipt'],
                     'at': e['created_at']} for e in events],
    }


@router.get('/assessments/{assessment_id}/rules')
def active_rules(
        assessment_id: UUID,
        user: Owner,
        session: AppSession,
        response: Response,
        include_test_only: Annotated[bool, Query()] = False,
) -> dict:
    """ACTIVE rules for this assessment, each with a currentness verdict.

    ``current`` is computed here, not stored: a rule is current when its recorded
    ``binding_fingerprint`` still matches what the assessment looks like now. The
    report card (CP-ARD-36) reads this and nothing else, so a stale rule cannot be
    displayed as applied.

    TEST ONLY rules are excluded unless asked for, and are labelled when they are.
    """
    response.headers['Cache-Control'] = 'no-store'
    assessment = _owned_assessment(user, assessment_id)

    rules = store.active_rules(session, str(assessment_id),
                              include_test_only=include_test_only)
    with m2_session_for(user.user_id) as m2:
        context = binding_resolver.current_context(
            m2, assessment_id=assessment_id, revision=assessment['revision'])

    out = []
    for rule in rules:
        expected = store.binding_fingerprint(
            conditions=rule['conditions'],
            operator=rule['logical_operator'],
            effects=_effects_from_rule(rule),
            binding={
                'assessment_id': str(assessment_id),
                'assessment_revision': assessment['revision'],
                'business_context_id': (str(context['context_id'])
                                        if context else None),
                'objective_id': rule['objective_id'],
                'question_id': rule['question_id'],
                'question_version': rule['question_version'],
            },
            stimulus_versions=rule['stimulus_versions'],
        )
        out.append({
            'rule_id': str(rule['id']),
            'question_id': rule['question_id'],
            'objective_id': rule['objective_id'],
            'question_version': rule['question_version'],
            'effect': rule['effect'],
            'conditions': rule['conditions'],
            'logical_operator': rule['logical_operator'],
            'measurement_implications': rule['measurement_implications'],
            'assessment_revision': rule['assessment_revision'],
            'adopted_by': rule['adopted_by'],
            'adopted_at': rule['adopted_at'],
            'is_test_only': rule['is_test_only'],
            'current': store.is_current(rule, expected_fingerprint=expected),
        })

    return {
        'assessment_id': str(assessment_id),
        'assessment_revision': assessment['revision'],
        'rules': out,
        'has_adopted_rule': any(not r['is_test_only'] for r in out),
    }


@router.get('/assessments/{assessment_id}/designs')
def designs(
        assessment_id: UUID,
        user: Owner,
        session: AppSession,
        response: Response,
) -> dict:
    """The individual Adaptive Questionnaire Design cards for the report.

    One record per design, each carrying the six fields the report needs: title,
    related research objectives, related questions, the adaptive rule, the
    research contribution and the research limitation. Two governed sources feed
    it — the CUST03 fixed core and the persisted routing-design records — and
    neither is re-stated here; see ``adaptive_design_cards`` for where each field
    comes from and why the rule is rendered from predicate clauses.

    ``current`` is computed with the same binding and fingerprint as
    ``GET …/rules``, so a design cannot be shown as applied here while the rules
    read reports it stale. The fingerprint is computed once per rule and passed
    down rather than recomputed in the card composer: a second implementation of
    currentness would be a second answer to the same question.
    """
    response.headers['Cache-Control'] = 'no-store'
    assessment = _owned_assessment(user, assessment_id)

    with m2_session_for(user.user_id) as m2:
        context = binding_resolver.current_context(
            m2, assessment_id=assessment_id, revision=assessment['revision'])

    rules = store.active_rules(session, str(assessment_id), include_test_only=True)
    expected = {
        str(rule['id']): store.binding_fingerprint(
            conditions=rule['conditions'],
            operator=rule['logical_operator'],
            effects=_effects_from_rule(rule),
            binding={
                'assessment_id': str(assessment_id),
                'assessment_revision': assessment['revision'],
                'business_context_id': (str(context['context_id'])
                                        if context else None),
                'objective_id': rule['objective_id'],
                'question_id': rule['question_id'],
                'question_version': rule['question_version'],
            },
            stimulus_versions=rule['stimulus_versions'],
        )
        for rule in rules
    }

    def is_current(row) -> bool:
        wanted = expected.get(str(row['id']))
        if wanted is None:
            return False
        return store.is_current(
            {'binding_fingerprint': row['binding_fingerprint']},
            expected_fingerprint=wanted)

    try:
        from sitewise.project1.qg_v7_store import read as question_read
        from sitewise.db.m2_session import get_m2_engine
        questions=question_read(get_m2_engine(),actor_id=user.user_id,assessment_id=assessment_id)['questions']
        by_id={'v7:'+str(q['question_row_id']):q for q in questions}
        # The confirmed-pool codebook, keyed by the same fact tokens the
        # routing context mints (question_fact_token). This lets each design
        # card carry its conditions resolved to the exact answer-option code
        # the runtime compares — read-only pattern evidence, never an
        # applicability verdict of its own.
        fact_codes={}
        for qid,q in by_id.items():
            fact_codes[question_fact_token(qid)]={'question_id':qid,
                'codes':[str(o.get('code')) for o in (q['question_json'].get('options') or [])]}
        # Two governed catalogues, merged rather than chosen between. The
        # measurement-plan index knows the facts a plan declares; the compiled
        # design knows the facts this assessment's rules were actually bound
        # against, whose ids are pool-fingerprint scoped. Without the second
        # one a rule gated by a design-scoped derived fact resolves to an
        # unattributable OTHER_FACT and P02 under-reports (DEF-01). The read is
        # best-effort on purpose: the design cards must still render when the
        # pool is not currently compilable, and a card that cannot attribute a
        # fact is honest about it rather than wrong about it.
        derived_facts=design_cards.derived_fact_index()
        pool_digest=None
        try:
            from sitewise.services.confirmed_routing_policy import assemble
            from sitewise.db.m2_session import get_m2_engine
            bundle=(assemble(session, get_m2_engine(), actor_id=user.user_id,
                assessment_id=assessment_id,
                expected_revision=assessment['revision'],
                include_execution_policy=False).get('bundle') or {})
            pool_digest=bundle.get('context_digest')
            derived_facts={**derived_facts,
                **design_cards.derived_fact_index_from_design(bundle.get('design'))}
        except Exception:  # noqa: BLE001 - pattern evidence degrades, cards do not
            pass
        result=design_cards.compose(
            session, assessment_id=str(assessment_id),
            revision=assessment['revision'],
            context_id=str(context['context_id']) if context else None,
            is_current=is_current, fact_codes=fact_codes,
            # Both catalogues, keyed by fact id. A rule gated by a derived
            # applicability fact therefore carries the prerequisite question and
            # the TRUE codes it projects, instead of an unattributable
            # OTHER_FACT that no pattern could read.
            derived_facts=derived_facts,
            # Pin the review-candidate read to the confirmed pool, so a
            # superseded pool's candidates cannot be presented as current.
            context_digest=pool_digest)
        dynamic=any(any(q in by_id for q in card['questions']) for card in result['designs'])
        if dynamic:
            result['designs']=[c for c in result['designs'] if c['kind']!='FIXED_CORE']
            result['counts']['fixed_core']=0
        for card in result['designs']:
            card['question_details']=[{'question_id':qid,'wording':by_id[qid]['question_json']['stem'],
                'options':by_id[qid]['question_json']['options'],'question_version':by_id[qid]['question_sha256']}
                for qid in card['questions'] if qid in by_id]
        return result
    except design_cards.CardRefused as exc:
        # A governed source that cannot be rendered without inventing something
        # is a refusal, not an empty card: an absent design must not be silent.
        raise _refused(exc.code, 503) from None


def _effects_from_rule(rule: dict) -> list:
    """The rule's effect, expressed in the shape the fingerprint hashes.

    The rule row stores one ``effect`` for one question, while the fingerprint is
    taken over the candidate's ``routing_effects`` list. Reconstructing the list
    from the row — rather than storing a second copy — keeps the fingerprint a
    function of what is actually on the rule.
    """
    return [{'question_id': rule['question_id'], 'effect': rule['effect']}]


# ---------------------------------------------------------------------------
# Transitions
# ---------------------------------------------------------------------------

@router.post('/assessments/{assessment_id}/candidates/{candidate_id}/review')
def begin_review(
        assessment_id: UUID,
        candidate_id: UUID,
        body: ReviewRequest,
        user: Owner,
        session: AppSession,
) -> dict:
    """CANDIDATE → UNDER_REVIEW. The act that makes adoption reachable."""
    _owned_assessment(user, assessment_id)
    _candidate(session, assessment_id=assessment_id, candidate_id=candidate_id)
    try:
        store.begin_review(session,str(candidate_id),actor=f'user:{user.user_id}',
            receipt=body.receipt,semantic_verdict=body.semantic_verdict)
        session.commit()
    except WorkflowHeld as exc:session.rollback();raise _held(exc) from None
    return {'candidate_id':str(candidate_id),'status':_current_status(session,candidate_id)}


@router.post('/assessments/{assessment_id}/candidates/{candidate_id}/adopt')
def adopt(
        assessment_id: UUID,
        candidate_id: UUID,
        body: AdoptionRequest,
        user: Owner,
        session: AppSession,
) -> dict:
    """UNDER_REVIEW → ADOPTED, and create the rule the engine reads.

    The binding is resolved here. ``expected_revision`` is the caller's claim
    about which revision they reviewed; it is compared against the server's own
    read, and a disagreement is refused rather than resolved in the caller's
    favour. A reviewer who looked at revision 42 has not reviewed revision 43.
    """
    assessment = _owned_assessment(user, assessment_id)
    candidate = _candidate(session, assessment_id=assessment_id,
                           candidate_id=candidate_id)

    if body.expected_revision != assessment['revision']:
        raise _refused('RD_REVISION_STALE')

    with m2_session_for(user.user_id) as m2:
        binding = binding_resolver.resolve(
            m2, assessment=assessment, candidate=candidate)
    missing = binding_resolver.unresolved(binding)
    if missing:
        raise _refused(missing)

    # Reject unsupported whole-pool conditions before recording adoption. The
    # current owner-bound pool is the fact/code authority, not candidate prose.
    if str(binding.get('question_id') or '').startswith('v7:'):
        from sitewise.services.confirmed_routing_policy import _pool
        from sitewise.db.m2_session import get_m2_engine
        from sitewise.project1.routing_design_contract import validate_design_candidate
        try:
            context,_=_pool(get_m2_engine(),user.user_id,assessment_id,body.expected_revision)
            if candidate['context_digest']!=context.digest():
                raise WorkflowHeld('RD_BINDING_CONFIRMED_POOL_STALE')
            validate_design_candidate(candidate['payload'],context)
        except WorkflowHeld as exc:
            raise _held(exc) from None
    try:
        result = store.adopt(
            session, str(candidate_id),
            actor=f'user:{user.user_id}',
            receipt=body.receipt,
            binding=binding,
            stimulus_versions=binding_resolver.stimulus_versions(candidate),
            test_only=body.test_only,
            replaces=str(body.replaces) if body.replaces else None,
        )
        session.commit()
    except WorkflowHeld as exc:
        session.rollback()
        raise _held(exc) from None

    return {
        'candidate_id': str(candidate_id),
        'rule_id': result['rule_id'],
        'status': store.STATUS_ADOPTED,
        'binding': binding,
        'test_only': body.test_only,
    }


def _terminal(name: str, fn) -> None:
    """Register one terminal transition. They differ only in the store function."""

    @router.post(f'/assessments/{{assessment_id}}/candidates/{{candidate_id}}/{name}',
                 name=f'candidate_{name}')
    def _route(assessment_id: UUID, candidate_id: UUID, body: TransitionRequest,
               user: Owner, session: AppSession) -> dict:
        _owned_assessment(user, assessment_id)
        _candidate(session, assessment_id=assessment_id, candidate_id=candidate_id)
        return _transition(session, fn, candidate_id,
                           actor=f'user:{user.user_id}', receipt=body.receipt)


_terminal('reject', store.reject)
_terminal('withdraw', store.withdraw)
_terminal('supersede', store.supersede)
_terminal('stale', store.mark_stale)


@router.get('/assessments/{assessment_id}/confirmed-pool-input')
def confirmed_pool_input(assessment_id: UUID,user: Owner,response: Response,
                         expected_revision: int | None = None):
    """Prepare the entire current pool; never generate, adopt or publish."""
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.routing_pool_integration import prepare
    response.headers['Cache-Control']='no-store'
    _owned_assessment(user,assessment_id)
    try:
        return prepare(get_m2_engine(),actor_id=user.user_id,assessment_id=assessment_id,
                       expected_revision=expected_revision)
    except WorkflowHeld as exc:
        raise _held(exc) from None


class PoolExecutionConsentRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    manifest_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    granted: bool
    request_id: UUID


@router.get('/assessments/{assessment_id}/confirmed-pool-execution')
def pool_execution_preview(assessment_id: UUID,user: Owner,response: Response,expected_revision: int):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.routing_pool_integration import execution_preview
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try: return execution_preview(get_m2_engine(),actor_id=user.user_id,
        assessment_id=assessment_id,expected_revision=expected_revision)
    except WorkflowHeld as exc: raise _held(exc) from None


@router.get('/assessments/{assessment_id}/confirmed-pool-execution/authorization')
def pool_execution_authorization(assessment_id: UUID,user: Owner,response: Response,
                                 expected_revision: int | None = None):
    """The owner's still-executable grant, so a reload does not lose it.

    Read-only: it dispatches nothing, grants nothing and creates no attempt. It
    exists because the grant's only client-side handle used to be an in-memory
    identifier, so refreshing the page silently discarded a permission the
    backend still held — and the pool then refused a replacement, because the
    live grant made the execution look already in progress.

    Declared before ``…/confirmed-pool-execution/{authorization_id}`` so the
    literal segment is matched as a route rather than parsed as a UUID.
    """
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.routing_pool_integration import authorization_recovery
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try: return authorization_recovery(get_m2_engine(),actor_id=user.user_id,
        assessment_id=assessment_id,expected_revision=expected_revision)
    except WorkflowHeld as exc: raise _held(exc) from None


@router.post('/assessments/{assessment_id}/confirmed-pool-execution/consent')
def pool_execution_consent(assessment_id: UUID,body: PoolExecutionConsentRequest,user: Owner,response: Response):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.routing_pool_integration import grant_execution
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try: return grant_execution(get_m2_engine(),actor_id=user.user_id,
        assessment_id=assessment_id,**body.model_dump())
    except WorkflowHeld as exc: raise _held(exc) from None


@router.post('/assessments/{assessment_id}/confirmed-pool-execution/{authorization_id}')
def pool_execution(assessment_id: UUID,authorization_id: UUID,user: Owner,
                   session: AppSession,response: Response):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.routing_pool_integration import execute
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try:
        record=execute(get_m2_engine(),actor_id=user.user_id,assessment_id=assessment_id,
                       authorization_id=authorization_id)
        ids=store.record_admitted(session,record)
        session.commit()
        return {**record,'persisted_candidate_ids':ids}
    except WorkflowHeld as exc:
        session.rollback();raise _held(exc) from None


@router.get('/assessments/{assessment_id}/confirmed-pool-execution/{authorization_id}')
def pool_execution_result(assessment_id: UUID,authorization_id: UUID,user: Owner,response: Response):
    from sitewise.services.routing_pool_integration import execution_readback
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try: return execution_readback(actor_id=user.user_id,assessment_id=assessment_id,
                                   authorization_id=authorization_id)
    except WorkflowHeld as exc: raise _held(exc) from None


@router.post('/assessments/{assessment_id}/candidates/{candidate_id}/confirm-independent')
def confirm_independent_question(assessment_id: UUID,candidate_id: UUID,body: AdoptionRequest,
                                 user: Owner,session: AppSession,response: Response):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.confirmed_routing_policy import confirm_independent
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    if body.test_only:raise _refused('RD_INDEPENDENCE_REQUIRES_CURRENT_OWNER_POOL')
    try:
        result=confirm_independent(session,get_m2_engine(),actor_id=user.user_id,
            assessment_id=assessment_id,candidate_id=candidate_id,
            expected_revision=body.expected_revision,receipt=body.receipt)
        session.commit();return result
    except WorkflowHeld as exc:session.rollback();raise _held(exc) from None


@router.get('/assessments/{assessment_id}/confirmed-pool-policy')
def confirmed_pool_policy(assessment_id: UUID,expected_revision: int,user: Owner,
                          session: AppSession,response: Response):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.confirmed_routing_policy import assemble
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try:return assemble(session,get_m2_engine(),actor_id=user.user_id,
        assessment_id=assessment_id,expected_revision=expected_revision)
    except WorkflowHeld as exc:raise _held(exc) from None


@router.get('/assessments/{assessment_id}/execution-contract')
def execution_contract(assessment_id: UUID,expected_revision: int,user: Owner,
                       session: AppSession,response: Response):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.confirmed_routing_policy import execution_contract_readiness
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try:return execution_contract_readiness(session,get_m2_engine(),actor_id=user.user_id,
        assessment_id=assessment_id,expected_revision=expected_revision)
    except WorkflowHeld as exc:raise _held(exc) from None


@router.get('/assessments/{assessment_id}/execution-policy/draft')
def execution_policy_draft(assessment_id: UUID,expected_revision: int,user: Owner,
                           session: AppSession,response: Response):
    """Derive the exact reviewable EGD-CS policy for the current pool.

    Read-only: it never writes an event, adopts a policy or calls a model.
    The owner must still prepare and adopt the returned manifest explicitly.
    """
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.confirmed_routing_policy import derive_default_execution_policy
    _owned_assessment(user,assessment_id);response.headers['Cache-Control']='no-store'
    try:
        return derive_default_execution_policy(session,get_m2_engine(),actor_id=user.user_id,
            assessment_id=assessment_id,expected_revision=expected_revision)
    except WorkflowHeld as exc:raise _held(exc) from None


class ExecutionPolicyPreparation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    policy: dict
    terminal_policies: list[dict] = Field(default_factory=list)
    receipt: str = Field(min_length=8,max_length=200)


class ExecutionPolicyAdoption(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    manifest_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    approve_evidence_catalogue: bool = False
    receipt: str = Field(min_length=8,max_length=200)


@router.post('/assessments/{assessment_id}/execution-policy/prepare')
def prepare_execution_policy(assessment_id: UUID,body: ExecutionPolicyPreparation,user: Owner,session: AppSession):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.confirmed_routing_policy import prepare_execution_policy as prepare
    _owned_assessment(user,assessment_id)
    try:
        result=prepare(session,get_m2_engine(),actor_id=user.user_id,assessment_id=assessment_id,
            expected_revision=body.expected_revision,policy=body.policy,terminal_policies=body.terminal_policies,receipt=body.receipt)
        session.commit();return result
    except WorkflowHeld as exc:session.rollback();raise _held(exc) from None


@router.post('/assessments/{assessment_id}/execution-policy/adopt')
def adopt_execution_policy(assessment_id: UUID,body: ExecutionPolicyAdoption,user: Owner,session: AppSession):
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.services.confirmed_routing_policy import adopt_execution_policy as adopt
    _owned_assessment(user,assessment_id)
    try:
        result=adopt(session,get_m2_engine(),actor_id=user.user_id,assessment_id=assessment_id,
            expected_revision=body.expected_revision,manifest_sha256=body.manifest_sha256,
            approve_evidence_catalogue=body.approve_evidence_catalogue,receipt=body.receipt)
        session.commit();return result
    except WorkflowHeld as exc:session.rollback();raise _held(exc) from None
