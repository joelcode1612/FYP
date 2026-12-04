"""Governed HTTP surface for owner-bound BDJ objective proposals.

Composition
-----------
Execution here **dispatches to TokenHarbour**, the adopted cloud provider. This
module composes the unchanged governed machinery around the real adapter:

* ``TokenHarbor`` performs the dispatch. The credential comes from
  ``settings.tokenharbor_api_key`` and is not caller-selectable;
* ``ObjectiveSimulationDisclosure.for_tokenharbour`` fails closed on any stage,
  model, endpoint, schema version, source fingerprint or context binding other
  than the exact cloud composition built for this one execution;
* ``PostgresAttemptLedger`` still reserves the attempt *before* the call and
  writes an append-only receipt after it, so a failed or unknown-outcome
  dispatch is recorded rather than hidden;
* ``validate_objective_proposal`` and ``bind_to_business_context`` still run
  unchanged, so a model answer cannot bypass the candidate contract;
* rows are persisted with ``execution_mode='LIVE'`` together with the requested
  and returned model, so no later reader can mistake them for a fixture.

Owner decision (2026-11-23)
---------------------------
This route previously composed an in-process simulator that never opened a
socket, on the grounds that neither the ``SyntheticBdjDisclosure`` packet
authorisation nor the real-data authorisation row authorised disclosing this
source to a cloud model. The repository owner has since directed that the
objective route use TokenHarbour outright; that direction is recorded here
rather than silently encoded. The simulator is retained in
``objective_simulation`` for offline verification and the test suite, but it is
no longer reachable from this route. Consequence: with no provider key
configured (``TOKENHARBOR_API_KEY`` unset), the route fails closed with
``PROVIDER_NOT_CONFIGURED`` rather than falling back to the simulator.

Two database principals, two engines
------------------------------------
Proposal/decision rows live in ``public`` beside the other ``m2_*`` tables and
are granted to ``p1_m2_runtime``; the append-only attempt ledger lives in
``project1_ai`` and executes as ``p1ai_runtime``. They are deliberately not the
same login, so this module takes one engine per concern and guards each.

Approval is not admission
-------------------------
``POST …/{proposal_id}/decision`` records the entrepreneur's own decision. An
APPROVED decision is preserved verbatim, but it does **not** authorise QJ or QG:
``confirm_objective(origin='BDJ')`` still refuses with
``M2_UNCERTAINTY_LINK_REQUIRED``. That is reported as a distinct ``HELD``
admission state — never as an admission, and never by inventing an uncertainty
link.

Target scope
------------
The storage and ledger guards are pinned to the disposable cluster authorised
for this checkpoint. A production cutover is a separate, owner-approved change;
it is not obtained by loosening these constants here.
"""
from typing import Annotated, Callable, Literal
from uuid import UUID, uuid4

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.engine import make_url

from sitewise.core.config import (
    provider_timeout_seconds, selected_bdj_contract, settings,
    tokenharbor_available)
from sitewise.core.exceptions import ConflictError, NotFoundError
from sitewise.dependencies import (
    AuthenticatedUser, get_persisted_business_context_service, require_entrepreneur)
from sitewise.db.m2_session import get_bcb_engine, m2_session_for
from sitewise.project1.contracts import WorkflowHeld, no_authority
from sitewise.project1 import proposal_target_policy
#: Captured at import time on purpose. The cloud-dispatch requirement is bound
#: to the *real* adapter class; if this were resolved lazily, a substituted
#: adapter (the offline test double) would redefine the very symbol the check
#: depends on and could switch the requirement off.
from sitewise.project1.provider import TokenHarbor as CloudTokenHarbor
from sitewise.modules.decision_engine.domain.m2_rules import M2ValidationError
from sitewise.services.persisted_business_context_service import ContextOperationHeld
from sitewise.services.ports.business_context_store_port import ContextActor
from sitewise.domain import rbac

router = APIRouter()
Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]

#: Conflict/refusal logger for the objective-proposal surface. Every refusal
#: carries its structured code, the request identities and the server-observed
#: facts an operator needs to name the failed prerequisite. Values logged here
#: are UUIDs, revision integers and stable reason tokens only — never
#: credentials, never declaration content, never packet fragments.
logger = logging.getLogger('sitewise.objective_proposals')

#: Approved isolated targets and the principals allowed there.
#:
#: DD-006 was a single literal ``(database, port)`` pair, so the checkpoint could
#: not run against the PG18 cluster the rest of the application uses. The
#: allowlist lives in ``proposal_target_policy`` and is imported — never copied —
#: so the route guard and the persistence adapter cannot drift apart again, and
#: no environment variable can widen it.
APPROVED_TARGETS = proposal_target_policy.APPROVED_TARGETS
TARGET_HOSTS = proposal_target_policy.TARGET_HOSTS
#: Never allowlisted, and checked *before* the allowlist so that a later edit
#: which adds one of these names fails loudly instead of silently authorising it.
PROTECTED_DATABASES = proposal_target_policy.PROTECTED_DATABASES
#: The restricted principal that owns the proposal/decision grants.
PROPOSAL_PRINCIPAL = proposal_target_policy.PROPOSAL_PRINCIPAL
#: Adapter label persisted in ``m2_bdj_objective_proposals.model_provider``. It
#: names the adapter, not the model; the model ids are stored in their own
#: columns so a reader can tell which model was requested from which answered.
PROVIDER_NAME = 'tokenharbor'


class ProposalRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0, strict=True)
    context_id: UUID


class EvaluationRequest(ProposalRequest):
    """A dispatch request, which may name a registered objective arm.

    Kept separate from ``ProposalRequest`` rather than added to it, so a
    decision or an admission cannot carry a prompt key: those routes act on an
    existing proposal and selecting a prompt there would be meaningless, and
    ``extra='forbid'`` then refuses the field instead of ignoring it.

    ``prompt_key`` is validated by ``prompts.resolve_objective_arm``, not by the
    schema. A ``Literal`` here would hard-code the two arm spellings into the
    HTTP contract, so registering a third arm would require an API change; the
    registry is the authority and the refusal carries a named code.
    """

    prompt_key: str | None = Field(default=None, max_length=64)


class DecisionRequest(ProposalRequest):
    decision: Literal['APPROVED', 'REJECTED']
    note: str | None = Field(default=None, max_length=500)


class AdmissionRequest(ProposalRequest):
    """Admission asks one question the decision does not.

    ``objective_id`` is optional because the policy can usually derive the fixed
    objective from the cited declarations. When the owner names it explicitly,
    the policy must agree — a contradiction is refused, never overridden.
    """
    objective_id: Literal['O1', 'O2', 'O3', 'O4', 'O5', 'O6'] | None = None


def get_objective_source_db(user: Owner):
    """Owner-bound source session; RLS actor binding is transaction-local."""
    with m2_session_for(user.user_id) as session:
        yield session


SourceDatabase = Annotated[object, Depends(get_objective_source_db)]


def get_workflow_packet_source() -> Callable:
    """Resolve the shared source projector lazily to avoid a router import cycle."""
    from sitewise.api.v1.project1_workflow import source
    return source


PacketSource = Annotated[Callable, Depends(get_workflow_packet_source)]


def get_objective_context_service(
        service: Annotated[object, Depends(get_persisted_business_context_service)]):
    """Require a verified persisted business context.

    The service MUST be injected, not constructed here: its own
    ``resolver_factory`` parameter defaults to a ``Depends`` marker, so calling
    ``get_persisted_business_context_service()`` directly leaves that marker in
    place and every read fails with "'Depends' object is not callable" (observed
    as BDJ_OBJECTIVE_CONTEXT_UNAVAILABLE on the first live request).

    There is no persistence switch: BCB storage is always operational, and its
    safety is the restricted M2 principal and owner-scoped RLS, not a flag.
    """
    return service


ContextService = Annotated[object, Depends(get_objective_context_service)]


def get_proposal_storage_engine():
    """Proposal rows are ``public.m2_*`` rows: they need the M2 principal.

    Deliberately not the ``project1_ai`` runtime engine — that login executes as
    ``p1ai_runtime``, which is refused on these tables (proved in Gate A).
    """
    try:
        return get_bcb_engine()
    except Exception:
        raise _refused('PROPOSAL_STORAGE_NOT_CONFIGURED', 503,
                       'Proposal storage is not configured.') from None


ProposalStorageEngine = Annotated[object, Depends(get_proposal_storage_engine)]


def get_ledger_engine():
    """The append-only attempt ledger engine (``p1ai_engine`` → ``p1ai_runtime``)."""
    from sitewise.api.v1.project1_workflow import get_runtime_engine
    return get_runtime_engine()


LedgerEngine = Annotated[object, Depends(get_ledger_engine)]


def get_authorized_proposal_storage_engine(
        engine: ProposalStorageEngine) -> object:
    assert_proposal_storage_target(engine)
    return engine


AuthorizedProposalStorageEngine = Annotated[
    object, Depends(get_authorized_proposal_storage_engine)]


def get_authorized_ledger_engine(engine: LedgerEngine) -> object:
    assert_ledger_target(engine)
    return engine


AuthorizedLedgerEngine = Annotated[object, Depends(get_authorized_ledger_engine)]


def _refused(code: str, status_code: int = 409,
             message: str = 'The objective proposal could not be verified.',
             **extra) -> HTTPException:
    detail = {'code': code, 'message': message}
    detail.update(extra)
    return HTTPException(status_code, detail=detail,
                         headers={'Cache-Control': 'no-store'})


def _log_conflict(code: str, *, assessment_id, expected_revision, context_id,
                  reason: str, **facts) -> None:
    """Log one refusal with its structured code and non-leaking facts.

    The log is the operator's only view of *which* prerequisite failed: the
    structured code, the reason token(s), the request identities and the
    server-observed revision facts. Nothing here logs credentials, answers,
    declarations or packet content.
    """
    fields = ' '.join(f'{key}={value}' for key, value in facts.items() if value is not None)
    logger.warning(
        'objective-proposal refusal code=%s reason=%s assessment=%s '
        'expected_revision=%s context_id=%s%s',
        code, reason, assessment_id, expected_revision, context_id,
        f' {fields}' if fields else '')


def _prefix(value, length: int = 12):
    """A hash prefix, or the value itself when it is not a string.

    Digests are compared whole, but a refusal that prints two 64-character
    hashes is unreadable in a log line and adds nothing: a differing prefix is
    already proof that the two digests differ.
    """
    if isinstance(value, str):
        return value[:length]
    return value


def _same_revision(left, right) -> bool:
    """True when two revision values denote the same revision.

    A revision is an integer identity, but it reaches this module from three
    places that do not share a type: a strict Pydantic ``int`` from the query
    string, a ``jsonb`` number from the persisted packet, and an ``integer``
    column from the context row. Comparing them as values rather than as
    objects keeps a representation difference from being reported as a moved
    source; a genuinely different revision still fails.
    """
    try:
        return int(left) == int(right)
    except (TypeError, ValueError):
        return False


def _conflict_summary(conflicts) -> str:
    """One compact, non-leaking log token per failed check."""
    return ' | '.join(
        f"{row['check']}(expected={row['expected']!r},"
        f"observed={row['observed']!r})"
        for row in conflicts)


def _server_revision_facts(session, user, assessment_id) -> dict:
    """Best-effort current revision facts for conflict logging, never fatal.

    Read on a refusal path only, owner-scoped, so an operator can see the gap
    between the revision the client sent and the one the server considers
    current. Any failure here is swallowed: logging must never replace the
    original refusal.
    """
    from sitewise.repositories.m2_repository import SqlModelM2Repository
    try:
        assessment = SqlModelM2Repository(session).get_assessment(
            assessment_id, user.user_id)
        if assessment is None:
            return {'server_assessment': 'NOT_FOUND'}
        return {'server_revision': assessment.get('revision'),
                'server_confirmed_revision': assessment.get('confirmed_revision')}
    except Exception:  # noqa: BLE001 - diagnostics only
        return {}


def _derive_bcb_confirmation_status(
    *, context_packet: dict, context_confirmation: dict,
    authoritative_id: str, authoritative_digest: str,
    expected_revision: int, source_confirmed: bool, assessment: dict | None,
) -> str | None:
    """Derive ``CURRENT_CONFIRMED`` for a restored-V3 BCB packet.

    ``BCB-RESTORED-V3/1`` wrote its confirmation binding as ``{id, digest,
    revision}`` without the ``status`` field the other builder writes. That is a
    contract shape, not a claim that the confirmation is stale: the packet was
    hashed and signed in that shape, so rewriting it would break its fingerprint
    and every confirmation snapshot built from it.

    This function never infers status from the packet's own content. It derives
    it only when all of the following agree with the authoritative source:

    * the packet is the restored-V3 contract and carries no explicit status;
    * the M2 source projection says the declaration is confirmed;
    * the packet's confirmation id and digest equal the revision-scoped
      confirmation the projection was built from;
    * the packet's revision equals the requested revision; and
    * the assessment's current revision **and** confirmed revision both equal
      that same revision — so a moved, superseded or unconfirmed assessment is
      refused rather than being waved through.

    An explicit status is never overridden; a contradictory one stays a failure.
    """
    from sitewise.services.restored_v3_context import (
        CONTEXT_VERSION as RESTORED_CONTEXT_VERSION,
    )

    if context_packet.get('context_version') != RESTORED_CONTEXT_VERSION:
        return None
    if 'status' in context_confirmation:
        return None
    if source_confirmed is not True:
        return None
    if str(context_confirmation.get('id') or '') != authoritative_id:
        return None
    if str(context_confirmation.get('digest') or '') != authoritative_digest:
        return None
    if not _same_revision(context_confirmation.get('revision'), expected_revision):
        return None
    if assessment is None:
        return None
    if (assessment.get('revision') != expected_revision or
            assessment.get('confirmed_revision') != expected_revision):
        return None
    return 'CURRENT_CONFIRMED'


def _require_objective_contract() -> None:
    """Gate a *writing* act on the objective output contract.

    ``PROJECT1_BDJ_CONTRACT`` selects which output arm a pass emits, so it
    decides whether this deployment may create objective-shaped records at all.
    That makes it a precondition for the three writes — the generation pass
    (``POST …/objective-proposals``), the decision (``POST …/{id}/decision``) and
    the admission (``POST …/{id}/admission``) — because each of them either
    dispatches a pass or authors a governed row under a named arm.

    It is deliberately **not** applied to the four reads. A read returns rows
    that already exist: a proposal generated while the objective arm was
    selected remains the owner's evidence after the deployment switches to
    ``findings``, and a read refused for a write-policy reason destroys the
    audit trail the switch is supposed to preserve. Applying it to reads is what
    produced ``BDJ_OBJECTIVE_CONTRACT_NOT_SELECTED`` on every Stage 4 load of a
    profile whose default arm is ``findings`` — a read refused because a
    *different* operation was not enabled.
    """
    try:
        selected = selected_bdj_contract()
    except ValueError:
        raise _refused('BDJ_CONTRACT_CONFIGURATION_INVALID', 503) from None
    if selected != 'objective':
        raise _refused('BDJ_OBJECTIVE_CONTRACT_NOT_SELECTED', 503,
                       'Objective proposals are not enabled for this workflow.')


def _current_inputs(*, assessment_id: UUID, payload: ProposalRequest,
                    user: AuthenticatedUser, session, packet_source: Callable,
                    context_service):
    """Verify the source packet and the persisted context for this revision.

    Every refusal names its structured code AND a stable ``reason`` token (or
    token list) that says which prerequisite failed, and logs the same facts.
    The HTTP status semantics are unchanged: a moved source or context is still
    a 409 the client must resolve by re-reading, not an error to retry.
    """
    try:
        packet = packet_source(session, user, assessment_id,
                              payload.expected_revision)
    except HTTPException:
        raise
    except NotFoundError:
        # The owner-scoped projection cannot see another owner's assessment.
        _log_conflict('BDJ_OBJECTIVE_ASSESSMENT_NOT_FOUND',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason='NOT_OWNER_VISIBLE')
        raise _refused('BDJ_OBJECTIVE_ASSESSMENT_NOT_FOUND', 404) from None
    except ConflictError as exc:
        # No current confirmation, a superseded revision (the confirmed source
        # moved, or answer edits are pending a re-confirmation), or an
        # assessment the caller does not own. All three are the same refusal on
        # purpose: the response must not confirm that a foreign assessment
        # exists. The reason and the server's own revision facts go to the log.
        facts = _server_revision_facts(session, user, assessment_id)
        _log_conflict('BDJ_OBJECTIVE_SOURCE_NOT_CURRENT',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id,
                      reason='CONFIRMATION_NOT_CURRENT_FOR_REVISION',
                      detail=str(exc), **facts)
        raise _refused(
            'BDJ_OBJECTIVE_SOURCE_NOT_CURRENT', 409,
            'The confirmed business declaration is no longer current for this '
            'revision. Reload the assessment, complete any pending '
            'confirmation, and reopen this stage.',
            reason='CONFIRMATION_NOT_CURRENT_FOR_REVISION') from None
    except M2ValidationError as exc:
        # A stored declaration that no longer validates is a *data* defect, not
        # an unavailable source, and it is the owner's to correct. Before this
        # branch the bare ``except Exception`` below reported it as
        # ``BDJ_OBJECTIVE_SOURCE_UNAVAILABLE`` -- a sentence that sends the next
        # reader to the database connection, the principal and the revision,
        # none of which is wrong. The M2 source route already answers this
        # condition with 422 / ``M2_DECLARATION_INVALID`` (``m2_route``), so the
        # same vocabulary is used here rather than a new code.
        #
        # The projector attaches the item key and instrument version at the
        # validation site. Neither changes which answers are accepted; they only
        # let the response say which saved record an owner must inspect.
        reason = getattr(exc, 'reason', 'M2_ANSWER_VALIDATION_FAILED')
        item = getattr(exc, 'item_key', None)
        version = getattr(exc, 'instrument_version', None)
        _log_conflict('M2_DECLARATION_INVALID',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id,
                      reason=reason, item_id=item,
                      instrument_version=version, detail=str(exc))
        message = ('A saved declaration is invalid for the current questionnaire '
                   'conditions. Review and save it again.')
        if item and version:
            message = (
                f'The saved answer for question {item} is not one of the options '
                f'registered in instrument version {version}. Re-saving the '
                'declaration cannot repair a stored option list; the registered '
                'version must be corrected first.'
            )
        extra = {'reason': reason}
        if item:
            extra['item_id'] = item
        if version:
            extra['instrument_version'] = version
        raise _refused(
            'M2_DECLARATION_INVALID', 422, message, **extra) from None
    except Exception:
        facts = _server_revision_facts(session, user, assessment_id)
        _log_conflict('BDJ_OBJECTIVE_SOURCE_UNAVAILABLE',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason='SOURCE_READ_FAILED',
                      **facts)
        raise _refused('BDJ_OBJECTIVE_SOURCE_UNAVAILABLE', 503) from None

    confirmation = packet.get('confirmation') or {}
    source_fingerprint = packet.get('source_fingerprint')
    # The schema string is the only discriminator between the two M2 source
    # families. An unrecognised one is refused here rather than guessed, so a
    # caller cannot pass an arbitrary dict off as a confirmed projection.
    from sitewise.project1.m2v2_projection import resolve_source_contract
    try:
        resolve_source_contract(packet.get('schema_version'))
    except ConflictError:
        _log_conflict('BDJ_OBJECTIVE_SOURCE_NOT_CURRENT',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id,
                      reason='SOURCE_SCHEMA_UNRECOGNIZED',
                      schema_version=repr(packet.get('schema_version')))
        raise _refused('BDJ_OBJECTIVE_SOURCE_NOT_CURRENT',
                       reason='SOURCE_SCHEMA_UNRECOGNIZED') from None

    source_failures = []
    if str(packet.get('assessment_id')) != str(assessment_id):
        source_failures.append('ASSESSMENT_MISMATCH')
    if packet.get('assessment_revision') != payload.expected_revision:
        source_failures.append('REVISION_MISMATCH')
    if packet.get('confirmed') is not True:
        source_failures.append('SOURCE_NOT_CONFIRMED')
    if (not isinstance(source_fingerprint, str) or
            len(source_fingerprint) != 64):
        source_failures.append('FINGERPRINT_INVALID')
    if (not confirmation.get('confirmation_id') or
            not confirmation.get('snapshot_digest')):
        source_failures.append('CONFIRMATION_IDENTITY_MISSING')
    if source_failures:
        reason = ';'.join(source_failures)
        facts = _server_revision_facts(session, user, assessment_id)
        _log_conflict('BDJ_OBJECTIVE_SOURCE_NOT_CURRENT',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason=reason, **facts)
        raise _refused(
            'BDJ_OBJECTIVE_SOURCE_NOT_CURRENT',
            message=('The confirmed business declaration is no longer current '
                     'for this revision. Reload the assessment, complete any '
                     'pending confirmation, and reopen this stage.')
            if 'REVISION_MISMATCH' in source_failures or
            'SOURCE_NOT_CONFIRMED' in source_failures else
            'The objective proposal could not be verified.',
            reason=reason)

    actor = ContextActor(user.user_id, rbac.canonical_role(user.role))
    try:
        stored = context_service.retrieve(assessment_id, payload.context_id, actor)
    except ContextOperationHeld as exc:
        _log_conflict(str(exc.code), assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason='BCB_CONTEXT_HELD',
                      held_status=exc.status_code)
        raise _refused(exc.code, exc.status_code) from None
    except NotFoundError:
        _log_conflict('BDJ_OBJECTIVE_CONTEXT_NOT_FOUND',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason='CONTEXT_ROW_MISSING')
        raise _refused('BDJ_OBJECTIVE_CONTEXT_NOT_FOUND', 404) from None
    except ConflictError as exc:
        # The stored context belongs to a revision the assessment has moved
        # past (typically the entrepreneur re-confirmed after changing a
        # business preference). The client resolves this by re-reading the
        # current confirmation and rebuilding the context — never by retrying.
        facts = _server_revision_facts(session, user, assessment_id)
        _log_conflict('BDJ_OBJECTIVE_CONTEXT_NOT_CURRENT',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id,
                      reason='CONTEXT_SUPERSEDED_BY_REVISION',
                      detail=str(exc), **facts)
        raise _refused(
            'BDJ_OBJECTIVE_CONTEXT_NOT_CURRENT', 409,
            'The persisted business context belongs to an earlier revision of '
            'this assessment. Rebuild the business context for the current '
            'confirmation, then reopen this stage.',
            reason='CONTEXT_SUPERSEDED_BY_REVISION') from None
    except Exception:
        _log_conflict('BDJ_OBJECTIVE_CONTEXT_UNAVAILABLE',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason='CONTEXT_READ_FAILED')
        raise _refused('BDJ_OBJECTIVE_CONTEXT_UNAVAILABLE', 503) from None

    context_packet = stored.get('packet') if isinstance(stored, dict) else None
    if not isinstance(context_packet, dict):
        _log_conflict('BDJ_OBJECTIVE_CONTEXT_INVALID',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason='PACKET_NOT_OBJECT')
        raise _refused('BDJ_OBJECTIVE_CONTEXT_INVALID',
                       message='The persisted business context could not be read.',
                       reason='PACKET_NOT_OBJECT')

    from sitewise.services.business_context_v1 import source_hash
    packet_body = {k: v for k, v in context_packet.items() if k != 'packet_hash'}
    context_confirmation = context_packet.get('confirmation') or {}
    identity = context_packet.get('identity') or {}
    stored_confirmation = str(confirmation.get('confirmation_id'))
    stored_digest = str(confirmation.get('snapshot_digest'))

    context_packet_hash = context_packet.get('packet_hash')
    consistency_failures: list[str] = []
    #: One entry per failed check, naming the two values that disagreed. A
    #: refusal that says only *which* rule failed still leaves the operator
    #: guessing which side moved, and the values below are identities, revision
    #: integers, contract labels, booleans and 12-character hash prefixes —
    #: never declaration content, never a packet fragment, never a credential.
    conflicts: list[dict] = []

    def _check(token: str, ok: bool, *, expected=None, observed=None) -> None:
        if ok:
            return
        consistency_failures.append(token)
        conflicts.append({'check': token, 'expected': expected, 'observed': observed})

    recomputed_hash = (
        source_hash(packet_body) if isinstance(context_packet_hash, str) else None)
    _check('PACKET_HASH_INVALID',
           isinstance(context_packet_hash, str) and
           recomputed_hash == context_packet_hash,
           expected=_prefix(context_packet_hash),
           observed=_prefix(recomputed_hash))
    _check('CONTRACT_UNSUPPORTED',
           stored.get('contract_version') == 'persisted-business-context/1',
           expected='persisted-business-context/1',
           observed=stored.get('contract_version'))
    _check('CONTEXT_ID_MISMATCH',
           str(stored.get('context_id')) == str(payload.context_id),
           expected=str(payload.context_id),
           observed=str(stored.get('context_id')))
    _check('ASSESSMENT_MISMATCH',
           str(stored.get('assessment_id')) == str(assessment_id),
           expected=str(assessment_id),
           observed=str(stored.get('assessment_id')))
    _check('CONFIRMATION_MISMATCH',
           str(stored.get('confirmation_id')) == stored_confirmation,
           expected=stored_confirmation,
           observed=str(stored.get('confirmation_id')))
    _check('CONTEXT_REVISION_MISMATCH',
           _same_revision(stored.get('assessment_revision'),
                          payload.expected_revision),
           expected=payload.expected_revision,
           observed=stored.get('assessment_revision'))
    _check('CONTEXT_NOT_PERSISTED',
           stored.get('lifecycle_status') == 'PERSISTED',
           expected='PERSISTED',
           observed=stored.get('lifecycle_status'))
    _check('EXECUTION_AUTHORITY_INVALID',
           stored.get('qj_execution_authorized') is False and
           stored.get('qg_execution_authorized') is False,
           expected='qj=false,qg=false',
           observed=(f"qj={stored.get('qj_execution_authorized')},"
                     f"qg={stored.get('qg_execution_authorized')}"))
    _check('CONTEXT_IDENTITY_MISMATCH',
           str(identity.get('assessment_id')) == str(assessment_id) and
           str(identity.get('owner_id')) == str(user.user_id),
           expected=f'assessment={assessment_id},owner={user.user_id}',
           observed=(f"assessment={identity.get('assessment_id')},"
                     f"owner={identity.get('owner_id')}"))
    # The binding is checked field by field so the reason names the field, not
    # just the rule. This is the one predicate the context *status* read cannot
    # detect: status rebuilds the context from its own confirmation, so a
    # source/context confirmation disagreement is invisible there and only
    # surfaces here.
    binding_expected_full = {
        'id': stored_confirmation,
        'revision': payload.expected_revision,
        'digest': stored_digest,
        'status': 'CURRENT_CONFIRMED',
    }
    # Restored-V3 packets omit `status` by contract. Derive it from the
    # authoritative confirmation and the assessment's current revision rather
    # than rewriting a historical packet. Every other contract keeps its
    # stored status, and an explicit status is never replaced.
    derived_status = None
    if 'status' not in context_confirmation:
        from sitewise.repositories.m2_repository import SqlModelM2Repository
        try:
            current_assessment = SqlModelM2Repository(session).get_assessment(
                assessment_id, user.user_id)
        except Exception:  # noqa: BLE001 - the binding check refuses below
            current_assessment = None
        derived_status = _derive_bcb_confirmation_status(
            context_packet=context_packet,
            context_confirmation=context_confirmation,
            authoritative_id=stored_confirmation,
            authoritative_digest=stored_digest,
            expected_revision=payload.expected_revision,
            source_confirmed=packet.get('confirmed') is True,
            assessment=current_assessment,
        )
    binding_observed_full = {
        'id': str(context_confirmation.get('id')),
        'revision': context_confirmation.get('revision'),
        'digest': str(context_confirmation.get('digest')),
        'status': derived_status or context_confirmation.get('status'),
    }
    # Compared on the full values, never on the shortened form used for
    # reporting: a digest that differs only after the twelfth character is still
    # a different confirmation snapshot.
    binding_failed = [
        name for name in binding_expected_full
        if not (_same_revision(binding_expected_full[name],
                               binding_observed_full[name])
                if name == 'revision'
                else binding_expected_full[name] == binding_observed_full[name])
    ]
    binding_expected = {**binding_expected_full,
                        'digest': _prefix(stored_digest)}
    binding_observed = {**binding_observed_full,
                        'digest': _prefix(binding_observed_full['digest'])}
    _check('CONFIRMATION_BINDING_INVALID', not binding_failed,
           expected=binding_expected, observed=binding_observed)
    if binding_failed:
        # Appended as its own entry so the failing fields survive even when the
        # generic check above is read in isolation.
        conflicts[-1]['fields'] = binding_failed
    if consistency_failures:
        reason = ';'.join(consistency_failures)
        facts = _server_revision_facts(session, user, assessment_id)
        _log_conflict('BDJ_OBJECTIVE_CONTEXT_SOURCE_MISMATCH',
                      assessment_id=assessment_id,
                      expected_revision=payload.expected_revision,
                      context_id=payload.context_id, reason=reason,
                      conflicts=_conflict_summary(conflicts), **facts)
        raise _refused(
            'BDJ_OBJECTIVE_CONTEXT_SOURCE_MISMATCH',
            message='The persisted business context does not match the current '
                    'confirmed source. Reload this stage so the current '
                    'context is resolved before objectives are read.',
            reason=reason,
            # The client shows the code and this list, so the next failure is
            # actionable without reading the server log.
            conflicts=conflicts)

    return packet, stored, context_packet


def assert_proposal_storage_target(engine) -> None:
    """Prove the storage target is approved AND can hold the restricted principal.

    The adapter binds ``p1_m2_runtime`` on every connection it uses
    (``bind_restricted_principal``), so the guarantee that matters is the
    EFFECTIVE principal at statement time — never a superuser or BYPASSRLS
    role, whether by direct login or by a role switch that cannot happen. This
    preflight proves exactly that, the same way the adapter will: it switches
    to ``p1_m2_runtime`` on a real connection, refuses unless the switch
    succeeded and the effective role holds neither ``rolsuper`` nor
    ``rolbypassrls``, and verifies the server's own identity against the URL.
    A bare login check would contradict the consolidated deployment, where the
    application login legitimately assumes the restricted role per transaction
    — the same mode every BCB transaction already runs in.
    """
    try:
        url = make_url(str(engine.url))
        if url.get_backend_name() != 'postgresql' or url.host not in TARGET_HOSTS:
            raise ValueError
        # Protected names are refused before the allowlist is consulted, so the
        # allowlist can never become a way to reach one of them.
        permitted = proposal_target_policy.approved_principals(
            url.database, url.port)
        if permitted is None or PROPOSAL_PRINCIPAL not in permitted:
            raise ValueError
        with engine.connect() as connection:
            database, server_port = connection.execute(text(
                'SELECT current_database(), inet_server_port()')).one()
            # The server's answer must agree with the URL we were handed, and
            # must itself not be a protected database.
            if (database, server_port) != (url.database, url.port):
                raise ValueError
            if database in PROTECTED_DATABASES:
                raise ValueError
            # Establish the effective principal exactly as the adapter's
            # per-connection binding does, and refuse anything privileged.
            current = connection.execute(text('SELECT current_user')).scalar()
            if current != PROPOSAL_PRINCIPAL:
                try:
                    connection.execute(
                        text(f'SET LOCAL ROLE {PROPOSAL_PRINCIPAL}'))
                except Exception:
                    raise ValueError from None
                current = connection.execute(text('SELECT current_user')).scalar()
            if current != PROPOSAL_PRINCIPAL:
                raise ValueError
            privileged = connection.execute(text(
                'SELECT rolsuper OR rolbypassrls FROM pg_roles'
                ' WHERE rolname = current_user')).scalar()
            if privileged is not False:
                raise ValueError
    except Exception:
        # Name the deployment fact that failed — the database the engine
        # resolved to and the principal the policy requires — without ever
        # logging the DSN or its credentials.
        resolved = 'unknown'
        try:
            resolved = make_url(str(engine.url)).database
        except Exception:  # noqa: BLE001 - diagnostics only
            pass
        logger.warning(
            'objective-proposal storage refused database=%s '
            'required_principal=%s approved_targets=%s',
            resolved, PROPOSAL_PRINCIPAL, sorted(
                f'{database}:{port}' for database, port in APPROVED_TARGETS))
        raise _refused(
            'PROPOSAL_DB_TARGET_REFUSED', 503,
            'Proposal storage is not on an approved research database, or the '
            'restricted p1_m2_runtime principal could not be established on '
            'it. Check the research database configuration and reload.') from None


def assert_ledger_target(engine) -> None:
    """The append-only attempt ledger must be the same disposable cluster.

    ``restricted_scope`` already refuses a privileged principal at use time;
    this guard stops a misconfigured runtime URL from writing attempts (and
    therefore run identity) to the protected databases in the first place.
    """
    try:
        url = make_url(str(engine.url))
        if url.get_backend_name() != 'postgresql' or url.host not in TARGET_HOSTS:
            raise ValueError
        if url.database in PROTECTED_DATABASES:
            raise ValueError
        if not proposal_target_policy.is_approved(url.database, url.port):
            raise ValueError
        with engine.connect() as connection:
            database, server_port = connection.execute(text(
                'SELECT current_database(), inet_server_port()')).one()
        if (database, server_port) != (url.database, url.port):
            raise ValueError
        if database in PROTECTED_DATABASES:
            raise ValueError
    except Exception:
        resolved = 'unknown'
        try:
            resolved = make_url(str(engine.url)).database
        except Exception:  # noqa: BLE001 - diagnostics only
            pass
        logger.warning(
            'objective-proposal ledger refused database=%s approved_targets=%s',
            resolved, sorted(
                f'{database}:{port}' for database, port in APPROVED_TARGETS))
        raise _refused(
            'LEDGER_DB_TARGET_REFUSED', 503,
            'The attempt ledger is not on an approved research database. '
            'Configure the runtime target for the consolidated research '
            'database and reload.') from None


# --------------------------------------------------------------------------
# Execution / decision error mapping
# --------------------------------------------------------------------------
#: E1/E3 refusal. Distinct from ``BDJ_OBJECTIVE_ALREADY_ATTEMPTED``, which is the
#: ledger's per-slot uniqueness: this one means the *request* is byte-identical
#: to one already sent for this revision, so dispatching it again cannot produce
#: a different answer and must not consume an attempt.
_IDENTICAL_RETRY = 'BDJ_OBJECTIVE_IDENTICAL_RETRY'

_EXECUTION_HELD = {
    'RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED': (503, 'LEDGER_PRINCIPAL_REFUSED'),
    'WORKFLOW_STORAGE_UNAVAILABLE': (503, 'LEDGER_STORAGE_UNAVAILABLE'),
    'WORKFLOW_RUN_NOT_FOUND': (503, 'LEDGER_STORAGE_UNAVAILABLE'),
    'WORKFLOW_RUN_REVISION_INVALID': (422, 'BDJ_OBJECTIVE_REVISION_INVALID'),
    'WORKFLOW_RUN_FINGERPRINT_INVALID': (422, 'BDJ_OBJECTIVE_SOURCE_INVALID'),
    'WORKFLOW_RUN_REVISION_MISMATCH': (409, 'BDJ_OBJECTIVE_RUN_REVISION_MISMATCH'),
    'WORKFLOW_RUN_BINDING_MISMATCH': (409, 'BDJ_OBJECTIVE_RUN_BINDING_MISMATCH'),
    'WORKFLOW_LEDGER_VERSION_UNSUPPORTED': (503, 'LEDGER_VERSION_UNSUPPORTED'),
    'MODEL_STAGE_ALREADY_RESERVED': (409, 'BDJ_OBJECTIVE_ALREADY_ATTEMPTED'),
    'MODEL_ATTEMPT_BUDGET_EXHAUSTED': (409, 'BDJ_OBJECTIVE_ATTEMPT_BUDGET_EXHAUSTED'),
    'MODEL_RECEIPT_OUTCOME_INVALID': (503, 'LEDGER_STORAGE_UNAVAILABLE'),
    'DISCLOSURE_STAGE_NOT_AUTHORIZED': (503, 'BDJ_OBJECTIVE_DISCLOSURE_REFUSED'),
    'DISCLOSURE_MODEL_MISMATCH': (503, 'BDJ_OBJECTIVE_DISCLOSURE_REFUSED'),
    'DISCLOSURE_ENDPOINT_MISMATCH': (503, 'BDJ_OBJECTIVE_DISCLOSURE_REFUSED'),
    'DISCLOSURE_SOURCE_CLASS_INVALID': (409, 'BDJ_OBJECTIVE_DISCLOSURE_SOURCE_INVALID'),
    'DISCLOSURE_SOURCE_MISMATCH': (409, 'BDJ_OBJECTIVE_SOURCE_STALE'),
    'DISCLOSURE_ASSESSMENT_BINDING_MISMATCH': (409, 'BDJ_OBJECTIVE_SOURCE_STALE'),
    'PROPOSAL_DB_TARGET_REFUSED': (503, 'PROPOSAL_DB_TARGET_REFUSED'),
    # Route/adapter contract defect, not an owner action: the route passed
    # exactly one of run_id/attempt_no, which would write a row that looks
    # attributable and is not. The owner cannot fix this by retrying, so it
    # stays a 503 with its own code instead of the generic storage refusal.
    'PROPOSAL_ATTEMPT_IDENTITY_INCOMPLETE': (503, 'PROPOSAL_ATTEMPT_IDENTITY_INCOMPLETE'),
    # The owner-supplied history limit failed the 1..100 bound the adapter
    # enforces: a well-formed request with an invalid value, so 422.
    'PROPOSAL_READ_LIMIT_INVALID': (422, 'PROPOSAL_READ_LIMIT_INVALID'),
    'PROPOSAL_SOURCE_FINGERPRINT_INVALID': (422, 'BDJ_OBJECTIVE_SOURCE_INVALID'),
    'PROPOSAL_NOT_BOUND_TO_CONTEXT': (409, 'BDJ_OBJECTIVE_CONTEXT_SOURCE_MISMATCH'),
    'PROPOSAL_EXECUTION_MODE_INVALID': (503, 'PROPOSAL_EXECUTION_MODE_INVALID'),
    'PROPOSAL_PROBLEM_TYPE_MISMATCH': (422, 'BDJ_OBJECTIVE_PROBLEM_TYPE_MISMATCH'),
    'PROPOSAL_SOURCE_REQUIRED': (422, 'BDJ_OBJECTIVE_SOURCE_REQUIRED'),
    'PROPOSAL_PROBLEM_REQUIRED': (422, 'BDJ_OBJECTIVE_PROBLEM_REQUIRED'),
    'PROPOSAL_SOURCE_NOT_ALLOWED': (422, 'BDJ_OBJECTIVE_SOURCE_NOT_ALLOWED'),
    'PROPOSAL_PROBLEM_NOT_ALLOWED': (422, 'BDJ_OBJECTIVE_PROBLEM_NOT_ALLOWED'),
    'RESTRICTED_PRINCIPAL_REQUIRED': (503, 'PROPOSAL_PRINCIPAL_REFUSED'),
    # The consent gate (ConsentAuthorization.derive, reached through the
    # composed disclosure) and the binding checks it runs beside. A missing or
    # declined AI-processing permission is the owner's decision to change, not
    # a server fault: 409 names an owner action, while 503 would invite
    # retrying a request that cannot succeed until the permission exists.
    'AI_PROCESSING_CONSENT_REQUIRED': (409, 'BDJ_OBJECTIVE_AI_CONSENT_REQUIRED'),
    'AI_PROCESSING_CONSENT_VERSION_UNSUPPORTED':
        (409, 'BDJ_OBJECTIVE_AI_CONSENT_UNSUPPORTED'),
    'AI_PROCESSING_CONSENT_TAMPERED': (409, 'BDJ_OBJECTIVE_AI_CONSENT_INVALID'),
    'AI_PROCESSING_CONSENT_PROVIDER_MISMATCH': (409, 'BDJ_OBJECTIVE_AI_CONSENT_MISMATCH'),
    'AI_PROCESSING_CONSENT_ENDPOINT_MISMATCH': (409, 'BDJ_OBJECTIVE_AI_CONSENT_MISMATCH'),
    'AI_PROCESSING_CONSENT_MODEL_MISMATCH': (409, 'BDJ_OBJECTIVE_AI_CONSENT_MISMATCH'),
    'AI_PROCESSING_CONSENT_PURPOSE_MISMATCH': (409, 'BDJ_OBJECTIVE_AI_CONSENT_MISMATCH'),
    'AI_PROCESSING_CONSENT_SCOPE_MISMATCH': (409, 'BDJ_OBJECTIVE_AI_CONSENT_MISMATCH'),
    'AI_PROCESSING_CONSENT_ATTEMPTS_MISMATCH': (409, 'BDJ_OBJECTIVE_AI_CONSENT_MISMATCH'),
    'AI_PROCESSING_CONSENT_OWNER_MISMATCH': (409, 'BDJ_OBJECTIVE_AI_CONSENT_MISMATCH'),
    # The grant is bound to the exact source and context it was given for; a
    # moved revision or an unreproducible context revokes it (consent_authorization).
    'DISCLOSURE_CURRENT_SOURCE_REQUIRED': (409, 'BDJ_OBJECTIVE_SOURCE_STALE'),
    'DISCLOSURE_CONTEXT_UNAVAILABLE': (409, 'BDJ_OBJECTIVE_CONTEXT_UNAVAILABLE'),
    'DISCLOSURE_CONTEXT_NOT_REPRODUCIBLE': (409, 'BDJ_OBJECTIVE_CONTEXT_UNAVAILABLE'),
    'DISCLOSURE_CONTEXT_NOT_CURRENT': (409, 'BDJ_OBJECTIVE_CONTEXT_UNAVAILABLE'),
}

_DECISION_HELD = {
    # A foreign owner is indistinguishable from a missing row on purpose: the
    # owner-scoped policy makes it invisible, and the API must not confirm that
    # another entrepreneur's proposal exists.
    'PROPOSAL_NOT_FOUND': (404, 'BDJ_OBJECTIVE_PROPOSAL_NOT_FOUND'),
    'PROPOSAL_DECISION_FORBIDDEN': (404, 'BDJ_OBJECTIVE_PROPOSAL_NOT_FOUND'),
    'PROPOSAL_DECISION_STALE': (409, 'BDJ_OBJECTIVE_PROPOSAL_STALE'),
    'PROPOSAL_ALREADY_DECIDED': (409, 'BDJ_OBJECTIVE_ALREADY_DECIDED'),
    # Six additional objectives may be approved per confirmation. The seventh is
    # a 409, not a 5xx: the request is well formed and the source is current, the
    # owner has simply used the budget.
    'BDJ_OBJECTIVE_APPROVAL_CAP_REACHED': (409, 'BDJ_OBJECTIVE_APPROVAL_CAP_REACHED'),
    'PROPOSAL_DECISION_INVALID': (422, 'BDJ_OBJECTIVE_DECISION_INVALID'),
    'PROPOSAL_OWNER_REQUIRED': (403, 'BDJ_OBJECTIVE_OWNER_REQUIRED'),
    'PROPOSAL_DB_TARGET_REFUSED': (503, 'PROPOSAL_DB_TARGET_REFUSED'),
    'RESTRICTED_PRINCIPAL_REQUIRED': (503, 'PROPOSAL_PRINCIPAL_REFUSED'),
}

_ADMISSION_HELD = {
    # Approval and admission are different decisions. "You have not approved it"
    # and "you approved it but have not admitted it" must not look alike.
    'PROPOSAL_NOT_APPROVED': (409, 'BDJ_OBJECTIVE_NOT_APPROVED'),
    'PROPOSAL_SOURCE_STALE': (409, 'BDJ_OBJECTIVE_SOURCE_STALE'),
    'PROPOSAL_NOT_FOUND': (404, 'BDJ_OBJECTIVE_PROPOSAL_NOT_FOUND'),
    'PROPOSAL_OWNER_REQUIRED': (403, 'BDJ_OBJECTIVE_OWNER_REQUIRED'),
    'PROPOSAL_DB_TARGET_REFUSED': (503, 'PROPOSAL_DB_TARGET_REFUSED'),
    'RESTRICTED_PRINCIPAL_REQUIRED': (503, 'PROPOSAL_PRINCIPAL_REFUSED'),
    'RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED': (503, 'PROPOSAL_PRINCIPAL_REFUSED'),
    # Policy refusals. Each names the disposition that decided it, because
    # "a survey cannot answer this" and "clarify first" need different actions.
    #
    # They used to collapse into one external code, BDJ_ADMISSION_NOT_RESEARCH_SUITABLE,
    # which made this comment untrue and left the client unable to tell the three
    # apart. For the four instrument-mismatch proposals (site choice, rent, hiring,
    # supplier) the true statement is "this is your decision, not a customer
    # question" — and the collapsed code rendered it as "not research", which is a
    # different and discouraging claim. DD-159.
    'ADMISSION_NOT_RESEARCH_SUITABLE_BUSINESS_DECISION_REQUIRED':
        (409, 'BDJ_ADMISSION_BUSINESS_DECISION_REQUIRED'),
    'ADMISSION_NOT_RESEARCH_SUITABLE_HOLD_REVIEW':
        (409, 'BDJ_ADMISSION_HOLD_REVIEW'),
    'ADMISSION_NOT_RESEARCH_SUITABLE_NO_ACTION':
        (409, 'BDJ_ADMISSION_NO_ACTION'),
    'ADMISSION_OBJECTIVE_AMBIGUOUS': (409, 'BDJ_ADMISSION_OBJECTIVE_AMBIGUOUS'),
    'ADMISSION_OBJECTIVE_CONFLICT': (409, 'BDJ_ADMISSION_OBJECTIVE_CONFLICT'),
    'ADMISSION_ALREADY_BOUND_TO_OTHER_OBJECTIVE':
        (409, 'BDJ_ADMISSION_OBJECTIVE_CONFLICT'),
}


#: Held codes whose default sentence would mislead. The generic
#: "could not be verified" is true of a verification failure and false of a
#: permission the owner has not given; each entry here replaces it with the
#: sentence that names the missing thing and where to give it.
_CONSENT_TERMS_MISMATCH = (
    'AI_PROCESSING_CONSENT_PROVIDER_MISMATCH',
    'AI_PROCESSING_CONSENT_ENDPOINT_MISMATCH',
    'AI_PROCESSING_CONSENT_MODEL_MISMATCH',
    'AI_PROCESSING_CONSENT_PURPOSE_MISMATCH',
    'AI_PROCESSING_CONSENT_SCOPE_MISMATCH',
    'AI_PROCESSING_CONSENT_ATTEMPTS_MISMATCH',
)
_CONTEXT_NOT_USABLE = (
    'DISCLOSURE_CONTEXT_UNAVAILABLE',
    'DISCLOSURE_CONTEXT_NOT_REPRODUCIBLE',
    'DISCLOSURE_CONTEXT_NOT_CURRENT',
)
_HELD_MESSAGES = {
    'AI_PROCESSING_CONSENT_REQUIRED':
        'This confirmation did not grant the AI-processing permission, so the '
        'confirmed declarations cannot be sent to the external model. The '
        'permission is asked when you confirm the business declaration and '
        'starts unticked: confirm a new revision with it ticked, then generate '
        'again.',
    'AI_PROCESSING_CONSENT_VERSION_UNSUPPORTED':
        'The AI-processing permission on record was given under older terms '
        'than this release discloses. Confirm a new revision with the '
        'permission ticked to grant the current terms.',
    'AI_PROCESSING_CONSENT_TAMPERED':
        'The AI-processing permission on record does not match its own terms, '
        'so it cannot be honoured. Confirm a new revision with the permission '
        'ticked to grant it again.',
    'AI_PROCESSING_CONSENT_OWNER_MISMATCH':
        'The AI-processing permission on record belongs to a different owner.',
    **{code: 'The AI-processing permission on record was given for different '
             'terms than this dispatch uses. Confirm a new revision with the '
             'permission ticked to grant the current terms.'
       for code in _CONSENT_TERMS_MISMATCH},
    **{code: 'The business context this pass would send is no longer the '
             'confirmed current one. Re-read the page, and confirm the source '
             'again if it has changed, before generating.'
       for code in _CONTEXT_NOT_USABLE},
}


def _held(exc: WorkflowHeld, table: dict, fallback_status: int,
          fallback_code: str) -> HTTPException:
    code = str(exc)
    status, external = table.get(code, (fallback_status, fallback_code))
    # Held codes are fixed identifiers by contract (see project1/bdj.py); they
    # never carry source content, so echoing them is safe and diagnosable.
    return _refused(external, status, reason=code,
                    message=_HELD_MESSAGES.get(code)
                    or 'The objective proposal could not be verified.')


def _checkpoint_reason(result: dict, checkpoint: int):
    for event in result.get('checkpoints') or []:
        if event.get('checkpoint') == checkpoint and event.get('reason'):
            return str(event['reason'])
    return None


def _current_rows(engine, session, *, assessment_id, user, revision, context_id,
                  confirmation_id, source_fingerprint,
                  context_packet_hash) -> tuple[list[dict], dict]:
    """Owner-scoped readback scoped to this exact confirmation, plus applicability.

    The scope predicate used to be whole-fingerprint equality::

        row['source_fingerprint'] == packet['source_fingerprint']

    ``source_fingerprint`` is a hash over the entire confirmed business context,
    so that test answers a question nobody asked. "Was this row written from
    byte-identical confirmed content?" is not "does this objective still apply?".
    The two differ whenever anything at all moved, and the first one fails by
    dropping rows without saying why.

    Two changes follow from that:

    * **Scope** is now the confirmation identity. A row belongs to the
      confirmation that produced it; that is exact, and it is the same set the
      fingerprint test admitted, because a new confirmation always carries a new
      fingerprint. Naming the real key removes the impression that a content
      change is what removed the objectives.
    * **Applicability** is decided per objective by
      :mod:`sitewise.project1.objective_applicability`, and reported on the row
      instead of being expressed as absence. An objective that cannot be shown
      to still apply is returned with the reason it cannot, so the page can say
      *why* rather than rendering an empty list.

    A fingerprint that disagrees with the current packet inside one confirmation
    is an integrity fault, not an applicability judgement: the row is kept and
    reported as unestablishable for that reason, never silently trusted.

    Scope is one confirmation, and nothing is appended to it. A confirmed
    revision is a rebuild: objectives approved against earlier content are not
    in force here and do not consume this confirmation's approval budget.
    :func:`_history_rows` keeps the complete record separately, so a rebuild
    never looks like data loss.
    """
    from sitewise.project1 import objective_adapter
    from sitewise.project1 import objective_applicability as applicability
    from sitewise.project1 import objective_applicability_reader as reader
    try:
        rows = objective_adapter.read_for_assessment(
            engine, assessment_id, user.user_id, revision, 100)
    except WorkflowHeld as exc:
        _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition='PERSISTENCE_FAILED', validation_detail=str(exc)[:200])
        raise _held(exc, _EXECUTION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition='PERSISTENCE_FAILED',
            validation_detail='PERSISTENCE_EXCEPTION')
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None

    scoped = []
    for row in rows:
        if 'confirmation_id' in row:
            if str(row.get('confirmation_id')) != str(confirmation_id):
                continue
        elif row.get('source_fingerprint') != source_fingerprint:
            # A projection that does not carry the confirmation id has no
            # identity better than the fingerprint. Falling back to it is
            # narrower than admitting the row, and it keeps the scope rule from
            # silently emptying a list whenever a caller's SELECT omits a column.
            continue
        if (str(row.get('context_id')) != str(context_id) or
                row.get('context_packet_hash') != context_packet_hash):
            continue
        scoped.append(row)

    # Scope is this confirmation alone. A confirmed revision is a rebuild: the
    # owner changed the source, so the objectives approved against the old one
    # are not in force here and do not consume this confirmation's approval
    # budget. They are not lost either -- ``scope.history`` carries the complete
    # record, read-only, with the revision each one came from.
    decision = reader.evaluate(session, assessment_id=assessment_id,
                               revision=revision, rows=scoped)
    for row in scoped:
        result = decision['by_proposal'].get(str(row['proposal_id']))
        if row.get('source_fingerprint') != source_fingerprint:
            result = applicability.unavailable('SOURCE_FINGERPRINT_MISMATCH')
        row['applicability'] = result
        # Two axes, kept separate on purpose. ``reserves_capacity`` is a fact
        # about the applicability outcome; ``holds_slot`` is the composed answer
        # the reader actually wants, and it is the only one that may be read as
        # "this objective is using one of the three slots".
        #
        # They were collapsed into one field until this pass, which is why a
        # REJECTED objective reported ``counts_toward_capacity: true`` beside an
        # approved count of zero. Both statements were true of different things.
        row['holds_slot'] = (str(row.get('review_state') or '').upper() == 'APPROVED'
                             and bool(result.get('reserves_capacity')))
    return scoped, decision


def _normalise(text) -> str:
    """Comparison key for "is this the same research question?"."""
    return ' '.join(str(text or '').split()).casefold()


def _history_rows(engine, session, *, assessment_id, user,
                  confirmation_id) -> list[dict]:
    """Every objective proposed under an earlier confirmation of this assessment.

    A confirmed revision is a rebuild, not an inheritance: the owner changed the
    source, so the objectives approved against the old one are no longer in
    force and do not consume this confirmation's approval budget. They must not
    disappear either. Scope used to be the confirmation alone, which made the
    whole record vanish one revision later -- revision 26 reported 0 proposed, 0
    approved and 0 rejected while nine objectives existed in the table.

    This is the record, not scope. Nothing here is added to ``proposals``, to
    ``capacity`` or to ``generation``; ``in_force`` is false for every row so a
    reader cannot mistake history for the live set. Each row keeps its own
    ``confirmation_id`` and carries ``origin_revision`` so the page can say which
    revision it came from.

    Revisions are read one at a time because the adapter is revision-scoped.
    There are as many calls as the assessment has earlier confirmations, which
    is bounded and small. An unreadable revision is skipped rather than failing
    the page -- a partial record is reported as partial by ``complete``.
    """
    from sitewise.project1 import objective_adapter

    try:
        earlier = session.execute(text("""
            SELECT DISTINCT assessment_revision
              FROM public.m2_business_contexts
             WHERE assessment_id = :assessment
               AND confirmation_id <> :confirmation
             ORDER BY assessment_revision DESC
        """), {'assessment': str(assessment_id),
               'confirmation': str(confirmation_id)}).scalars().all()
    except Exception:  # noqa: BLE001 - an unreadable list is not a page failure
        return []

    history = []
    complete = True
    for revision in earlier:
        try:
            rows = objective_adapter.read_for_assessment(
                engine, assessment_id, user.user_id, int(revision), 100)
        except Exception:  # noqa: BLE001
            complete = False
            continue
        for row in rows:
            if str(row.get('confirmation_id')) == str(confirmation_id):
                continue
            row = dict(row)
            row['origin_revision'] = int(revision)
            row['in_force'] = False
            history.append(row)
    history.sort(key=lambda r: (r.get('origin_revision') or 0,
                                str(r.get('created_at') or '')),
                 reverse=True)
    for row in history:
        row['history_complete'] = complete
    return history


def _history_envelope(engine, session, *, assessment_id, user, confirmation_id,
                      revision) -> dict:
    """The read-only record of earlier objectives, as the page consumes it.

    ``counts`` is stated rather than left to the client to derive, because the
    point of the block is that "0 in force" and "0 ever proposed" are different
    facts and must not be rendered the same way.
    """
    from sitewise.project1 import objective_applicability_reader as reader

    try:
        rows = _history_rows(engine, session, assessment_id=assessment_id,
                            user=user, confirmation_id=confirmation_id)
    except Exception:  # noqa: BLE001 - history must never fail the page
        return {'contract': 'bdj-objective-history/1', 'available': False,
                'complete': False, 'counts': {'proposed': 0, 'approved': 0,
                                              'rejected': 0}, 'objectives': []}
    if not rows:
        return {'contract': 'bdj-objective-history/1', 'available': True,
                'complete': True, 'counts': {'proposed': 0, 'approved': 0,
                                             'rejected': 0}, 'objectives': []}

    verdicts = reader.evaluate(session, assessment_id=assessment_id,
                               revision=revision, rows=rows)
    objectives = []
    for row in rows:
        objectives.append({
            'proposal_id': str(row['proposal_id']),
            'origin_revision': row.get('origin_revision'),
            'confirmation_id': str(row.get('confirmation_id')),
            'research_objective': row.get('research_objective'),
            'review_state': row.get('review_state'),
            # Stated per row so a client cannot render history as the live set.
            'in_force': False,
            'applicability': verdicts['by_proposal'].get(str(row['proposal_id'])),
        })
    state = [str(o['review_state'] or '').upper() for o in objectives]
    return {
        'contract': 'bdj-objective-history/1',
        'available': verdicts.get('available', False),
        'complete': all(bool(row.get('history_complete')) for row in rows),
        'counts': {'proposed': len(objectives),
                   'approved': state.count('APPROVED'),
                   'rejected': state.count('REJECTED')},
        'objectives': objectives,
    }


def _countable(rows) -> list[dict]:
    """Rows that still hold approval capacity, by their applicability outcome.

    One place computes this so the capacity the page displays, the capacity the
    dispatch route refuses on and the capacity the decision route enforces are
    the same number.
    """
    from sitewise.project1 import objective_applicability_reader as reader
    by_proposal = {str(row['proposal_id']): row.get('applicability')
                   for row in rows}
    return reader.counted(rows, by_proposal)


def _scope_block(session, *, assessment_id, revision, confirmation_id, decision,
                 contract, engine=None, user=None) -> dict:
    """What is in scope now, what preceded it, and the full record.

    Three populations, deliberately kept apart:

    ``current``
        This confirmation. It is the only thing that contributes objectives or
        capacity. A confirmed revision is a rebuild, so objectives approved
        against earlier content are not in force here and do not consume the
        three-slot budget.

    ``previous_confirmation``
        A **disclosure** of the confirmation this one immediately followed: what
        it approved, and what has become of it. Nothing here is in scope and
        ``counted_in_capacity`` is false.

    ``history``
        The **complete record** of every objective proposed under any earlier
        confirmation of this assessment, with the revision it came from and its
        recorded decision. Also not in scope, and explicitly ``in_force: false``
        per row.

        This exists because a rebuild used to look like data loss. Revision 26
        reported 0 proposed, 0 approved and 0 rejected while nine objectives
        were sitting in the table. The reader is owed the difference between
        "nothing was ever approved" and "nine were proposed, six decided, none
        in force at this revision".
    """
    from sitewise.project1 import objective_applicability_reader as reader

    block = {
        'contract': 'bdj-objective-scope/2',
        'applicability_contract': contract,
        'confirmation_id': str(confirmation_id),
        # Each population carries its own ``changed_items``. A single top-level
        # list was ambiguous: the current confirmation's rows are generated from
        # the current revision and have usually moved not at all, while the
        # interesting changes are the ones between the previous confirmation and
        # now. Putting one list at the top made the payload read as though
        # nothing had changed beside verdicts that named the declarations that
        # had.
        'current': {**(decision.get('summary') or {}),
                    'changed_items': decision.get('changed_items') or []},
        'carry_forward': 'DISABLED',
        'previous_confirmation': None,
        'history': None,
    }
    if engine is None or user is None:
        return block

    # The complete record, across every earlier confirmation. Kept outside the
    # try below so an unreadable predecessor cannot suppress it.
    block['history'] = _history_envelope(engine, session,
                                         assessment_id=assessment_id,
                                         user=user,
                                         confirmation_id=confirmation_id,
                                         revision=revision)

    try:
        previous = _previous_confirmation(session, assessment_id=assessment_id,
                                          confirmation_id=confirmation_id)
        if previous is None:
            block['previous_confirmation'] = {'available': True, 'confirmation_id': None,
                                              'changed_items': [], 'approved': []}
            return block

        from sitewise.project1 import objective_adapter
        rows = objective_adapter.read_for_assessment(
            engine, assessment_id, user.user_id,
            previous['assessment_revision'], 100)
        rows = [row for row in rows
                if str(row.get('confirmation_id')) == str(previous['confirmation_id'])
                and str(row.get('review_state') or '').upper() == 'APPROVED']
        verdicts = reader.evaluate(session, assessment_id=assessment_id,
                                   revision=revision, rows=rows)
        block['previous_confirmation'] = {
            'available': verdicts.get('available', False),
            'confirmation_id': str(previous['confirmation_id']),
            'confirmation_revision': previous['assessment_revision'],
            'counted_in_capacity': False,
            'changed_items': verdicts.get('changed_items') or [],
            'approved': [
                {'proposal_id': str(row['proposal_id']),
                 'research_objective': row.get('research_objective'),
                 'review_state': row.get('review_state'),
                 'applicability': verdicts['by_proposal'].get(str(row['proposal_id']))}
                for row in rows],
        }
    except Exception:
        # A disclosure that cannot be produced must not fail the page, and it
        # must not be reported as "nothing to disclose" either.
        block['previous_confirmation'] = {'available': False, 'changed_items': [],
                                          'approved': []}
    return block


def _previous_confirmation(session, *, assessment_id, confirmation_id):
    """The confirmation this one immediately followed, or ``None``.

    Ordered by when the context was persisted, not by revision number: this
    assessment has three separate confirmations at revision 24, so the revision
    is not a sequence.
    """
    row = session.execute(text("""
        WITH current AS (
            SELECT created_at
              FROM public.m2_business_contexts
             WHERE assessment_id = :assessment
               AND confirmation_id = :confirmation
             ORDER BY created_at DESC
             LIMIT 1
        )
        SELECT c.confirmation_id AS confirmation_id,
               c.assessment_revision AS assessment_revision
          FROM public.m2_business_contexts c, current
         WHERE c.assessment_id = :assessment
           AND c.confirmation_id <> :confirmation
           AND c.created_at < current.created_at
         ORDER BY c.created_at DESC
         LIMIT 1
    """), {'assessment': str(assessment_id),
           'confirmation': str(confirmation_id)}).mappings().one_or_none()
    return dict(row) if row is not None else None


def _objective_autogeneration_authorized(session, user, assessment_id) -> bool:
    """Whether a live consent grant covers *objective* generation.

    Deliberately not satisfied by the QG grant. ``m2_qg_consent_grants`` records
    consent to generate fixed-option *questions* -- every row in this database is
    purpose ``SYNTHETIC_QG_RESEARCH_EVALUATION``, scope
    ``QG_FIXED_OPTION_CANDIDATE``. A question-generation grant is not consent to
    send the Business Description to a provider to propose research objectives;
    treating it as such would widen a grant past the scope it was given for.

    So the predicate is stated as what it actually requires -- a live,
    unrevoked, unexpired grant for this assessment whose purpose covers
    objectives -- and today it matches nothing. The consequence is not a broken
    feature: the automatic pass reports itself owed and not dispatchable, which
    is the only correct answer when no authorisation exists.
    """
    row = session.execute(text("""
        SELECT 1
          FROM public.m2_qg_consent_grants
         WHERE assessment_id = :assessment
           AND owner_user_id = :actor
           AND revoked_at IS NULL
           AND (expires_at IS NULL OR expires_at > now())
           AND purpose ILIKE '%OBJECTIVE%'
         LIMIT 1
    """), {'assessment': str(assessment_id),
           'actor': str(user.user_id)}).one_or_none()
    return row is not None


def _initial_automatic_state(session, ledger_engine, user, assessment_id) -> dict:
    """The lifecycle answer for the one automatic pass.

    Isolated in its own try/except on purpose. This answer is diagnostic: it
    reports whether the automatic pass has been spent. Manual eligibility does
    not read it, and a failure here must not be allowed to blank the generation
    block that the Generate control is drawn from -- that would be this module
    withholding manual generation by accident, which is precisely what it must
    never do.
    """
    from sitewise.project1 import objective_autogeneration as autogeneration
    try:
        authorized = _objective_autogeneration_authorized(
            session, user, assessment_id)
        return autogeneration.initial_automatic_state(
            ledger_engine, user.user_id, assessment_id, authorized=authorized)
    except Exception:
        return {'contract': 'bdj-objective-autogeneration/1',
                'owed': False, 'state': 'UNAVAILABLE', 'authorized': False,
                'may_dispatch': False, 'withheld_reason': 'LEDGER_UNAVAILABLE',
                'claimed_at': None, 'claimed_revision': None, 'outcome': None}


def _generation_state(session, ledger_engine, user, assessment_id, *, revision,
                      packet, rows=()) -> dict:
    """Whether a governed objective pass may be offered for this context.

    A ledger failure is reported as ``UNAVAILABLE`` instead of being raised. The
    proposal list is readable and useful without this answer, and the control
    that depends on it must fail closed anyway, so raising here would blank a
    page over a fact that only decides whether a button is drawn.

    ``rows`` is the current proposal readback. Eligibility is capacity and
    decisions, not attempt history -- see ``runs.objective_generation_state``.
    """
    from sitewise.project1.m2v2_projection import resolve_source_contract
    from sitewise.project1 import objective_adapter
    from sitewise.project1.runs import objective_generation_state, objective_pass_count
    from sitewise.core.config import objective_pass_budget
    try:
        resolve_source_contract(packet['schema_version'])
        # The operational breaker is off unless an operator adopts a budget, so
        # the two extra reads happen only when they can change the answer.
        allowance = objective_pass_budget()
        since = None
        if allowance > 0:
            approved_at = objective_adapter.last_approval_at(
                session, assessment_id, user.user_id, revision)
            since = objective_pass_count(
                ledger_engine, user.user_id, assessment_id,
                revision=revision, after=approved_at)
        state = objective_generation_state(
            ledger_engine, user.user_id, assessment_id,
            revision=revision,
            source_fingerprint=packet.get('source_fingerprint'),
            rows=rows,
            attempts_since_approval=since)
    except Exception:
        state = {'contract': 'bdj-objective-generation/2', 'eligible': False,
                 'reason': 'UNAVAILABLE', 'approved': 0, 'pending': 0,
                 'approve_cap': 3, 'remaining': 0, 'attempts': 0,
                 'pass_allowance': 0, 'passes_since_approval': 0,
                 'execution_state': None}

    # Reported beside manual eligibility, never merged into it. ``eligible``
    # above is capacity and decisions only; this block is the lifecycle ceiling
    # on the pass the system would perform unasked. A reader can therefore see
    # that the automatic pass is spent while manual generation is still offered,
    # which is the exact distinction the two owner instructions turn on.
    state['initial_automatic'] = _initial_automatic_state(
        session, ledger_engine, user, assessment_id)
    return state


def _require_current_proposal(engine, proposal_id, user, assessment_id,
                              payload: ProposalRequest, packet,
                              context_packet) -> dict:
    """Owner-scoped read plus the exact currentness checks the readback applies."""
    from sitewise.project1 import objective_adapter
    try:
        row = objective_adapter.read(engine, proposal_id, user.user_id)
    except WorkflowHeld as exc:
        raise _held(exc, _EXECUTION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None
    if row is None:
        raise _refused('BDJ_OBJECTIVE_PROPOSAL_NOT_FOUND', 404)

    confirmation = packet['confirmation']
    if (str(row.get('assessment_id')) != str(assessment_id) or
            str(row.get('confirmation_id')) != str(confirmation.get('confirmation_id')) or
            row.get('confirmation_revision') != payload.expected_revision or
            row.get('source_fingerprint') != packet.get('source_fingerprint') or
            str(row.get('context_id')) != str(payload.context_id) or
            row.get('context_packet_hash') != context_packet.get('packet_hash')):
        raise _refused('BDJ_OBJECTIVE_PROPOSAL_STALE')
    return row


def _recommendation(row: dict) -> dict:
    return {
        'recommendation_status': row['recommendation_status'],
        'problem_type': row['problem_type'],
        'problem': row['problem'],
        'research_objective': row['research_objective'],
        'reason': row['reason'],
        'source_refs': row['source_refs'],
    }


# --------------------------------------------------------------------------
# Evaluate
# --------------------------------------------------------------------------
@router.post('/assessments/{assessment_id}/objective-proposals/evaluate')
@router.post('/assessments/{assessment_id}/objective-proposals')
def evaluate_objective_proposals(
        assessment_id: UUID, payload: EvaluationRequest, user: Owner,
        session: SourceDatabase, packet_source: PacketSource,
        context_service: ContextService, engine: AuthorizedProposalStorageEngine,
        ledger_engine: AuthorizedLedgerEngine, response: Response):
    """Run one governed **live** objective evaluation, persist, read back.

    This handler is not a simulation. It composes the adopted ``TokenHarbor``
    adapter (below), and the attempt it reserves and dispatches is a real
    outbound POST to the configured provider; ``execution_mode`` is persisted as
    ``LIVE`` and the row records the provider identity. ``objective_simulation``
    supplies only the source-binding disclosure gate
    (``ObjectiveSimulationDisclosure.for_tokenharbour``), which is a name for the
    gate's origin, not a description of this pathway. The in-process simulator
    it once contained is retained for offline verification and the test suite,
    and this route never falls back to it.

    Exactly one attempt is dispatched per (source revision, context, policy):
    the run identity is deterministic, and the append-only ledger refuses a
    second ``BDJ`` attempt on the same run. A repeat call therefore returns the
    already-persisted set with ``execution.reused = true`` rather than
    dispatching again.
    """
    response.headers['Cache-Control'] = 'no-store'
    _require_objective_contract()
    packet, _, context_packet = _current_inputs(
        assessment_id=assessment_id, payload=payload, user=user, session=session,
        packet_source=packet_source, context_service=context_service)

    from sitewise.project1.m2v2_projection import resolve_source_contract
    contract = resolve_source_contract(packet['schema_version'])

    from sitewise.project1.prompts import PROMPTS, resolve_objective_arm

    # One resolution, one key, used everywhere below. ``payload.prompt_key`` is
    # ``None`` for every pre-existing caller, which yields the adopted prompt and
    # therefore the byte-identical behaviour they already have.
    try:
        objective_prompt_key = resolve_objective_arm(
            payload.prompt_key, default=contract.objective_prompt_key)
    except WorkflowHeld as exc:
        raise _refused('BDJ_OBJECTIVE_ARM_REFUSED', 409, reason=str(exc)) from None

    # CP-INT-06 / CP-INT-09: this route dispatches the prompt named above to a
    # live provider, and until now nothing on this path checked that the prompt
    # is adopted.
    #
    # `model_assisted.run_model_assisted` has enforced adoption since DD-182, but
    # this route does not go through it: it builds its own run, ledger, adapter
    # and disclosure. So the gate has to be called here as well. A standalone
    # probe that calls `require_objective_artifacts_adopted` and reports PASS is
    # therefore not evidence about this path at all -- it proves the pins agree
    # with the artefact, not that any execution consults them. This call is what
    # makes the pins binding.
    #
    # Placed before `ensure_objective_run`, matching the findings route's
    # ordering: `project1_ai.runs` is append-only, so a refusal after the run is
    # created leaves an orphan row that no later code can delete.
    from sitewise.project1.artifact_adoption import require_objective_artifacts_adopted
    try:
        require_objective_artifacts_adopted(objective_prompt_key)
    except WorkflowHeld as exc:
        # The refusal code is a closed identifier, so it is safe to surface. The
        # adopted prompt is never echoed back to the caller.
        raise _refused('BDJ_OBJECTIVE_PROMPT_NOT_ADOPTED', 409,
                       'The objective prompt this workflow would dispatch has no '
                       'adoption record covering the artefact that would run.',
                       reason=str(exc)) from None

    from sitewise.project1 import objective_adapter
    from sitewise.project1.bdj import BDJEngine
    from sitewise.project1.ledger import PostgresAttemptLedger
    from sitewise.project1.objective_proposal import (
        bind_to_business_context, validate_objective_proposal)
    from sitewise.project1.objective_simulation import ObjectiveSimulationDisclosure
    from sitewise.project1.provider import ModelRunner, TokenHarbor
    from sitewise.project1.runs import attempt_count, ensure_objective_run

    source_fingerprint = packet['source_fingerprint']
    confirmation_id = packet['confirmation']['confirmation_id']
    context_packet_hash = context_packet['packet_hash']
    confirmation = packet['confirmation']
    revision = payload.expected_revision

    # D-1: an explicit manual request is a new dispatch, not a replay of the
    # first one. No automatic pass precedes it -- nothing on this route
    # dispatches one -- so every call here is an explicit request, and each one
    # reserves a fresh attempt beside the earlier ones.
    #
    # The ledger's three slots bound ONE RUN, not the confirmation. A pass that
    # finds no genuine gap spends a slot without producing an approval, so three
    # slots are not enough to reach three approvals; a confirmed revision may
    # therefore hold several runs, one per *pass epoch*, each an independently
    # authorized execution binding over the same assessment, confirmation,
    # revision, source fingerprint and context. Nothing about the source changes,
    # so the entrepreneur never edits or reconfirms the declaration to continue.
    #
    # The only remaining operational limit is the cost breaker, which is off
    # unless an operator adopts a budget and which resets on every approval.
    from sitewise.core.config import objective_pass_budget
    from sitewise.project1 import objective_adapter
    from sitewise.project1.objective_cardinality import ATTEMPT_SLOTS_PER_RUN
    from sitewise.project1.runs import objective_pass_count

    try:
        allowance = objective_pass_budget()
        since = 0
        if allowance > 0:
            approved_at = objective_adapter.last_approval_at(
                session, assessment_id, user.user_id, revision)
            since = objective_pass_count(
                ledger_engine, user.user_id, assessment_id,
                revision=revision, after=approved_at)
    except WorkflowHeld as exc:
        raise _held(exc, _EXECUTION_HELD, 503, 'LEDGER_STORAGE_UNAVAILABLE') from None
    except ValueError:
        raise _refused(
            'BDJ_OBJECTIVE_PASS_BUDGET_INVALID', 503,
            'The operational generation budget is not a valid number, so no '
            'pass is dispatched rather than dispatching under an unknown limit.')

    if allowance > 0 and since >= allowance:
        raise _refused(
            'BDJ_OBJECTIVE_ATTEMPT_SLOTS_EXHAUSTED', 409,
            'The operational generation budget for this declaration is spent. '
            'Approve one of the proposals already listed, or ask an operator to '
            'raise the budget: it is a provider-cost control, not a limit on '
            'this assessment, and changing your declaration is not required.',
            budget={'allowance': allowance, 'used': since})

    # How many objectives this pass may propose, computed from what the owner has
    # already approved on this exact source. Read from the same rows the readback
    # renders, so the number the model is asked for and the number the page shows
    # cannot disagree. A read failure here is a refusal, not a default: proposing
    # against a guessed capacity would either exceed the cap or waste the pass.
    from sitewise.project1 import objective_cardinality
    existing_rows, _ = _current_rows(
        engine, session, assessment_id=assessment_id, user=user,
        revision=revision, context_id=payload.context_id,
        confirmation_id=confirmation_id,
        source_fingerprint=source_fingerprint,
        context_packet_hash=context_packet_hash)

    # E7: the objectives recorded under *earlier* confirmations. Comparison
    # material only -- they are never added to ``existing_rows``, never counted
    # toward capacity and never carried forward as approvals. A read failure
    # degrades to an empty history: the pass can run without it, and a broken
    # history read must not become a refusal to generate.
    try:
        prior_objectives = _history_rows(
            engine, session, assessment_id=assessment_id, user=user,
            confirmation_id=confirmation_id)
    except Exception:  # noqa: BLE001 - history is advisory, never a gate
        prior_objectives = []
    try:
        # Capacity is measured over the rows that still hold a slot, not over
        # every row the readback returned. An objective released by a recorded
        # withdrawal frees its slot; one that is merely affected does not.
        countable = _countable(existing_rows)
        capacity = objective_cardinality.plan(
            objective_cardinality.approved_count(countable),
            pending=objective_cardinality.pending_count(countable))
    except WorkflowHeld as exc:
        raise _refused('BDJ_OBJECTIVE_CAPACITY_UNAVAILABLE', 409,
                       reason=str(exc)) from None

    # An objective already awaiting a decision is refused before the attempt is
    # reserved. Two pending objectives would make "two of three approved" and
    # "one slot left" true at the same moment, and the owner would be deciding
    # between two proposals generated without knowing about each other.
    if capacity['pending'] > 0:
        raise _refused(
            'BDJ_OBJECTIVE_AWAITING_DECISION', 409,
            'A generated objective is still waiting for your approve or reject '
            'decision. Decide it before requesting another, so each objective '
            'is judged against the scope it would actually join.',
            capacity=capacity)

    # A pass with no room to propose anything is refused before the attempt is
    # reserved. Spending an authorization to return zero objectives by
    # construction would consume a grant and still leave the owner unable to
    # approve more.
    if capacity['propose'] == 0:
        raise _refused(
            'BDJ_OBJECTIVE_CAPACITY_EXHAUSTED', 409,
            'Three additional objectives are already approved for this '
            'confirmation, which is the maximum. Reject one to free a slot, or '
            'change the confirmed source.',
            capacity=capacity)

    # Is there any supported gap left to close? This is evidence, not a counter:
    # it asks whether every declaration that can establish a gap is already cited
    # by an objective in force. Asking *before* the dispatch is what stops a paid
    # call that can only end in `BDJ_OBJECTIVE_SOURCE_NOT_SUPPORTING`.
    #
    # Observed: MD-03209 revision 25 had exactly three establishing declarations
    # (M2V2-09, M2V2-11, M2V2-18) and the two approved objectives cited all
    # three, yet a pass was dispatched, the model had to cite a priced offer as
    # the gap, and validation refused it. Nothing about that ending was wrong
    # except that it cost a provider call to discover.
    #
    # A rejected objective commits no scope, so its declaration is free again and
    # this check passes -- which is what makes the refusal self-healing rather
    # than a lock.
    from sitewise.project1 import objective_proposal as _objective_proposal
    exhausted = _objective_proposal.unsupported_gap(
        packet.get('declarations') or (), existing_rows)
    if exhausted is not None:
        raise _refused(
            exhausted['code'], 409,
            ('No confirmed declaration establishes a research gap that is not '
             'already covered by an objective in force at this confirmation. '
             'Reject an objective to re-open the evidence it cites, or change '
             'the confirmed declaration.'
             if exhausted['reason'] == 'EVERY_ESTABLISHING_DECLARATION_IS_ALREADY_COVERED'
             else
             'No confirmed declaration in this confirmation establishes a '
             'research gap, so no additional objective can be supported. '
             'Change the confirmed declaration to record what you want to learn.'),
            gap=exhausted, capacity=capacity)

    # The adopted cloud adapter. The credential is read from settings and is not
    # caller-selectable; the key's presence decides whether a dispatch can
    # happen at all. Without it the adapter raises ``PROVIDER_NOT_CONFIGURED``,
    # which surfaces below as a 503 hold — the route does not fall back to the
    # offline simulator.
    provider = TokenHarbor(
        settings.tokenharbor_api_key,
        enabled=tokenharbor_available(),
        structured_mode=settings.tokenharbor_structured_mode,
        timeout=provider_timeout_seconds(),
        identity_exception=settings.tokenharbor_model_identity_exception)
    # Bound to the model actually configured on the adapter, so a substituted or
    # downgraded model is refused rather than inheriting this authorisation.
    source_disclosure = ObjectiveSimulationDisclosure.for_tokenharbour(
        model=provider.model,
        assessment_id=assessment_id, revision=revision,
        confirmation_id=str(confirmation['confirmation_id']),
        source_fingerprint=source_fingerprint,
        context_packet_hash=context_packet_hash,
        expected_schema_version=contract.schema_version)
    disclosure = _compose_disclosure(
        source_disclosure, ledger_engine=ledger_engine,
        user=user, assessment_id=assessment_id, revision=revision,
        confirmation=confirmation, source_fingerprint=source_fingerprint,
        context_packet_hash=context_packet_hash,
        prompt=PROMPTS[objective_prompt_key],
        provider=provider, packet_source=packet_source, session=session,
        packet=packet)
    # One bounded fallback attempt on the designated alternative model, built by
    # the adapter itself so every non-model term is identical. ``None`` here
    # would be the comparative arm: a prompt comparison must not silently become
    # a model comparison.
    from sitewise.project1 import model_fallback
    with_model = getattr(provider, 'with_model', None)
    fallback = None
    if callable(with_model):
        fallback = model_fallback.build(
            with_model,
            enabled=settings.tokenharbor_fallback_enabled,
            model=settings.tokenharbor_fallback_model)
    # Provisioning happens only for a pass that will actually be dispatched.
    # Every gate above — budget, pending decision, capacity — has already
    # refused, so a refused request leaves no `runs` row behind. `runs` is
    # append-only, so a row written before a refusal could never be removed.
    #
    # The epoch is a floor division of the revision-wide pass count: the fourth
    # pass of a confirmation lands in epoch 1, the seventh in epoch 2, and each
    # epoch is a normal run with slots 1..3.
    try:
        prior_for_revision = objective_pass_count(
            ledger_engine, user.user_id, assessment_id, revision=revision)
    except WorkflowHeld as exc:
        raise _held(exc, _EXECUTION_HELD, 503, 'LEDGER_STORAGE_UNAVAILABLE') from None

    # Owner decision, 2026-11-30: the cumulative attempt ceiling is WITHDRAWN.
    #
    # E2 briefly made the three-slot budget revision-wide, which is what refused
    # an assessment whose three attempts had already run. That ceiling is gone.
    # What remains is exactly what the decision retains:
    #
    # * the per-run slot bound 1..3 is *technical* -- it is the shape of the
    #   attempt ledger, and a further run is provisioned for a further pass. It
    #   is never a limit on how many passes a confirmation may make.
    # * the repeated identical request is refused before dispatch (E1), so a
    #   withheld pass cannot be re-sent and cannot burn spend.
    # * the operational cost breaker (``objective_pass_budget``) is the financial
    #   control, and approval capacity (``APPROVED_CAP``) is the real limit.
    #
    # Historical attempt counts are therefore never consulted as a gate again:
    # ``prior_for_revision`` is read only to select the epoch, and the ceiling
    # that made an assessment with three spent attempts un-generatable is gone.
    try:
        pass_epoch = prior_for_revision // ATTEMPT_SLOTS_PER_RUN
        run_id = ensure_objective_run(
            ledger_engine, user.user_id, assessment_id, revision,
            source_fingerprint, context_packet_hash,
            prompt_key=objective_prompt_key,
            # Versioned policy identity: a real cloud execution never shares a
            # run with a historical simulated one, so it can neither reuse the
            # simulator's attempt slot nor redispatch across a policy change.
            provider=PROVIDER_NAME,
            pass_epoch=pass_epoch)
        prior_attempts = attempt_count(ledger_engine, user.user_id, run_id)
    except WorkflowHeld as exc:
        raise _held(exc, _EXECUTION_HELD, 503, 'LEDGER_STORAGE_UNAVAILABLE') from None

    dispatch_slot = int(prior_attempts) + 1
    if dispatch_slot > ATTEMPT_SLOTS_PER_RUN:
        # Reachable only when another request filled this binding between the
        # epoch calculation and this read. Refuse rather than reuse a slot; the
        # next request lands in the following epoch.
        raise _refused(
            'BDJ_OBJECTIVE_ATTEMPT_SLOTS_EXHAUSTED', 409,
            'Another generation request filled this execution binding first. '
            'Request the pass again and a further binding is opened for it.',
            execution={'run_id': str(run_id)})

    ledger = PostgresAttemptLedger(ledger_engine, user.user_id, run_id)
    runner = ModelRunner(provider, ledger, PROMPTS, disclosure=disclosure,
                         fallback=fallback)
    # ``rules=None`` is deliberate and truthful: the deterministic detector does
    # not author objective proposals, and ``bdj-objective-proposal/1`` has no
    # rule_id field, so there is no rule vocabulary to police here. Loading the
    # BDJ findings ruleset would only add an unrelated configuration dependency.
    engine_bdj = BDJEngine(rules=None, model_runner=runner)

    # Findings already recorded for this assessment, offered to the arm as
    # candidate material. This is a read of a *different* result family, so it is
    # allowed to fail without stopping generation: an objective can be proposed
    # with no prior review at all. What it must not do is fail silently -- the
    # outcome is recorded in the execution block as a code, so "no eligible
    # finding" and "could not read the findings" never look the same.
    prior_findings, prior_findings_state = _prior_findings(
        ledger_engine, user.user_id, run_id, assessment_id)

    # The dispatch slot is passed ONLY above slot 1, so the first dispatch on a
    # fresh run keeps the exact call shape it always had — the same rule the
    # engine applies to its own runner call.
    slot_kwargs = ({'attempt_slot': dispatch_slot}
                   if dispatch_slot > 1 else {})
    # E1/E3: refuse an ineffective repeat *before* the provider is called.
    #
    # A pass the duplicate guard withholds writes no row, so the next attempt
    # rebuilds a byte-identical request; at temperature 0 that returns the same
    # answer and is withheld again, forever. The request hash is the request's
    # identity, so recognising it here costs nothing and consumes no attempt, no
    # authorization and no budget.
    #
    # The prior attempt is captured rather than passed through the exception, so
    # the refusal can say whether an identical request is still in flight (a
    # duplicate submission) or already finished without adding anything (a
    # request that cannot produce a different answer).
    identical: dict = {}

    def _guard_identical_request(stage, request_hash):
        # A ledger that cannot answer is not evidence of a repeat: the guard
        # proceeds rather than refusing, exactly as ``prior_request`` returns
        # ``None`` when history is unreadable. That also keeps every ledger
        # double that predates this method working unchanged.
        prior_request = getattr(ledger, 'prior_request', None)
        if not callable(prior_request):
            return
        prior = prior_request(stage, request_hash)
        if prior is None:
            return
        # Normalised to JSON scalars here: this dict goes into an HTTP error
        # detail, and the ledger returns a UUID and a timestamp.
        reserved_at = prior.get('reserved_at')
        identical.update({
            'run_id': str(prior.get('run_id')),
            'attempt_no': int(prior.get('attempt_no') or 0),
            'reserved_at': (reserved_at.isoformat()
                            if hasattr(reserved_at, 'isoformat') else reserved_at),
            'outcome': prior.get('outcome'),
        })
        identical['request_sha256'] = request_hash
        raise WorkflowHeld(_IDENTICAL_RETRY)

    try:
        result = engine_bdj.propose_objectives(
            packet,
            recheck_current=lambda: packet_source(
                session, user, assessment_id, revision)['source_fingerprint'],
            context_packet=context_packet, context_id=str(payload.context_id),
            # The arm the route resolved. Passing it explicitly is what makes the
            # selection real: without it the engine re-derives the adopted prompt
            # from the packet and the caller's choice is discarded.
            prompt_key=objective_prompt_key,
            prior_findings=prior_findings,
            objective_request=capacity,
            # What the assessment already holds, so the model can avoid repeating
            # one. The server still refuses a repeat (below); this only makes the
            # honest answer the easy one.
            existing_objectives=existing_rows,
            # What earlier confirmations held, for comparison only (E7).
            prior_objectives=prior_objectives,
            pre_dispatch=_guard_identical_request,
            **slot_kwargs)
    except WorkflowHeld as exc:
        if str(exc) == _IDENTICAL_RETRY:
            in_flight = identical.get('outcome') is None
            # Why the previous attempt produced nothing. A refusal that says
            # only "repeating would return the same answer" is true and useless:
            # the owner cannot tell a duplicate from a validator refusal, and
            # those need different actions (DD-212).
            prior_ending = None
            try:
                from sitewise.project1 import objective_disposition as _disp
                prior_ending = _disp.latest_for_assessment(
                    ledger_engine, actor_id=user.user_id,
                    assessment_id=assessment_id)
            except Exception:  # noqa: BLE001 - a diagnostic never fails the refusal
                prior_ending = None
            cause = (prior_ending or {}).get('validation_detail')
            if cause:
                message = (
                    'This exact request has already been evaluated and its '
                    f'answer was refused by validation ({cause}), so repeating '
                    'it unchanged would return the same refused answer and '
                    'spend another provider call. Nothing was dispatched. '
                    'Change the confirmed declaration, or decide the objective '
                    'on record, and the next pass will be a different request.')
            else:
                message = (
                    'This exact request has already been evaluated and added no '
                    'new objective, so repeating it would return the same '
                    'answer. Approve or reject the objective on record, change '
                    'the confirmed declaration, or free a slot, and a further '
                    'pass will be a genuinely different request.')
            raise _refused(
                _IDENTICAL_RETRY, 409,
                ('An identical generation request is already in flight for this '
                 'confirmation. Nothing was dispatched a second time.'
                 if in_flight else message),
                prior=identical, prior_ending=prior_ending,
                execution={'run_id': str(run_id),
                           'attempt_no': prior_attempts,
                           'dispatched': False}) from None
        raise _held(exc, _EXECUTION_HELD, 503, 'BDJ_OBJECTIVE_EXECUTION_HELD') from None

    execution = _execution_block(
        runner=runner, run_id=run_id, ledger_engine=ledger_engine,
        actor_id=user.user_id, reused=False,
        context_packet_hash=context_packet_hash,
        prompt_key=objective_prompt_key,
        model_provider=PROVIDER_NAME,
        prior_findings_state=prior_findings_state)

    outcome = result.get('outcome')
    if outcome == 'stale':
        raise _refused('BDJ_OBJECTIVE_SOURCE_STALE', 409,
                       'The confirmed M2 source changed during evaluation.',
                       execution=execution)
    if outcome == 'held':
        code = _checkpoint_reason(result, 2) or 'BDJ_OBJECTIVE_MODEL_REQUIRED'
        raise _refused('BDJ_OBJECTIVE_EXECUTION_HELD', 503, reason=code,
                       execution=execution)
    if outcome != 'reviewed':
        code = _checkpoint_reason(result, 4) or 'CANDIDATE_VALIDATION_FAILED'
        # DD-212: keep what the model proposed and which field the validator
        # rejected. Without this the owner is told "validation refused" and
        # nothing else -- the raw response is not retained on this path, so the
        # refusal was uninvestigable after the fact.
        _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition='VALIDATION_REFUSED', validation_detail=str(code)[:200],
            detail={'diagnostics': list(result.get('diagnostics') or [])[:12],
                    'refused_objectives': list(
                        result.get('refused_objectives') or [])[:3]})
        raise _refused('BDJ_OBJECTIVE_CANDIDATE_REJECTED', 422, reason=code,
                       execution=execution)

    # The engine already validated and bound its own output; re-proving both at
    # the persistence boundary keeps a caller from persisting an unbound set.
    # The pass ceiling is re-applied here for the same reason: this boundary is
    # the last place before the rows are written, and a ceiling enforced only
    # inside the engine would be a ceiling a different engine could ignore.
    try:
        proposal = validate_objective_proposal(
            {'contract_version': result['contract_version'],
             'recommendations': result['proposals']}, packet,
            max_recommendations=capacity['propose'])
        bound = bind_to_business_context(
            proposal, context_packet=context_packet,
            context_id=str(payload.context_id))
    except ValidationError:
        _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition='VALIDATION_REFUSED',
            validation_detail='CANDIDATE_VALIDATION_FAILED')
        raise _refused('BDJ_OBJECTIVE_CANDIDATE_REJECTED', 422,
                       reason='CANDIDATE_VALIDATION_FAILED') from None
    except WorkflowHeld as exc:
        raise _refused('BDJ_OBJECTIVE_BINDING_REFUSED', 409, reason=str(exc)) from None

    if (bound.context_packet_hash != context_packet_hash or
            str(result.get('context_packet_hash')) != context_packet_hash or
            str(result.get('context_id')) != str(payload.context_id)):
        raise _refused('BDJ_OBJECTIVE_CONTEXT_SOURCE_MISMATCH', 409)

    # An objective the assessment already holds is not stored a second time.
    # The engine refuses a response that repeats *itself*; this refuses a pass
    # that repeats an *earlier* pass, against approved, pending and rejected rows
    # alike. Dropping the repeat rather than refusing the whole pass is
    # deliberate: the attempt is already spent by the time the output exists, and
    # a 4xx here would leave the owner with neither the objective nor a way to
    # ask again at this revision. What was dropped is reported instead, with the
    # state that blocked it, so the page can say which objective it repeated.
    from sitewise.project1 import objective_duplicates as duplicates_module
    # ``dict(entry, basis=...)`` copies rather than mutates, so the module's
    # documented return shape is unchanged for every other caller.
    duplicates = [dict(entry, basis=entry.get('basis', 'TEXT'))
                  for entry in duplicates_module.find(bound.proposals, existing_rows)]
    # DD-201. Comparing sentences cannot see a restatement, which is how a real
    # model reached 3/3 with only two distinct research needs. Compare the need as
    # well -- same declarations, same problem type, reworded -- and report which
    # basis fired, because "it repeated this objective, for this reason" is what
    # lets the owner act; a bare count does not.
    matched_index = {entry['index'] for entry in duplicates}
    from sitewise.core.config import settings as _settings
    if _settings.project1_objective_construct_duplicates_enabled:
        for entry in duplicates_module.find_construct(bound.proposals, existing_rows):
            if entry['index'] not in matched_index:
                duplicates.append(entry)
                matched_index.add(entry['index'])
    # E7: a repeat of an objective approved under an *earlier* confirmation.
    #
    # The comparison is revision-aware and deliberately narrow: only approved or
    # pending history blocks, because a rejected objective may legitimately be
    # proposed again once the source has changed. The entry keeps ``basis``
    # 'TEXT' — the disposition store's CHECK accepts only TEXT and CONSTRUCT —
    # and carries ``origin_revision`` beside it, so the page can say *which*
    # revision the objective it repeated came from rather than reporting a bare
    # duplicate.
    historical = [row for row in prior_objectives
                  if str(row.get('review_state') or '').upper()
                  in ('APPROVED', 'CANDIDATE')]
    if historical:
        origin_by_proposal = {str(row.get('proposal_id')): row.get('origin_revision')
                              for row in historical}
        for entry in duplicates_module.find(bound.proposals, historical):
            if entry['index'] in matched_index:
                continue
            entry['basis'] = 'TEXT'
            entry['historical'] = True
            entry['origin_revision'] = origin_by_proposal.get(
                str(entry.get('proposal_id')))
            duplicates.append(entry)
            matched_index.add(entry['index'])

    if duplicates:
        dropped = {entry['index'] for entry in duplicates}
        bound = bound.model_copy(update={
            'proposals': [rec for position, rec in enumerate(bound.proposals)
                          if position not in dropped]})

    # DD-209/DD-210: an attempt that produced no row is a *disposition*, not a
    # persistence failure. Distinguish "the duplicate guard withheld everything"
    # from "the model legitimately proposed nothing" -- both spend a slot, and
    # until now both were reported as RETURNED_NOT_PERSISTED.
    if not bound.proposals:
        ending = ('DUPLICATE_WITHHELD' if duplicates else 'ZERO_RECOMMENDATION')
        disposition_echo = _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition=ending, proposal_count=0,
            withheld_count=len(duplicates) or None,
            duplicate_basis=(duplicates[0].get('basis') if duplicates else None))
    else:
        disposition_echo = None

    # Truthful provenance. A real dispatch is recorded as LIVE, with the model the
    # adapter requested and — when the provider envelope reported one — the model
    # it returned. ``model_provider`` names the adapter, not the model.
    identity = provider.last_identity or {}
    dispatch_record = provider.last_execution or {}
    # The receipt may not name the attempt yet (it is written on return). The
    # reservation number is known before dispatch — it is the count of prior
    # attempts plus this one — so fall back to it rather than writing half an
    # identity, which the adapter refuses by design.
    persisted_attempt_no = execution.get('attempt_no')
    if persisted_attempt_no is None and execution.get('run_id') is not None:
        persisted_attempt_no = int(prior_attempts) + 1
    try:
        written = objective_adapter.persist(
            engine, bound, owner_user_id=user.user_id,
            evaluation_id=uuid4(), assessment_id=assessment_id,
            confirmation_revision=revision,
            confirmation_id=str(confirmation['confirmation_id']),
            source_fingerprint=source_fingerprint,
            prompt_version=PROMPTS[objective_prompt_key].version,
            execution_mode='LIVE', model_provider=PROVIDER_NAME,
            model_requested=dispatch_record.get('model_requested') or provider.model,
            model_returned=identity.get('returned_model'),
            # The ledger identity of *this* execution, taken from the block the
            # route already reports. Persisted only where the schema holds it;
            # the adapter says which happened (CP-FINAL-02).
            run_id=execution.get('run_id'),
            attempt_no=persisted_attempt_no)
    except WorkflowHeld as exc:
        _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition='PERSISTENCE_FAILED', validation_detail=str(exc)[:200])
        raise _held(exc, _EXECUTION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition='PERSISTENCE_FAILED',
            validation_detail='PERSISTENCE_EXCEPTION')
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None

    created = {row['proposal_id']: bool(row['created']) for row in written}
    # The disposition describes what this pass *persisted*, so the count is the
    # surviving recommendation set, not the number of rows newly inserted. A
    # pass whose recommendations were all already stored inserts nothing; using
    # the insert count wrote ``PERSISTED`` with 0, which the store's own
    # invariant refuses, and the refusal surfaced as a 500 on a legitimate
    # replay (E9).
    #
    # ``disposition_echo`` is deliberately NOT reset here: the withheld or
    # zero-recommendation ending was recorded above, and clearing it would report
    # a pass that produced nothing as a pass with no disposition at all.
    if bound.proposals:
        disposition_echo = _record_objective_disposition(
            ledger_engine, user.user_id, execution,
            assessment_id=assessment_id, prior_attempts=prior_attempts,
            disposition='PERSISTED', proposal_count=len(bound.proposals))
    rows, _ = _current_rows(
        engine, session, assessment_id=assessment_id, user=user,
        revision=revision, context_id=payload.context_id,
        confirmation_id=confirmation_id,
        source_fingerprint=source_fingerprint,
        context_packet_hash=context_packet_hash)

    return _evaluation_envelope(
        packet=packet, payload=payload, rows=rows, created=created,
        execution=execution, checkpoints=result.get('checkpoints') or [],
        capacity=capacity, duplicates=duplicates,
        disposition=disposition_echo)


def _record_objective_disposition(ledger_engine, actor_id, execution, *,
                                  assessment_id, prior_attempts, disposition,
                                  proposal_count=0, withheld_count=None,
                                  duplicate_basis=None,
                                  validation_detail=None, detail=None) -> dict | None:
    """Record how this attempt actually ended (DD-209/DD-210).

    Returns the echo for the response -- ``{'disposition': ..., 'recorded': ...}``
    -- or ``None`` when the attempt identity is unknown (a refusal that happened
    before any reservation). Recording failure never fails the request: the
    attempt already has its receipt, and a 503 here would discard a real
    provider answer to save a diagnostic. ``recorded=False`` is the observable
    signal that the disposition store is absent or refused the write.
    """
    from sitewise.project1 import objective_disposition

    run_id = execution.get('run_id')
    if run_id is None:
        return None
    attempt_no = execution.get('attempt_no')
    if attempt_no is None:
        attempt_no = int(prior_attempts) + 1
    written = objective_disposition.record(
        ledger_engine, actor_id=actor_id, run_id=run_id,
        attempt_no=attempt_no, assessment_id=assessment_id,
        disposition=disposition, proposal_count=proposal_count,
        withheld_count=withheld_count, duplicate_basis=duplicate_basis,
        validation_detail=validation_detail, detail=detail)
    return {'disposition': disposition, 'recorded': bool(written)}


class _BothGates:
    """Runs every supplied disclosure gate. All of them must pass.

    Neither gate replaces the other: the source-binding gate proves the packet
    matches what was authorised, and the registered gate proves an owner
    decision covers this exact source leaving the boundary.
    """

    def __init__(self, *gates):
        self.gates = gates

    def require_current(self, stage, packet, endpoint, model):
        for gate in self.gates:
            gate.require_current(stage, packet, endpoint, model)

    def require_request(self, provider, prompt, messages, output_type):
        for gate in self.gates:
            if hasattr(gate, 'require_request'):
                gate.require_request(provider, prompt, messages, output_type)


def _prior_findings(ledger_engine, actor_id, run_id, assessment_id):
    """Read the assessment's latest reviewed findings for the objective arm.

    Returns ``(findings, state)``. ``state['state']`` is one of ``READ``,
    ``NONE_RECORDED`` or ``UNAVAILABLE``; when the read held, ``state['reason']``
    carries the refusal code (a closed identifier, never source text). The arm
    proceeds in all three cases; only ``READ`` with eligible findings changes its
    input.
    """
    from sitewise.project1.result_store import BdjResultStore
    from sitewise.project1.key_custody import LocalKeyCustody

    try:
        # Construction is inside the guard as well: opening the custody root can
        # fail, and an unwritable key store must not turn into a missing objective.
        store = BdjResultStore(ledger_engine, actor_id, run_id,
                               payload_custody=LocalKeyCustody())
        latest = store.latest_findings(assessment_id)
    except WorkflowHeld as exc:
        # Recorded, not swallowed. Generation continues because a missing
        # findings read must not turn into a missing objective.
        return (), {'state': 'UNAVAILABLE', 'reason': str(exc)}
    if latest['result_id'] is None:
        return (), {'state': 'NONE_RECORDED'}
    return latest['findings'], {'state': 'READ', 'result_id': str(latest['result_id']),
                                'finding_count': len(latest['findings'])}


def _compose_disclosure(source_disclosure, *, ledger_engine, user,
                        assessment_id, revision, confirmation,
                        source_fingerprint, context_packet_hash, prompt,
                        provider, packet_source, session, packet):
    """Compose every disclosure gate a dispatch must satisfy.

    **There is no switch that removes the assessment-bound requirement.** A real
    cloud dispatch happens only through the ``TokenHarbor`` adapter, so the
    requirement is bound to that adapter rather than to a flag: if the composed
    provider is a ``TokenHarbor`` instance, ``RegisteredObjectiveDisclosure`` is
    always added. Provider-enabled but authorisation-absent therefore holds
    closed instead of dispatching.

    A substituted adapter (the offline test double) is not a cloud dispatch and
    is returned with the source-binding gate alone, which is what keeps the test
    suite network-free without weakening the production path. The route builds
    its own provider, so this is not a caller-selectable escape.

    The data class both gates record is **derived from the packet's own
    instrument authorisation** (``data_classification.for_packet``), never
    assumed. An assessment whose instrument state cannot be established is
    refused here rather than described as synthetic.
    """
    if not isinstance(provider, CloudTokenHarbor):
        return source_disclosure

    from sitewise.project1.consent_authorization import ConsentAuthorization
    from sitewise.project1.data_classification import for_packet
    from sitewise.project1.database_identity import verify_workflow_database
    from sitewise.project1.disclosure import RegisteredObjectiveDisclosure
    from sitewise.project1.provider import ENDPOINT
    from sitewise.project1.synthetic_trial_registry import (
        PrivateSyntheticTrialRegistry,
    )

    try:
        data_class = for_packet(packet)
    except WorkflowHeld as exc:
        # Fail closed before anything is composed or dispatched. This is the one
        # place the class is decided for the objective route, so an
        # unestablished class cannot reach a gate that would default it.
        raise _refused('BDJ_OBJECTIVE_DATA_CLASSIFICATION_UNESTABLISHED', 409,
                       'This assessment\'s data classification could not be '
                       'established, so no external dispatch was authorised.',
                       reason=str(exc)) from None

    registry = PrivateSyntheticTrialRegistry(
        ledger_engine, user.user_id,
        verify_private_instance=lambda s: verify_workflow_database(
            s, private_only=True))

    def current_source():
        projection = packet_source(session, user, assessment_id, revision)
        return {
            'owner_id': str(user.user_id),
            'assessment_id': str(projection['assessment_id']),
            'revision': projection['assessment_revision'],
            'confirmation_id': str(
                projection['confirmation']['confirmation_id']),
            'source_fingerprint': projection['source_fingerprint'],
        }

    def read_confirmation_snapshot():
        """The owner's recorded decision, read from their own confirmation."""
        from sitewise.repositories.m2_repository import SqlModelM2Repository
        row = SqlModelM2Repository(session).get_confirmation(
            UUID(str(confirmation['confirmation_id'])), user.user_id)
        return (row or {}).get('snapshot_json') if row else None

    # The operator no longer composes terms by hand: they are derived from the
    # permission the owner recorded when confirming. Deriving writes nothing,
    # so this route can observe a grant but never create one.
    consent = ConsentAuthorization(
        read_confirmation=read_confirmation_snapshot,
        current_source=current_source,
        owner_id=user.user_id, assessment_id=assessment_id, revision=revision,
        confirmation_id=str(confirmation['confirmation_id']),
        source_fingerprint=source_fingerprint,
        context_packet_hash=context_packet_hash,
        prompt=prompt, endpoint=ENDPOINT, model=provider.model,
        data_class=data_class)

    return _BothGates(
        source_disclosure,
        RegisteredObjectiveDisclosure(
            registry=registry, current_source=current_source,
            owner_id=user.user_id, assessment_id=assessment_id,
            revision=revision,
            confirmation_id=str(confirmation['confirmation_id']),
            source_fingerprint=source_fingerprint,
            context_packet_hash=context_packet_hash,
            prompt=prompt, endpoint=ENDPOINT, model=provider.model,
            data_class=data_class,
            consent=consent))


def _execution_block(*, runner, run_id, ledger_engine, actor_id,
                     reused: bool, context_packet_hash: str,
                     prompt_key: str = 'BDJ_OBJECTIVE',
                     model_provider: str | None = None,
                     prior_findings_state: dict | None = None) -> dict:
    from sitewise.project1.prompts import PROMPTS
    from sitewise.project1.runs import latest_receipt

    receipt = None
    try:
        receipt = latest_receipt(ledger_engine, actor_id, run_id)
    except WorkflowHeld:
        receipt = None
    last = (runner.last_execution if runner is not None else None) or {}
    attempt_no, receipt_outcome, output_digest = receipt or (
        last.get('attempt_no'), last.get('receipt_outcome'),
        last.get('output_sha256'))

    # Provenance is reported from what the adapter actually did, not assumed. A
    # real POST sets ``dispatched``; nothing on this route sets it otherwise.
    # The persisted vocabulary (LIVE / SIMULATED / DETERMINISTIC) is mirrored
    # here so the response and the row cannot disagree.
    #
    # The last-resort label is the *adopted provider name*, not the simulator's
    # model name: a reused run read back from the ledger without a runner still
    # names the provider this route actually composes. ``model_provider`` is a
    # provider identity, so a model name never belonged in this field.
    dispatched = bool(last.get('dispatched', False))
    return {
        'execution_mode': (last.get('execution_mode')
                           or ('LIVE' if dispatched else 'SIMULATED')),
        'model_provider': (model_provider or last.get('model_provider')
                           or last.get('provider') or PROVIDER_NAME),
        'model_requested': last.get('model_requested'),
        'model_returned': last.get('model_returned'),
        'dispatched': dispatched,
        'run_id': str(run_id),
        'attempt_no': attempt_no,
        'prompt_version': last.get('prompt_version',
                                   PROMPTS[prompt_key].version),
        'prompt_sha256': last.get('prompt_sha256'),
        'request_sha256': last.get('request_sha256'),
        'output_sha256': output_digest or last.get('output_sha256'),
        'receipt_outcome': receipt_outcome,
        'reused': reused,
        'context_packet_hash': context_packet_hash,
        # Whether the arm was offered prior findings, and if not, why. Present
        # only on the path that actually composes an intake, so a reused run
        # does not claim an intake it never performed.
        **({'prior_findings': prior_findings_state}
           if prior_findings_state is not None else {}),
    }


def _evaluation_envelope(*, packet, payload: ProposalRequest, rows, created,
                         execution, checkpoints, capacity=None,
                         duplicates=(), disposition=None) -> dict:
    confirmation = packet['confirmation']
    context_packet_hash = execution.get('context_packet_hash')
    proposals = []
    for row in rows:
        entry = {'proposal_id': str(row['proposal_id']),
                 'created': created.get(str(row['proposal_id']))}
        entry.update(_recommendation(row))
        entry['review_state'] = row['review_state']
        # Same per-objective verdict the readback carries, so a freshly generated
        # proposal cannot be rendered with less scope information than one loaded
        # from the list.
        entry['applicability'] = row.get('applicability')
        entry['holds_slot'] = bool(row.get('holds_slot'))
        proposals.append(entry)
    return {
        'contract_version': 'bdj-objective-proposal/2',
        'assessment_id': str(packet['assessment_id']),
        'confirmation_id': str(confirmation.get('confirmation_id')),
        'confirmation_revision': payload.expected_revision,
        'context_id': str(payload.context_id),
        'context_packet_hash': context_packet_hash,
        'source_fingerprint': packet['source_fingerprint'],
        'outcome': 'reviewed',
        'proposal_count': len(proposals),
        'proposals': proposals,
        # Additive: the objectives this pass proposed that the assessment already
        # held, with the state that blocked each one. They are not stored again,
        # so a reader who sees an empty proposal list is owed the reason.
        'duplicates': list(duplicates),
        # DD-209/DD-210: which ending this attempt actually had, so a reader can
        # tell "the guard withheld a repeat" from "the write failed".
        'disposition': disposition,
        # Additive: the cardinality the pass ran under, so a reader of this
        # response can tell what was asked for from what came back. ``None`` when
        # the route did not compute it (a reused pass), never a guess.
        'capacity': capacity,
        # DD-209/DD-210: which ending this attempt actually had, and whether the
        # disposition store accepted it. ``None`` when no disposition applies
        # (a normal persisted pass on a database without the table still reports
        # ``{'disposition': 'PERSISTED', 'recorded': False}``).
        'disposition': disposition,
        'execution': execution,
        'checkpoints': checkpoints,
        'finding_authority': 'CANDIDATE_ONLY',
        'status_contract': 'UNRECONCILED_PROPOSAL',
        'qj_execution': False,
        'qg_execution': False,
        **no_authority(),
    }


# --------------------------------------------------------------------------
# Readback
# --------------------------------------------------------------------------
@router.get('/assessments/{assessment_id}/objective-proposals/{proposal_id}')
def read_objective_proposal(
        assessment_id: UUID, proposal_id: UUID,
        expected_revision: Annotated[int, Query(ge=0)],
        context_id: UUID, user: Owner, session: SourceDatabase,
        packet_source: PacketSource, context_service: ContextService,
        engine: AuthorizedProposalStorageEngine, response: Response):
    """Owner-scoped authenticated readback, only while M2 and BCB are current."""
    response.headers['Cache-Control'] = 'no-store'
    payload = ProposalRequest(expected_revision=expected_revision,
                              context_id=context_id)
    packet, _, context_packet = _current_inputs(
        assessment_id=assessment_id, payload=payload, user=user, session=session,
        packet_source=packet_source, context_service=context_service)
    row = _require_current_proposal(
        engine, proposal_id, user, assessment_id, payload, packet, context_packet)

    return {
        'contract_version': row['contract_version'],
        'proposal_id': str(row['proposal_id']),
        'assessment_id': str(row['assessment_id']),
        'confirmation_id': str(row['confirmation_id']),
        'confirmation_revision': row['confirmation_revision'],
        'context_id': str(row['context_id']),
        'context_packet_hash': row['context_packet_hash'],
        'source_fingerprint': row['source_fingerprint'],
        'recommendation': _recommendation(row),
        'execution_mode': row['execution_mode'],
        'validation_status': row['validation_status'],
        # Persisted execution provenance for this exact row. Additive: these
        # columns were already stored, and the list route is unchanged. They let
        # a reader report which model produced the text it is displaying instead
        # of inferring it from the surrounding page.
        'execution': {
            'execution_mode': row['execution_mode'],
            'model_provider': row.get('model_provider'),
            'model_requested': row.get('model_requested'),
            'model_returned': row.get('model_returned'),
            'prompt_version': row.get('prompt_version'),
            'validation_status': row['validation_status'],
        },
        'review_state': row['review_state'],
        'finding_authority': 'CANDIDATE_ONLY',
        'status_contract': 'UNRECONCILED_PROPOSAL',
        'qj_execution': False,
        'qg_execution': False,
        **no_authority(),
    }


@router.get('/assessments/{assessment_id}/objective-proposals')
def list_objective_proposals(
        assessment_id: UUID,
        expected_revision: Annotated[int, Query(ge=0)],
        context_id: UUID, user: Owner, session: SourceDatabase,
        packet_source: PacketSource, context_service: ContextService,
        engine: AuthorizedProposalStorageEngine,
        ledger_engine: AuthorizedLedgerEngine, response: Response,
        limit: Annotated[int, Query(ge=1, le=100)] = 50):
    """Read current owner proposals via individually guarded adapter reads."""
    response.headers['Cache-Control'] = 'no-store'
    payload = ProposalRequest(expected_revision=expected_revision,
                              context_id=context_id)
    packet, _, context_packet = _current_inputs(
        assessment_id=assessment_id, payload=payload, user=user, session=session,
        packet_source=packet_source, context_service=context_service)

    from sitewise.project1 import objective_adapter
    from sitewise.project1 import objective_applicability as applicability
    from sitewise.project1 import objective_cardinality
    try:
        rows = objective_adapter.read_for_assessment(
            engine, assessment_id, user.user_id, expected_revision, limit)
    except AttributeError:
        raise _refused('PROPOSAL_READBACK_NOT_AVAILABLE', 503) from None
    except WorkflowHeld as exc:
        raise _held(exc, _EXECUTION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None

    confirmation_id = packet['confirmation']['confirmation_id']
    current, decision = _current_rows(
        engine, session, assessment_id=assessment_id, user=user,
        revision=expected_revision, context_id=context_id,
        confirmation_id=confirmation_id,
        source_fingerprint=packet.get('source_fingerprint'),
        context_packet_hash=context_packet.get('packet_hash'))

    entries = []
    for row in current:
        entry = {'proposal_id': str(row['proposal_id'])}
        entry.update(_recommendation(row))
        entry['review_state'] = row['review_state']
        # Why this objective is or is not current scope, per objective. Additive:
        # a client that ignores it renders exactly what it rendered before, but
        # one that reads it can say which declaration moved instead of showing a
        # bare list.
        entry['applicability'] = row.get('applicability')
        # The composed answer: decision state AND applicability. The per-outcome
        # flag says only whether the verdict releases the slot; this says whether
        # the objective is actually using one.
        entry['holds_slot'] = bool(row.get('holds_slot'))
        entries.append(entry)

    # The approval budget for this exact confirmation, derived from the rows
    # above. The page renders its selection control from this, so it cannot offer
    # more approvals than the decision route will accept.
    countable = _countable(current)
    capacity = objective_cardinality.plan(
        objective_cardinality.approved_count(countable),
        pending=objective_cardinality.pending_count(countable))
    return {
        'assessment_id': str(assessment_id),
        'context_id': str(context_id),
        'proposal_count': len(entries),
        'proposals': entries,
        'capacity': capacity,
        # Scope, stated rather than implied. ``current`` is this confirmation.
        # ``previous_confirmation`` is a *disclosure*, not a carry-forward: it
        # lists what the immediately preceding confirmation had approved and what
        # has become of it, and it contributes to neither the objective list nor
        # the capacity above. Automatic carry-forward is deliberately not
        # implemented -- an objective from a superseded confirmation is not
        # silently promoted, and it is not silently erased either.
        'scope': _scope_block(
            session, assessment_id=assessment_id, revision=expected_revision,
            confirmation_id=confirmation_id, decision=decision,
            contract=applicability.CONTRACT, engine=engine, user=user),
        # Whether the governed pass can still be performed for *this* exact
        # source revision and context packet. The client renders the generate
        # control from this and nothing else, so the button can never be offered
        # for a pass the route would refuse, nor hidden for one it would perform.
        'generation': _generation_state(
            session, ledger_engine, user, assessment_id,
            revision=expected_revision, packet=packet, rows=countable),
        'finding_authority': 'CANDIDATE_ONLY',
        'status_contract': 'UNRECONCILED_PROPOSAL',
        'qj_execution': False,
        'qg_execution': False,
        **no_authority(),
    }


# --------------------------------------------------------------------------
# Decision (approval) and admission
# --------------------------------------------------------------------------
def _record_derived_admission(engine, proposal_id, *, actor_id,
                              source_fingerprint) -> dict:
    """Record the derived admission that an APPROVED decision now implies.

    Kept as a separate function so the HTTP route stays a thin composition and
    tests can patch this one call. The admission service itself is unchanged:
    it still re-checks that the proposal is approved and source-current, still
    applies the issue-resolution policy, and still writes an append-only row.

    A refusal here is never a failure of the owner's decision — the decision is
    already committed — so this function does not raise. It used to return
    ``None`` for *every* outcome, which made "not attempted", "refused by
    policy" and "written" the same value on the wire; the owner then saw a bare
    ``HELD`` and no statement of what the server had actually done. The precise
    reason is now carried out, and the persisted state stays the authority for
    what the proposal *is*: the envelope's ``admission`` block still reads it
    from the row, never from this return value.

    Reconciling a refusal needs no second approval. ``record_admission`` is
    idempotent per proposal, and repeating the same APPROVED decision re-runs
    exactly this call; a later admission recorded by ``.../readmit`` supersedes
    the operative row rather than editing it.
    """
    from uuid import uuid4

    from sitewise.project1 import objective_admission
    from sitewise.project1.contracts import WorkflowHeld

    try:
        record = objective_admission.record_admission(
            engine, proposal_id, actor_id=actor_id, request_id=uuid4(),
            source_fingerprint=source_fingerprint, objective_id=None)
    except WorkflowHeld as exc:
        return {
            'attempted': True,
            'created': False,
            'state': 'REFUSED',
            # ``WorkflowHeld`` carries a safe fixed reason code as its message;
            # every branch that raises one uses that vocabulary, so this is a
            # code and not free text.
            'refusal_code': str(exc),
            'admission_id': None,
            'detail': (
                'The approval is recorded. The server did not record an '
                'objective admission for it, and this is the reason. No second '
                'approval is required to reconcile it.'),
        }
    return {
        'attempted': True,
        'created': bool(record.get('created')),
        'state': 'ADMITTED',
        'refusal_code': None,
        'admission_id': record.get('admission_id'),
        'detail': (
            'The approval is recorded and the objective admission it implies '
            'was written.' if record.get('created') else
            'The approval is recorded and an objective admission for it '
            'already existed; this call changed nothing.'),
    }


@router.post('/assessments/{assessment_id}/objective-proposals/{proposal_id}/decision')
def decide_objective_proposal(
        assessment_id: UUID, proposal_id: UUID, payload: DecisionRequest,
        user: Owner, session: SourceDatabase, packet_source: PacketSource,
        context_service: ContextService, engine: AuthorizedProposalStorageEngine,
        response: Response):
    """Record the entrepreneur's APPROVED/REJECTED decision.

    Append-only and one decision per proposal: repeating the same decision is
    idempotent, a conflicting decision is refused. Approval is *not* admission —
    the ``admission`` block is computed separately and reports ``HELD`` while
    the uncertainty-link contract is incomplete.
    """
    response.headers['Cache-Control'] = 'no-store'
    _require_objective_contract()
    packet, _, context_packet = _current_inputs(
        assessment_id=assessment_id, payload=payload, user=user, session=session,
        packet_source=packet_source, context_service=context_service)
    _require_current_proposal(
        engine, proposal_id, user, assessment_id, payload, packet, context_packet)

    from sitewise.project1 import objective_adapter
    try:
        decided = objective_adapter.decide(
            engine, proposal_id, actor_id=user.user_id, decision=payload.decision,
            source_fingerprint=packet['source_fingerprint'],
            context_packet_hash=context_packet['packet_hash'], note=payload.note)
    except WorkflowHeld as exc:
        raise _held(exc, _DECISION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None

    # Owner-facing admission was removed from the UI on owner instruction: the
    # approve/reject judgement is the only act asked of the owner. The governed
    # admission row is still required by Stage 3, the QG gate and the report, so
    # the server derives and records it here from the same APPROVED decision.
    # Derive-only: objective_id stays None, because asking the owner to pick a
    # construct is the dropdown that was removed. A policy refusal leaves the
    # approval intact and is reported truthfully by the decision envelope.
    derived = None
    resolution = None
    if payload.decision == 'APPROVED':
        derived = _record_derived_admission(
            engine, proposal_id, actor_id=user.user_id,
            source_fingerprint=packet['source_fingerprint'])
        # The admission is the server's own act, so the objective it implies is
        # resolved here too: one owner decision, one request, no second control.
        admission_id = (derived or {}).get('admission_id')
        if admission_id:
            resolution = _resolve_admitted_objective(
                actor_id=user.user_id, admission_id=admission_id)

    return _decision_envelope(
        engine, proposal_id, user, assessment_id, payload, packet,
        context_packet, decided=decided, derived_admission=derived,
        objective_resolution=resolution)


@router.get('/assessments/{assessment_id}/objective-proposals/{proposal_id}/decision')
def read_objective_decision(
        assessment_id: UUID, proposal_id: UUID,
        expected_revision: Annotated[int, Query(ge=0)],
        context_id: UUID, user: Owner, session: SourceDatabase,
        packet_source: PacketSource, context_service: ContextService,
        engine: AuthorizedProposalStorageEngine, response: Response):
    """Owner-scoped decision readback with the current admission state."""
    response.headers['Cache-Control'] = 'no-store'
    payload = ProposalRequest(expected_revision=expected_revision,
                              context_id=context_id)
    packet, _, context_packet = _current_inputs(
        assessment_id=assessment_id, payload=payload, user=user, session=session,
        packet_source=packet_source, context_service=context_service)
    row = _require_current_proposal(
        engine, proposal_id, user, assessment_id, payload, packet, context_packet)

    from sitewise.project1 import objective_adapter
    try:
        record = objective_adapter.read_decision(engine, proposal_id, user.user_id)
    except WorkflowHeld as exc:
        raise _held(exc, _DECISION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None
    if record is None:
        raise _refused('BDJ_OBJECTIVE_DECISION_NOT_FOUND', 404)

    return _decision_envelope(
        engine, proposal_id, user, assessment_id, payload, packet,
        context_packet, decided=None, record=record, review_state=row['review_state'])


@router.post(
    '/assessments/{assessment_id}/objective-proposals/{proposal_id}/admission')
def admit_objective_proposal(
        assessment_id: UUID, proposal_id: UUID, payload: AdmissionRequest,
        user: Owner, session: SourceDatabase, packet_source: PacketSource,
        context_service: ContextService, engine: AuthorizedProposalStorageEngine,
        response: Response):
    """Record the owner's admission that this gap is worth researching.

    This is the second, separate decision. ``APPROVED`` says "this objective is
    one I want"; ``ADMITTED`` says "the gap it cites is worth spending research
    on". Only the second may reach a QG eligibility check, and neither
    authorises QG execution on its own.

    Idempotent per proposal: a repeat returns the existing record with
    ``created = false`` rather than writing a second admission. The row is
    append-only and bound to a SHA-256 of the proposal content at admission time,
    so a later reader can prove the decision was about *this* objective.
    """
    response.headers['Cache-Control'] = 'no-store'
    _require_objective_contract()
    packet, _, context_packet = _current_inputs(
        assessment_id=assessment_id, payload=payload, user=user, session=session,
        packet_source=packet_source, context_service=context_service)
    _require_current_proposal(
        engine, proposal_id, user, assessment_id, payload, packet, context_packet)

    from sitewise.project1 import objective_admission
    try:
        record = objective_admission.record_admission(
            engine, proposal_id, actor_id=user.user_id, request_id=uuid4(),
            source_fingerprint=packet['source_fingerprint'],
            objective_id=getattr(payload, 'objective_id', None))
    except WorkflowHeld as exc:
        raise _held(exc, _ADMISSION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None

    return _admission_envelope(
        engine, proposal_id, user, assessment_id, payload, packet,
        context_packet, record=record)


@router.get(
    '/assessments/{assessment_id}/objective-proposals/{proposal_id}/admission')
def read_objective_admission(
        assessment_id: UUID, proposal_id: UUID,
        expected_revision: Annotated[int, Query(ge=0)],
        context_id: UUID, user: Owner, session: SourceDatabase,
        packet_source: PacketSource, context_service: ContextService,
        engine: AuthorizedProposalStorageEngine, response: Response):
    """Current admission state, derived from the record rather than asserted."""
    response.headers['Cache-Control'] = 'no-store'
    payload = ProposalRequest(expected_revision=expected_revision,
                              context_id=context_id)
    packet, _, context_packet = _current_inputs(
        assessment_id=assessment_id, payload=payload, user=user, session=session,
        packet_source=packet_source, context_service=context_service)
    _require_current_proposal(
        engine, proposal_id, user, assessment_id, payload, packet, context_packet)
    return _admission_envelope(
        engine, proposal_id, user, assessment_id, payload, packet,
        context_packet, record=None)


def _admission_envelope(engine, proposal_id, user, assessment_id,
                        payload: ProposalRequest, packet, context_packet, *,
                        record=None) -> dict:
    from sitewise.project1 import objective_adapter

    try:
        admission = objective_adapter.admission_status(
            engine, proposal_id,
            source_fingerprint=packet['source_fingerprint'],
            actor_id=user.user_id)
    except WorkflowHeld as exc:
        raise _held(exc, _ADMISSION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None

    confirmation = packet['confirmation']
    return {
        'contract_version': 'bdj-objective-admission/1',
        'proposal_id': str(proposal_id),
        'assessment_id': str(assessment_id),
        'confirmation_id': str(confirmation.get('confirmation_id')),
        'confirmation_revision': payload.expected_revision,
        'context_id': str(payload.context_id),
        'context_packet_hash': context_packet['packet_hash'],
        'source_fingerprint': packet['source_fingerprint'],
        'admission': admission,
        'admission_created': None if record is None else bool(record['created']),
        'admission_id': None if record is None else record['admission_id'],
        'approval_is_not_admission': True,
        'finding_authority': 'CANDIDATE_ONLY',
        'qj_execution': False,
        'qg_execution': False,
        **no_authority(),
    }


def _resolve_admitted_objective(*, actor_id, admission_id) -> dict:
    """Turn an admitted objective into a verified research objective.

    Owner instruction 2026-11-30: approval implies admission, and admission
    implies objective resolution. There is no second owner action — the manual
    admission control was removed earlier and is not reintroduced here. This
    runs immediately after the derived admission is written, inside the same
    request that recorded the approval.

    What it does, and nothing more:

    * reads the admission the server just wrote (owner-scoped);
    * refuses to invent a fixed objective when the admission binds none —
      ``BDJ_ADMISSION_BINDS_NO_FIXED_OBJECTIVE`` is reported instead;
    * calls the existing ``ConfirmationService.confirm_admitted_objective``,
      which re-verifies every identity against the current confirmation and
      writes the objective plus its ``bdj-admitted-objective/1`` provenance.

    A refusal never undoes the approval and never asks the owner to approve
    again: it returns the precise blocker so the page can state it. Nothing here
    authorises QG, fielding or publication.
    """
    from uuid import UUID as _UUID

    from sqlalchemy import text

    from sitewise.db.m2_session import m2_session_for
    from sitewise.domain.m2_provenance import M2ConfirmationConflict
    from sitewise.repositories.m2_repository import SqlModelM2Repository
    from sitewise.services.confirmation_service import ConfirmationService

    def refused(code, detail):
        return {'attempted': True, 'status': 'REFUSED', 'code': code,
                'objective_id': None, 'objective_version': None,
                'detail': detail}

    try:
        with m2_session_for(actor_id) as session:
            row = session.execute(text("""
                SELECT admission_id, decision, objective_id, policy_disposition,
                       confirmation_id, confirmation_revision
                FROM public.m2_bdj_objective_admissions
                WHERE admission_id = :aid AND actor_user_id = :uid
            """), {'aid': str(admission_id), 'uid': str(actor_id)}).mappings().one_or_none()
            if row is None:
                return refused('BDJ_ADMISSION_NOT_FOUND',
                               'The admission this approval implies could not be read.')
            if row['objective_id'] is None:
                return refused(
                    'BDJ_ADMISSION_BINDS_NO_FIXED_OBJECTIVE',
                    'The approved objective is not one of the six fixed objectives, '
                    'so it cannot become a measurement target yet.')
            if row['policy_disposition'] == 'ENTREPRENEUR_CLARIFICATION':
                return refused(
                    'BDJ_ADMISSION_CLARIFICATION_PENDING',
                    'The objective needs clarification before it can be registered.')
            try:
                objective = ConfirmationService(
                    repository=SqlModelM2Repository(session)
                ).confirm_admitted_objective(
                    _UUID(str(row['confirmation_id'])), actor_id,
                    int(row['confirmation_revision']),
                    admission_id=_UUID(str(row['admission_id'])))
            except M2ConfirmationConflict as exc:
                return refused(getattr(exc, 'code', 'BDJ_ADMISSION_REFUSED'), str(exc))
            except Exception as exc:  # noqa: BLE001 - a named state, not a 500
                return refused(type(exc).__name__, str(exc)[:200])
            return {
                'attempted': True,
                'status': 'RESOLVED',
                'code': 'OBJECTIVE_VERIFIED',
                'objective_id': str(objective.get('id')),
                'objective_version': str(objective.get('id')),
                'fixed_objective_id': row['objective_id'],
                'detail': ('The approved objective is registered as a verified '
                           'research objective for this confirmation.'),
            }
    except Exception as exc:  # noqa: BLE001 - the approval stands regardless
        return refused(type(exc).__name__, str(exc)[:200])


def _decision_envelope(engine, proposal_id, user, assessment_id,
                       payload: ProposalRequest, packet, context_packet, *,
                       decided=None, record=None, review_state=None,
                       derived_admission=None, objective_resolution=None) -> dict:
    from sitewise.project1 import objective_adapter

    if record is None:
        try:
            record = objective_adapter.read_decision(engine, proposal_id, user.user_id)
        except WorkflowHeld as exc:
            raise _held(exc, _DECISION_HELD, 503,
                        'PROPOSAL_STORAGE_UNAVAILABLE') from None
        except Exception:
            raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None
    if record is None:
        raise _refused('BDJ_OBJECTIVE_DECISION_NOT_FOUND', 404)

    if review_state is None:
        try:
            current = objective_adapter.read(engine, proposal_id, user.user_id)
        except Exception:
            current = None
        review_state = (current or {}).get('review_state')

    try:
        admission = objective_adapter.admission_status(
            engine, proposal_id,
            source_fingerprint=packet['source_fingerprint'],
            actor_id=user.user_id)
    except WorkflowHeld as exc:
        raise _held(exc, _DECISION_HELD, 503, 'PROPOSAL_STORAGE_UNAVAILABLE') from None
    except Exception:
        raise _refused('PROPOSAL_STORAGE_UNAVAILABLE', 503) from None

    confirmation = packet['confirmation']
    return {
        'contract_version': 'bdj-objective-proposal/2',
        'proposal_id': str(proposal_id),
        'assessment_id': str(assessment_id),
        'confirmation_id': str(confirmation.get('confirmation_id')),
        'confirmation_revision': payload.expected_revision,
        'context_id': str(payload.context_id),
        'context_packet_hash': context_packet['packet_hash'],
        'source_fingerprint': packet['source_fingerprint'],
        'decision': record['decision'],
        'decision_id': str(record['decision_id']),
        'decided_at': record.get('decided_at'),
        'note': record.get('note'),
        'decision_created': None if decided is None else bool(decided['created']),
        'review_state': review_state,
        'admission': admission,
        # What *this request* did about admission, as distinct from `admission`,
        # which reads the persisted state and therefore cannot say whether the
        # server tried. A refusal is reported here with its reason code so the
        # owner can see that the approval stands and why the derived admission
        # did not follow, without being asked to approve anything again.
        'derived_admission': derived_admission or {
            'attempted': False,
            'created': False,
            'state': 'NOT_ATTEMPTED',
            'refusal_code': None,
            'admission_id': None,
            'detail': 'Admission is derived only from an APPROVED decision.',
        },
        # Automatic objective resolution, reported beside the admission. An
        # approval is never rolled back because this refused; the code names the
        # precise eligibility blocker so the page can state it instead of asking
        # the owner to approve again.
        'objective_resolution': objective_resolution or {
            'attempted': False,
            'status': 'NOT_ATTEMPTED',
            'code': None,
            'objective_id': None,
            'objective_version': None,
            'detail': 'Objective resolution is attempted only for an APPROVED decision.',
        },
        'finding_authority': 'CANDIDATE_ONLY',
        'status_contract': 'UNRECONCILED_PROPOSAL',
        'qj_execution': False,
        'qg_execution': False,
        **no_authority(),
    }


# ---------------------------------------------------------------------------
# N04-C Decision 1: versioned objective re-admission
# ---------------------------------------------------------------------------
class ReadmissionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    confirmation_id: UUID


@router.post('/assessments/{assessment_id}/objective-admissions/{admission_id}/readmit')
def readmit_objective(assessment_id: UUID, admission_id: UUID,
                      payload: ReadmissionRequest, user: Owner, response: Response,
                      engine: AuthorizedProposalStorageEngine,
                      context_service: Annotated[object, Depends(
                          get_objective_context_service)]):
    """Bind an already-approved objective to the workflow's current context.

    This is the legitimate answer to "the snapshot moved". It creates a new
    admission row over the same approved proposal, with an explicit supersession
    edge; it never edits the historical admission and never authors a proposal.

    Only the owner may do it, and only against the context the business-context
    service currently calls current — not against whichever snapshot happens to
    make an admission lookup pass.
    """
    response.headers['Cache-Control'] = 'no-store'
    from sitewise.project1.objective_readmission import readmit

    actor = user.user_id
    # The business-context service takes a ContextActor, not a bare id: it needs
    # the role to scope the read as well as the owner.
    context_actor = ContextActor(user.user_id, rbac.canonical_role(user.role))
    try:
        status = context_service.status(assessment_id, payload.confirmation_id,
                                        context_actor)
    except ContextOperationHeld as exc:
        raise HTTPException(503, detail={'code': exc.code,
                                         'message': 'The business context could '
                                                    'not be verified.'}) from None
    if status.get('source_is_current') is not True:
        raise HTTPException(409, detail={
            'code': 'BCB_SOURCE_NOT_CURRENT',
            'message': 'The confirmation has no current, reproducible context.'})
    if status.get('context_compatible') is False:
        raise HTTPException(409, detail={
            'code': 'BCB_CONTEXT_NOT_REPRODUCIBLE',
            'message': 'The current context does not reproduce under this build.'})
    context_id = status.get('context_id')
    if not context_id:
        raise HTTPException(409, detail={
            'code': 'BCB_CONTEXT_NOT_PERSISTED',
            'message': 'No persisted business context exists to bind to.'})
    try:
        read = context_service.retrieve(assessment_id, context_id, context_actor)
    except ContextOperationHeld as exc:
        raise HTTPException(409, detail={'code': exc.code,
                                         'message': 'The current context could '
                                                    'not be read.'}) from None
    packet_hash = (read.get('packet') or {}).get('packet_hash')
    if not packet_hash:
        raise HTTPException(409, detail={
            'code': 'BCB_CONTEXT_HASH_UNAVAILABLE',
            'message': 'The current context carries no packet hash.'})

    try:
        result = readmit(engine, actor_id=actor, assessment_id=assessment_id,
                         admission_id=admission_id,
                         confirmation_id=payload.confirmation_id,
                         context_id=context_id,
                         context_packet_hash=packet_hash)
    except WorkflowHeld as exc:
        raise _held(exc, {}, 409, 'BDJ_OBJECTIVE_READMISSION_REFUSED') from None
    return {**result, 'confirmation_id': str(payload.confirmation_id),
            'qg_execution_authorized': False, 'fielding_authorized': False,
            'publication_authorized': False, 'scientifically_accepted': False}
