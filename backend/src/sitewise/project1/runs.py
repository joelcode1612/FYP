"""Idempotent run provisioning for the cloud-BDJ path.

``PostgresAttemptLedger.reserve()`` requires a ``project1_ai.runs`` row and no
production code created one, so the first live dispatch would fail before it
reached the provider. This module creates or reuses that row.

The identity is ``sha256(canonical({assessment_id, revision, policy_fingerprint}))``.
The policy fingerprint is derived from the *effective* policy (rules version +
prompt version + model), not a constant, so changing the model starts a new run
instead of silently reusing one computed under different terms.

``reserve()`` never compares assessment revisions. The run row is the only place
that binding exists, so the assertion after the conflict resolution is the only
thing that enforces it.
"""
from __future__ import annotations

import hashlib
import re
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlmodel import Session

from sitewise.core.config import settings
from sitewise.project1.contracts import WorkflowHeld, canonical
from sitewise.project1.principal import restricted_scope
from sitewise.project1.prompts import PROMPTS, QG_SELECTABLE_PROMPT_KEYS
from sitewise.project1.provider import MODEL
from sitewise.project1.qg_contract import CONTRACT_VERSION


def effective_policy_fingerprint(prompt_key: str = 'BDJ',
                                 rules_version: str | None = None) -> str:
    """Hash the effective policy, so a model change is a new work identity.

    ``prompt_key`` defaults to the M2V1 source prompt so every historical run
    identity is reproduced byte-identically. An M2V2 source evaluation passes
    its own key, which is what keeps two different prompts from sharing one
    run: otherwise the ledger's UNIQUE(run_id, stage) would treat the second
    prompt as a re-execution of the first.

    ``rules_version`` must be the ruleset that actually resolved for this
    instrument. It used to be read from the legacy global pin only, which is
    empty on an M2V2-only environment, so the run identity did not name the
    ruleset at all (DD-007). That mattered for single-use: the authorization row
    matches on (assessment, revision, fingerprint, ruleset, prompt), so once the
    identity is a function of the same tuple, one row can only ever map to one
    run and the ledger's reservation refuses the second attempt.
    """
    return hashlib.sha256(canonical({
        'rules_version': (settings.project1_rules_version
                          if rules_version is None else rules_version),
        'prompt_version': PROMPTS[prompt_key].version,
        'model': MODEL,
    }).encode('utf-8')).hexdigest()


def work_identity_for(assessment_id: UUID, revision: int,
                      policy_fingerprint: str) -> str:
    return hashlib.sha256(canonical({
        'assessment_id': str(assessment_id),
        'revision': revision,
        'policy_fingerprint': policy_fingerprint,
    }).encode('utf-8')).hexdigest()


def deterministic_policy_fingerprint(rules_version: str) -> str:
    """Hash the effective policy for a run that dispatches no provider.

    ``effective_policy_fingerprint`` mixes in a prompt version and a model,
    because for a model-assisted run both are genuinely part of what produced the
    result. A deterministic evaluation has neither, so reusing that function
    would write a prompt version and a model identity into the run identity of a
    run that used neither -- a fabricated provenance statement in the very column
    the audit trail reads.

    This function names the true inputs instead: the pinned ruleset, and the
    execution mode that says plainly that nothing was dispatched. It therefore
    also keeps a deterministic run in its own work identity, so it can never be
    confused with, or collide with, an Approach B run of the same revision.
    """
    return hashlib.sha256(canonical({
        'rules_version': rules_version,
        'execution_mode': 'DETERMINISTIC_RULE_EVALUATION',
        'prompt_version': None,
        'model': None,
    }).encode('utf-8')).hexdigest()


def ensure_run(engine, actor_id: UUID, assessment_id: UUID, revision: int,
               source_fingerprint: str, prompt_key: str = 'BDJ',
               rules_version: str | None = None,
               policy_fingerprint: str | None = None) -> UUID:
    """Provision or reuse the run for this assessment/revision/policy.

    Raises ``WORKFLOW_RUN_REVISION_MISMATCH`` if the conflict resolved to a row
    whose ``assessment_revision`` disagrees with the packet's, and
    ``RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED`` if the connection is not the
    restricted principal.
    """
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise WorkflowHeld('WORKFLOW_RUN_REVISION_INVALID')
    if not isinstance(source_fingerprint, str) or \
            not re.fullmatch(r'[a-f0-9]{64}', source_fingerprint):
        raise WorkflowHeld('WORKFLOW_RUN_FINGERPRINT_INVALID')

    # ``policy_fingerprint`` is supplied by a caller whose run has no prompt and
    # no model to hash (a deterministic evaluation). Deriving it from a prompt
    # key there would name a prompt that never ran, so the caller states it.
    policy = policy_fingerprint or effective_policy_fingerprint(prompt_key, rules_version)
    work_identity = work_identity_for(assessment_id, revision, policy)
    run_id = uuid4()
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            session.execute(text(
                'INSERT INTO project1_ai.runs (id, owner_user_id, assessment_id,'
                ' assessment_revision, source_fingerprint, policy_fingerprint,'
                ' work_identity) VALUES (:id, :actor, :assessment, :revision,'
                ' :source, :policy, :work)'
                ' ON CONFLICT (owner_user_id, work_identity) DO NOTHING'), {
                    'id': run_id, 'actor': actor_id, 'assessment': assessment_id,
                    'revision': revision, 'source': source_fingerprint,
                    'policy': policy, 'work': work_identity})
            row = session.execute(text(
                'SELECT id, assessment_revision, source_fingerprint FROM project1_ai.runs'
                ' WHERE owner_user_id=:actor AND work_identity=:work'), {
                    'actor': actor_id, 'work': work_identity}).one_or_none()
            if row is None:
                raise WorkflowHeld('WORKFLOW_RUN_NOT_FOUND')
            if row.assessment_revision != revision:
                # reserve() does not compare revisions; this is the only
                # enforcement of the packet/run binding.
                raise WorkflowHeld('WORKFLOW_RUN_REVISION_MISMATCH')
            if row.source_fingerprint != source_fingerprint:
                # A work identity can collide when source pins change without
                # a revision change. Never attach an attempt to the old source.
                raise WorkflowHeld('WORKFLOW_RUN_SOURCE_MISMATCH')
            session.commit()
            return row.id
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        # On Dss p1ai_engine has no USAGE on project1_ai (MIG-AUTH-01). That is
        # a hold, not a 500: fail closed with a named code.
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


# -- QG work identity -------------------------------------------------------
# QG is not an M2 revision. Under contract 2.0 it is bound to the confirmed
# facts the entrepreneur actually supplied, so it needs its own work identity
# while reusing the exact same ``project1_ai.runs`` + ledger infrastructure.

#: Prompt keys a QG run may be fingerprinted with. Deliberately the same set the
#: live runner is allowed to dispatch: a run whose policy names a prompt the
#: runner cannot dispatch, or a dispatch whose run names a different prompt, are
#: the same defect seen from two sides. ``qg_live`` imports this rather than
#: keeping a second copy that could drift.
#:
#: Derived from the application's own closed selectable set rather than written
#: out again. It was previously the literal ``{'QG_PROPOSAL', 'QG_FIXED_OPTION'}``
#: and that literal went stale the moment the production prompt moved to
#: ``QG_FIXED_OPTION_V6_2_2``: ``prompts.QG_PRODUCTION_PROMPT_KEY_DEFAULT`` named
#: V6.2.2 as the one prompt the application dispatches, while this set still
#: authorised only the V4 key. The result was a dead end with no valid
#: configuration — naming the V6.2.2 key failed ``PROVIDER_PROMPT_NOT_AUTHORIZED``
#: and naming nothing fell back to V4 — so the production default could never be
#: dispatched at all. Deriving from ``QG_SELECTABLE_PROMPT_KEYS`` makes the two
#: agree by construction: the runner may dispatch exactly the prompts the
#: application is permitted to select, which is still a closed set and never
#: "any registered prompt".
#:
#: ``QG_PROPOSAL`` stays in explicitly. It is the held legacy proposal prompt,
#: reachable only by a separately authorised act, and it is not part of the
#: production selector.
QG_POLICY_PROMPT_KEYS = frozenset(QG_SELECTABLE_PROMPT_KEYS) | {'QG_PROPOSAL'}


def qg_policy_fingerprint(prompt_key: str = 'QG_PROPOSAL') -> str:
    """Hash the effective QG policy, so a prompt/model/rules change is new work.

    The contract version, the full prompt fingerprint (not just its version
    label), the model and the rules version are all part of the terms under
    which a candidate was drafted. Changing any of them must start a new run
    rather than reuse one drafted under different terms.

    ``prompt_key`` names the prompt that is actually dispatched. It defaults to
    ``QG_PROPOSAL``, which is what every historical run was fingerprinted with,
    so this change leaves those identities — and every row already in
    ``project1_ai.runs`` — exactly as they were. A fixed-option dispatch passes
    its own key, so the run records the prompt it really used instead of
    inheriting the proposal prompt's identity.
    """
    prompt = PROMPTS.get(prompt_key)
    if prompt is None or prompt_key not in QG_POLICY_PROMPT_KEYS:
        # An unregistered key has no policy to hash, and a registered non-QG
        # prompt (BDJ, QJ) would mislabel a QG run. Refusing beats silently
        # fingerprinting the default prompt for a dispatch that used another.
        raise WorkflowHeld('QG_POLICY_PROMPT_NOT_REGISTERED')
    return hashlib.sha256(canonical({
        'contract_version': CONTRACT_VERSION,
        'prompt_version': prompt.version,
        'prompt_fingerprint': prompt.fingerprint,
        'model': MODEL,
        'rules_version': settings.project1_rules_version,
    }).encode('utf-8')).hexdigest()


def qg_work_identity(assessment_id, source_fingerprint: str,
                     policy_fingerprint: str,
                     evaluation_id: str = '',
                     objective_id: str = '') -> str:
    """Deterministic QG work identity.

    Deliberately distinct from ``work_identity_for``: it carries a ``stage``
    discriminator and is keyed on the confirmed-facts ``source_fingerprint``
    instead of an M2 ``revision``. The same inputs therefore never collide with
    a BDJ run.

    ``evaluation_id`` separates successive *evaluation runs* over otherwise
    identical facts and policy — for example after an unknown-outcome provider
    timeout consumed a one-attempt run. It never changes what the model is
    asked; it only gives a new run a different identity, so the append-only
    ledger keeps both attempts attributable and ``UNIQUE(run_id, stage)`` stays
    intact.

    ``objective_id`` is the approved additional research objective this run
    drafts for (CP-FINAL-04). It is included **only when supplied**, so every
    historical identity — and every row already in ``project1_ai.runs`` —
    remains exactly as it was. Two objectives over the same facts and policy
    otherwise collide into one run, which is why one objective's progress was
    displayed under another's heading.
    """
    payload = {
        'stage': 'QG',
        'assessment_id': str(assessment_id),
        'source_fingerprint': source_fingerprint,
        'policy_fingerprint': policy_fingerprint,
        'evaluation_id': evaluation_id,
    }
    if objective_id:
        payload['objective_id'] = str(objective_id)
    return hashlib.sha256(canonical(payload).encode('utf-8')).hexdigest()


def ensure_qg_run(engine, actor_id: UUID, assessment_id,
                  source_fingerprint: str,
                  evaluation_id: str = '',
                  prompt_key: str = 'QG_PROPOSAL',
                  objective_id: str | None = None) -> UUID:
    """Provision or reuse the QG run for these confirmed facts.

    ``assessment_revision`` is written explicitly as ``0``: QG facts are bound
    to the confirmed-facts fingerprint, not to an M2 revision, so there is no
    adopted measurement revision to record or compare. Revision is therefore
    *not* the binding assertion here. The binding that matters is asserted
    after the conflict-resolving insert: if an existing row carries a different
    ``source_fingerprint`` (the confirmed facts changed) or a different
    ``policy_fingerprint`` (the prompt/model/rules changed), the run cannot be
    reused and ``WORKFLOW_RUN_BINDING_MISMATCH`` is raised.

    Raises ``WORKFLOW_RUN_FINGERPRINT_INVALID`` /
    ``WORKFLOW_RUN_ASSESSMENT_INVALID`` for malformed inputs,
    ``WORKFLOW_RUN_NOT_FOUND`` if the insert conflicted away and no row exists,
    ``WORKFLOW_RUN_BINDING_MISMATCH`` if a reused row is bound to other facts or
    policy, and ``RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED`` if the connection is
    not the restricted principal.
    """
    if not isinstance(source_fingerprint, str) or \
            not re.fullmatch(r'[a-f0-9]{64}', source_fingerprint):
        raise WorkflowHeld('WORKFLOW_RUN_FINGERPRINT_INVALID')
    try:
        assessment_uuid = UUID(str(assessment_id))
    except (ValueError, TypeError, AttributeError):
        raise WorkflowHeld('WORKFLOW_RUN_ASSESSMENT_INVALID') from None

    policy = qg_policy_fingerprint(prompt_key)
    run_id = uuid4()
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            # The objective dimension is written only where the schema has it
            # (proposed migration 20261126_03). Including it in the identity
            # changes the run for a given objective, so it must not be included
            # before the column exists: that would orphan every historical run
            # and hand each objective a fresh attempt budget.
            record_objective = (objective_id is not None
                                and has_run_objective_column(session))
            work_identity = qg_work_identity(
                assessment_uuid, source_fingerprint, policy, evaluation_id,
                str(objective_id) if record_objective else '')
            extra_cols = ', objective_id' if record_objective else ''
            extra_vals = ', :objective' if record_objective else ''
            params = {'id': run_id, 'actor': actor_id,
                      'assessment': assessment_uuid, 'revision': 0,
                      'source': source_fingerprint, 'policy': policy,
                      'work': work_identity}
            if record_objective:
                params['objective'] = str(objective_id)
            session.execute(text(
                'INSERT INTO project1_ai.runs (id, owner_user_id, assessment_id,'
                ' assessment_revision, source_fingerprint, policy_fingerprint,'
                ' work_identity' + extra_cols + ') VALUES (:id, :actor,'
                ' :assessment, :revision, :source, :policy, :work' + extra_vals +
                ') ON CONFLICT (owner_user_id, work_identity) DO NOTHING'), params)
            row = session.execute(text(
                'SELECT id, source_fingerprint, policy_fingerprint'
                ' FROM project1_ai.runs'
                ' WHERE owner_user_id=:actor AND work_identity=:work'), {
                    'actor': actor_id, 'work': work_identity}).one_or_none()
            if row is None:
                raise WorkflowHeld('WORKFLOW_RUN_NOT_FOUND')
            if (row.source_fingerprint != source_fingerprint or
                    row.policy_fingerprint != policy):
                # The confirmed facts or the effective QG policy changed, so a
                # run created under the old binding must not be reused. Fail
                # closed rather than attach attempts to a different contract.
                raise WorkflowHeld('WORKFLOW_RUN_BINDING_MISMATCH')
            session.commit()
            return row.id
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


# -- BDJ objective work identity --------------------------------------------
# The findings run (``ensure_run``) fingerprints PROMPTS['BDJ'] and carries no
# context hash. Objective proposals are a different contract, a different
# prompt and are bound to a persisted BCB packet, so they need their own work
# identity; otherwise the two would share a run and the ledger's
# UNIQUE(run_id, stage) would make the second execution impossible.

#: Version tag for the TokenHarbour-era objective policy identity. The legacy
#: payload carries no version key at all, so its hash is untouched.
OBJECTIVE_POLICY_VERSION = 'objective-policy/2'


def objective_policy_fingerprint(prompt_key: str = 'BDJ_OBJECTIVE',
                                 *, provider: str | None = None) -> str:
    """Hash the effective objective policy (contract, prompt, model, rules).

    Two identities live here, and the distinction is load-bearing:

    ``provider is None`` — the **historical** identity.
        Byte-identical to the calculation that produced every pre-existing
        ``project1_ai.runs`` row: the ``model`` term is ``SIMULATOR_MODEL`` and
        no version key is added. Historical run identities therefore remain
        reproducible, so an existing run is still *found* rather than
        duplicated. Never change this payload.

    ``provider='tokenharbor'`` — the **versioned** identity for a real cloud
        execution. It adds ``policy_version``, ``model_provider`` and pins the
        adapter's actual model. A different producer is a different policy, so
        it cannot collide with a historical simulated run (requirement: no
        reuse or redispatch across a model-policy change), while prompt
        version, prompt fingerprint, contract version and rules version stay
        bound exactly as before.

    ``prompt_key`` still separates the M2 V2 family from the M2 V1 family via a
    different prompt version *and* a different ``stage`` label.
    """
    from sitewise.project1.objective_proposal import CONTRACT_VERSION
    from sitewise.project1.objective_simulation import SIMULATOR_MODEL
    prompt = PROMPTS[prompt_key]
    terms = {
        'stage': prompt_key,
        'contract_version': CONTRACT_VERSION,
        'prompt_version': prompt.version,
        'prompt_fingerprint': prompt.fingerprint,
        'model': SIMULATOR_MODEL,
        'rules_version': settings.project1_rules_version,
    }
    if provider is not None:
        from sitewise.project1.provider import MODEL
        terms['policy_version'] = OBJECTIVE_POLICY_VERSION
        terms['model_provider'] = provider
        terms['model'] = MODEL
    return hashlib.sha256(canonical(terms).encode('utf-8')).hexdigest()


def objective_work_identity(assessment_id, revision: int, source_fingerprint: str,
                            context_packet_hash: str,
                            policy_fingerprint: str,
                            pass_epoch: int = 0) -> str:
    """Deterministic identity: source revision + context packet + policy terms.

    ``pass_epoch`` is the one term that lets a *confirmed revision* hold more than
    one run. A ledger run structurally holds three attempt slots, and a pass that
    finds no genuine gap spends one without producing an approval, so three slots
    are not enough to reach three approvals. Each epoch is a further
    independently authorized execution binding over the **same** assessment,
    confirmation, revision, source fingerprint and context -- nothing about the
    source changes, so the entrepreneur never edits or reconfirms the declaration.

    Epoch 0 deliberately hashes the payload this function has always hashed: the
    key is added only when the epoch is non-zero. Adding it unconditionally would
    change every existing run's identity, orphaning the rows already written and
    silently restarting each in-flight assessment's budget.
    """
    payload = {
        'stage': 'BDJ_OBJECTIVE',
        'assessment_id': str(assessment_id),
        'revision': revision,
        'source_fingerprint': source_fingerprint,
        'context_packet_hash': context_packet_hash,
        'policy_fingerprint': policy_fingerprint,
    }
    if pass_epoch:
        payload['pass_epoch'] = pass_epoch
    return hashlib.sha256(canonical(payload).encode('utf-8')).hexdigest()


def objective_identity(assessment_id, revision: int, source_fingerprint: str,
                       context_packet_hash: str, *,
                       prompt_key: str = 'BDJ_OBJECTIVE',
                       provider: str | None = None,
                       pass_epoch: int = 0) -> tuple[str, str]:
    """``(policy_fingerprint, work_identity)`` for one objective pass.

    Shared by :func:`ensure_objective_run`, which *writes* the run row, and
    :func:`objective_generation_state`, which *looks for* it. One calculation
    means the row that is created and the row that is searched for cannot drift
    apart, which would otherwise make the interface offer a pass the route then
    refuses (or hide one it would perform).
    """
    policy = objective_policy_fingerprint(prompt_key, provider=provider)
    return policy, objective_work_identity(
        assessment_id, revision, source_fingerprint, context_packet_hash, policy,
        pass_epoch=pass_epoch)


def ensure_objective_run(engine, actor_id: UUID, assessment_id,
                         revision: int, source_fingerprint: str,
                         context_packet_hash: str,
                         prompt_key: str = 'BDJ_OBJECTIVE',
                         provider: str | None = None,
                         pass_epoch: int = 0) -> UUID:
    """Provision or reuse the objective run for this source + context + policy.

    ``assessment_revision`` records the real M2 revision (unlike the QG run,
    which is revision-free), because the proposal table is revision-bound and
    ``objective_adapter`` filters readback on it.

    ``pass_epoch`` selects which run of this confirmed revision is wanted. Epoch 0
    is the run that has always existed; a higher epoch is a further independently
    authorized execution binding over the same source, created only when the
    earlier run's three slots are spent. The insert is unchanged: the epoch is
    carried by ``work_identity``, so ``ON CONFLICT`` still dedupes concurrent
    requests onto one row.
    """
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise WorkflowHeld('WORKFLOW_RUN_REVISION_INVALID')
    if (isinstance(pass_epoch, bool) or not isinstance(pass_epoch, int)
            or pass_epoch < 0):
        raise WorkflowHeld('WORKFLOW_RUN_EPOCH_INVALID')
    for value in (source_fingerprint, context_packet_hash):
        if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{64}', value):
            raise WorkflowHeld('WORKFLOW_RUN_FINGERPRINT_INVALID')

    policy, work_identity = objective_identity(
        assessment_id, revision, source_fingerprint, context_packet_hash,
        prompt_key=prompt_key, provider=provider, pass_epoch=pass_epoch)
    run_id = uuid4()
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            session.execute(text(
                'INSERT INTO project1_ai.runs (id, owner_user_id, assessment_id,'
                ' assessment_revision, source_fingerprint, policy_fingerprint,'
                ' work_identity) VALUES (:id, :actor, :assessment, :revision,'
                ' :source, :policy, :work)'
                ' ON CONFLICT (owner_user_id, work_identity) DO NOTHING'), {
                    'id': run_id, 'actor': actor_id, 'assessment': assessment_id,
                    'revision': revision, 'source': source_fingerprint,
                    'policy': policy, 'work': work_identity})
            row = session.execute(text(
                'SELECT id, assessment_revision, source_fingerprint, policy_fingerprint'
                ' FROM project1_ai.runs'
                ' WHERE owner_user_id=:actor AND work_identity=:work'), {
                    'actor': actor_id, 'work': work_identity}).one_or_none()
            if row is None:
                raise WorkflowHeld('WORKFLOW_RUN_NOT_FOUND')
            if row.assessment_revision != revision:
                raise WorkflowHeld('WORKFLOW_RUN_REVISION_MISMATCH')
            if (row.source_fingerprint != source_fingerprint
                    or row.policy_fingerprint != policy):
                raise WorkflowHeld('WORKFLOW_RUN_BINDING_MISMATCH')
            session.commit()
            return row.id
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


def completion_slot(engine, actor_id: UUID, run_id: UUID, stage: str) -> int | None:
    """The slot a *lost result* may be completed in, or ``None``.

    Narrower than a retry, and deliberately so. It answers exactly one question:
    did this run's one attempt at ``stage`` come back from the provider and then
    fail to be stored? That is a known outcome whose result was destroyed by a
    storage defect, not an unknown outcome and not a second opinion.

    All three conditions are required:

    * exactly one attempt at the stage, in slot 1;
    * its receipt says ``returned`` -- the provider answered, so there is a
      result that existed and was lost;
    * ``bdj_results`` holds no row for that attempt -- nothing was stored.

    A refused, timed-out or
    unknown-outcome attempt does **not** qualify: there is nothing to complete,
    and re-asking the provider would be the automatic retry the workflow forbids.

    **Not wired to a dispatch path, and must not be.** The ledger-side analysis is
    correct, but completing a real-data result needs a second real-data dispatch,
    and a real-data authorization is single use and bound to one confirmed source:
    ``uq_bdj_real_auth_live`` admits one live row per (assessment, revision,
    source fingerprint, ruleset, prompt), and a spent row keeps occupying that
    slot because the spend is recorded as an append-only event rather than a
    ``consumed_at`` write. No second grant can exist at the same revision, so a
    dispatch at slot 2 could never pass ``validate_synthetic``. The remedy for a
    lost result is a new confirmed revision -- a new binding, and therefore a
    fresh authorization. Kept because the question it answers is still asked by
    the execution-status projection.
    """
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            rows = session.execute(text(
                'SELECT attempt_no, attempt_slot FROM project1_ai.attempts'
                ' WHERE run_id=:run AND owner_user_id=:actor AND stage=:stage'),
                {'run': run_id, 'actor': actor_id, 'stage': stage}).all()
            if len(rows) != 1 or int(rows[0][1] or 1) != 1:
                session.rollback()
                return None
            attempt_no = int(rows[0][0])
            outcome = session.execute(text(
                'SELECT outcome FROM project1_ai.attempt_receipts'
                ' WHERE run_id=:run AND owner_user_id=:actor AND attempt_no=:n'),
                {'run': run_id, 'actor': actor_id, 'n': attempt_no}).scalar()
            if outcome != 'returned':
                session.rollback()
                return None
            stored = session.execute(text(
                'SELECT count(*) FROM project1_ai.bdj_results'
                ' WHERE run_id=:run AND attempt_no=:n'),
                {'run': run_id, 'n': attempt_no}).scalar()
            session.rollback()
            return 2 if int(stored or 0) == 0 else None
    except SQLAlchemyError:
        # An unreadable ledger is not a licence to dispatch again.
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


def attempt_count(engine, actor_id: UUID, run_id: UUID) -> int:
    """How many attempts this run has, read under the restricted principal."""
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            count = session.execute(text(
                'SELECT count(*) FROM project1_ai.attempts'
                ' WHERE run_id=:run AND owner_user_id=:actor'), {
                    'run': run_id, 'actor': actor_id}).scalar()
            session.rollback()
            return int(count or 0)
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


def objective_pass_count(engine, actor_id: UUID, assessment_id, *,
                         revision: int, after=None) -> int:
    """Objective generation passes on this confirmed revision.

    Scoped by **revision**, not by run and not by source fingerprint: a pass
    epoch adds a run, and the cost breaker is about how many passes this
    declaration has seen since the owner last approved something. Counting per
    run would reset the breaker every time a run filled up, which is the defect
    this change removes.

    ``after`` restricts the count to passes reserved after that instant -- the
    moment of the last approval -- so an approval resets the budget.
    """
    clause = ''
    params = {'actor': actor_id, 'assessment': assessment_id,
              'revision': revision}
    if after is not None:
        clause = ' AND a.reserved_at > :after'
        params['after'] = after
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            count = session.execute(text(
                'SELECT count(*) FROM project1_ai.attempts a'
                ' JOIN project1_ai.runs r'
                '   ON r.id = a.run_id AND r.owner_user_id = a.owner_user_id'
                ' WHERE a.owner_user_id = :actor'
                '   AND r.assessment_id = :assessment'
                '   AND r.assessment_revision = :revision'
                "   AND a.stage = 'BDJ'"
                "   AND a.prompt_version LIKE 'BDJ-OBJECTIVE-%'" + clause),
                params).scalar()
            session.rollback()
            return int(count or 0)
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


#: The closed set of reasons a governed objective pass may or may not be offered.
#:
#: There is no "maybe": the caller renders one of these or nothing at all.
#:
#: ``AVAILABLE`` is the only value that offers the control. The previous set had
#: ``NOT_STARTED`` in that role, which conflated "no decision is outstanding" with
#: "nothing has ever run". Those are different facts, and the difference is the
#: whole of the owner's 2026-11-28 instruction: a spent pass is not a reason to
#: withhold a *new* legitimate request.
OBJECTIVE_GENERATION_REASONS = (
    'AVAILABLE',          # capacity remains, nothing pending, nothing in flight
    'AWAITING_DECISION',  # a generated objective has not been decided yet
    'IN_PROGRESS',        # a request is reserved and its receipt has not arrived
    'CAPACITY_EXHAUSTED', # the additional-objective cap is fully approved
    'UNAVAILABLE',        # the ledger could not be read
)


def objective_generation_state(engine, actor_id: UUID, assessment_id, *,
                               revision: int, source_fingerprint: str,
                               rows=(), now=None,
                               attempts_since_approval: int | None = None) -> dict:
    """Whether a governed objective pass may be offered for this context.

    Eligibility is **capacity and decisions**, not history. The owner's
    instruction (2026-11-28) is explicit:

        "Do not enforce one generation pass per confirmed source. Multiple
         legitimate manual generation passes must be supported through
         independently authorized execution bindings."

    and the four conditions that withhold the control are:

        "Three current applicable additional objectives have been approved.
         A generated objective is awaiting a decision.
         A generation request is already processing.
         Currentness, consent, authorization or other eligibility requirements
         are unsatisfied."

    So a *spent* pass is no longer a reason to withhold anything. The earlier
    predicate -- "no objective attempt has ever been recorded against this exact
    source revision" -- was written to stop a redispatch of one intent, and it
    did that, but it also made the first pass terminal for the whole
    confirmation. That is why the cap was unreachable: three approvals would have
    needed three confirmations, and each confirmation invalidates the previous
    objectives.

    What still protects against double dispatch, and where
    -----------------------------------------------------
    Three independent mechanisms, none of which is "we already ran once":

    * ``IN_PROGRESS`` -- a reservation whose receipt has not arrived inside the
      dispatch window. This is the live double-click, and it is the only thing
      that must block in real time.
    * the ledger's own attempt reservation, which refuses a second reservation
      for the same execution binding;
    * the authorization layer, which spends a grant per transmission. Two passes
      need two grants, so a repeated click cannot ride on one authorisation.

    ``rows`` is the current proposal readback for this source. It is passed in
    rather than read here because the caller has already filtered it by
    fingerprint, context and context hash, and re-reading would let the two
    disagree. A ledger failure is reported as ``UNAVAILABLE`` and never as
    ``AVAILABLE``: an unreadable ledger is not evidence that a pass is free.
    """
    from sitewise.project1 import objective_cardinality as cardinality

    contract = 'bdj-objective-generation/2'
    approved = cardinality.approved_count(rows)
    pending = cardinality.pending_count(rows)

    # The operational breaker is disabled by default (allowance 0) and is not
    # part of the cardinality contract. It is read here so the control and the
    # route state the same budget.
    try:
        from sitewise.core.config import objective_pass_budget
        allowance = objective_pass_budget()
    except Exception:
        allowance = 0

    def answer(reason: str, *, state=None, attempts: int = 0) -> dict:
        budget = cardinality.pass_budget(attempts_since_approval or 0,
                                         allowance=allowance)
        return {
            'contract': contract,
            'eligible': reason == 'AVAILABLE',
            'reason': reason,
            'approved': approved,
            'pending': pending,
            'approve_cap': cardinality.APPROVED_CAP,
            'remaining': max(0, cardinality.APPROVED_CAP - approved),
            'attempts': attempts,
            'pass_allowance': budget['allowance'],
            'passes_since_approval': budget['used'],
            'execution_state': state,
        }

    # Capacity and pending come first: both are facts about decisions already
    # made, so neither depends on the ledger being readable. A full assessment is
    # full whatever the ledger says, and reporting UNAVAILABLE there would invite
    # the owner to look for a fault that does not exist.
    if approved >= cardinality.APPROVED_CAP:
        return answer('CAPACITY_EXHAUSTED')
    if pending > 0:
        return answer('AWAITING_DECISION')

    try:
        attempts = objective_attempt_total(
            engine, actor_id, assessment_id, revision=revision,
            source_fingerprint=source_fingerprint)
        state = _objective_attempt_state(
            engine, actor_id, assessment_id, revision=revision,
            source_fingerprint=source_fingerprint, now=now) if attempts else None
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        return answer('UNAVAILABLE')

    # Only a reservation with no receipt yet, still inside the dispatch window,
    # is in progress. ``RETURNED`` and ``FAILED`` are finished: the attempt is
    # spent, which is a fact about that attempt and not about the next one.
    if state == 'PROCESSING':
        return answer('IN_PROGRESS', state=state, attempts=attempts)

    # The attempt count is carried for diagnosis only. It does not decide
    # anything: a spent pass is not a spent *confirmation*, and the ledger's
    # three slots bound one run, not the revision. The route opens a further
    # independently authorized run (a pass epoch) over the same confirmed source
    # when a run's slots are spent, so the previous rule here -- withhold the
    # control once three attempts existed -- was reporting a ceiling that no
    # longer exists.
    #
    # The one remaining operational limit is the cost breaker, and it is
    # disabled unless an operator adopts a budget. It counts passes since the
    # last approval, so progress resets it, and it is never satisfied by editing
    # the declaration.
    if allowance > 0 and (attempts_since_approval or 0) >= allowance:
        return answer('ATTEMPTS_EXHAUSTED', state=state, attempts=attempts)

    return answer('AVAILABLE', state=state, attempts=attempts)


def objective_attempt_total(engine, actor_id: UUID, assessment_id, *,
                            revision: int, source_fingerprint: str) -> int:
    """Objective passes recorded against this **exact source**.

    The predicate is ``objective_pass_count``'s, narrowed by source fingerprint:
    "has this source been executed" is a different question from "how many
    passes has this revision seen", and the eligibility answer needs the former.
    Kept as its own function so the read is a single named seam -- the same shape
    ``attempt_count`` and ``objective_pass_count`` already have -- rather than SQL
    embedded in a function that is otherwise pure reasoning about capacity.
    """
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            row = session.execute(text("""
                SELECT count(*) AS attempts
                  FROM project1_ai.attempts a
                  JOIN project1_ai.runs r
                    ON r.id = a.run_id AND r.owner_user_id = a.owner_user_id
                 WHERE a.owner_user_id = :actor
                   AND r.assessment_id = :assessment
                   AND r.assessment_revision = :revision
                   AND r.source_fingerprint = :source
                   AND a.stage = 'BDJ'
                   AND a.prompt_version LIKE 'BDJ-OBJECTIVE-%'
            """), {'actor': actor_id, 'assessment': assessment_id,
                   'revision': revision,
                   'source': source_fingerprint}).mappings().one()
            session.rollback()
            return int(row['attempts'] or 0)
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


def _objective_attempt_state(engine, actor_id: UUID, assessment_id, *,
                             revision: int, source_fingerprint: str,
                             now=None) -> str | None:
    """The ledger state of the newest objective attempt for this source.

    Scoped by the same source identity as :func:`objective_generation_state`, and
    not by ``stage`` alone: a BDJ *source evaluation* also reserves under
    ``stage='BDJ'``, so a stage-wide read would report the wrong execution.
    """
    from datetime import datetime, timedelta, timezone
    moment = now or datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            row = session.execute(text("""
                SELECT a.reserved_at, rec.outcome AS receipt_outcome
                  FROM project1_ai.attempts a
                  JOIN project1_ai.runs r
                    ON r.id = a.run_id AND r.owner_user_id = a.owner_user_id
                  LEFT JOIN project1_ai.attempt_receipts rec
                    ON rec.run_id = a.run_id
                   AND rec.attempt_no = a.attempt_no
                   AND rec.owner_user_id = a.owner_user_id
                 WHERE a.owner_user_id = :actor
                   AND r.assessment_id = :assessment
                   AND r.assessment_revision = :revision
                   AND r.source_fingerprint = :source
                   AND a.stage = 'BDJ'
                   AND a.prompt_version LIKE 'BDJ-OBJECTIVE-%'
                 ORDER BY a.reserved_at DESC
                 LIMIT 1
            """), {'actor': actor_id, 'assessment': assessment_id,
                   'revision': revision,
                   'source': source_fingerprint}).mappings().one_or_none()
            session.rollback()
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        return None
    if row is None:
        return None
    if row['receipt_outcome'] is None:
        reserved_at = row['reserved_at']
        if reserved_at is not None and reserved_at.tzinfo is None:
            reserved_at = reserved_at.replace(tzinfo=timezone.utc)
        waited = (moment - reserved_at) if reserved_at is not None else timedelta(0)
        return 'PROCESSING' if waited <= in_flight_grace() else 'UNKNOWN_OUTCOME'
    if row['receipt_outcome'] == 'returned':
        return 'RETURNED'
    if row['receipt_outcome'] == 'unknown_outcome':
        return 'UNKNOWN_OUTCOME'
    return 'FAILED'


def latest_receipt(engine, actor_id: UUID, run_id: UUID):
    """Return ``(attempt_no, outcome, output_digest)`` for the newest attempt."""
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            row = session.execute(text(
                'SELECT attempt_no, outcome, output_digest'
                ' FROM project1_ai.attempt_receipts'
                ' WHERE run_id=:run AND owner_user_id=:actor'
                ' ORDER BY attempt_no DESC LIMIT 1'), {
                    'run': run_id, 'actor': actor_id}).one_or_none()
            session.rollback()
            return None if row is None else (row.attempt_no, row.outcome,
                                             row.output_digest)
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None


# ---------------------------------------------------------------------------
# Execution progress, read from the ledger that already exists
# ---------------------------------------------------------------------------
#
# The owner asked for a real execution indicator for BDJ and QG, built on the
# existing AI ledger, with no second ledger, no progress table and no invented
# percentages. Everything below is read from ``project1_ai.runs``,
# ``project1_ai.attempts`` and ``project1_ai.attempt_receipts`` — the same three
# tables the dispatcher already writes. Nothing here can observe a model call
# that the ledger did not record, which is exactly the property that makes it
# trustworthy: an empty ledger means "no attempt", not "probably nothing".

#: The states the interface may render. Each one is derived from a fact, never
#: interpolated between facts.
EXECUTION_STATES = (
    'BLOCKED',          # no attempt has been reserved for this stage
    'PROCESSING',       # reserved, no receipt, still within the dispatch window
    'RETURNED',         # the provider answered; no domain row has landed
    'VALIDATING',       # a domain row landed but has not finished validation
    'PERSISTED',        # a domain row landed and is validated
    'FAILED',           # the receipt records a refusal
    'UNKNOWN_OUTCOME',  # reserved, no receipt, past the dispatch window
)

#: The milestones the interface may draw. Deliberately **four**, not five.
#:
#: ``DISPATCHED`` is absent because nothing durable records it. ``attempts`` has
#: no dispatch timestamp (verified against ``information_schema``: 9 columns,
#: ``reserved_at`` and no other time), and ``provider.last_execution['dispatched']``
#: is an in-process flag set only once the response headers arrive -- it dies
#: with the request and is never written to the ledger. A "Dispatched" tick
#: would assert a fact the system cannot prove, so the milestone is omitted
#: rather than faked (CP-PROG-03). Do not add it back without durable evidence.
MILESTONES = ('RESERVED', 'RETURNED', 'VALIDATED', 'PERSISTED')

#: How far each authoritative state has carried the rail, as
#: ``(completed_count, active_index)``. ``active_index`` is ``None`` when no
#: milestone is in progress; ``completed_count`` counts from the start of
#: :data:`MILESTONES`.
#:
#: These are projections of :data:`EXECUTION_STATES`, not a second state
#: machine: every entry is total over the states above, so an unknown state
#: falls back to "nothing proved" rather than to a guess.
_STATE_MILESTONES = {
    'BLOCKED': (0, None),
    'PROCESSING': (1, 1),        # Reserved proved; Returned is what we await
    'RETURNED': (2, 2),
    'VALIDATING': (2, 2),
    'PERSISTED': (4, None),
    'FAILED': (1, 1),
    'UNKNOWN_OUTCOME': (1, 1),
    # The two refinement reasons that stop the rail short of a stored result.
    # Both carry the rail as far as RETURNED, because the receipt is real, and
    # neither can advance: the governed write that had to carry the payload is
    # the thing that did not happen.
    'RETURNED_NOT_PERSISTED': (2, 2),
    'PERSISTENCE_UNATTRIBUTABLE': (2, 2),
    # DD-209/DD-210: the disposition reasons refine RETURNED_NOT_PERSISTED, so
    # they inherit exactly its rail position — the receipt is real, the write
    # is what did not happen. Added here rather than derived so a typo in the
    # vocabulary is a KeyError at import, not a silent fallback at render.
    'RETURNED_DUPLICATE_WITHHELD': (2, 2),
    'RETURNED_ZERO_RECOMMENDATION': (2, 2),
    'VALIDATION_REFUSED': (2, 2),
    'PERSISTENCE_FAILED': (2, 2),
}

#: What the *active* milestone is allowed to say once a state is known to be
#: terminal rather than in flight.
#:
#: ``ACTIVE`` renders as "In progress", and that was a false statement on a lost
#: result: nothing was in flight, and no evidence was ever going to arrive. The
#: owner read the rail as "still working" on an attempt whose payload had already
#: been dropped. A lost write is ``NOT_REACHED`` -- the step was never entered --
#: and an unattributable one is ``UNKNOWN``, because "cannot tell" is not the same
#: claim as "nothing was stored".
_TERMINAL_MILESTONE = {
    'RETURNED_NOT_PERSISTED': 'NOT_REACHED',
    'PERSISTENCE_UNATTRIBUTABLE': 'UNKNOWN',
    'RETURNED_DUPLICATE_WITHHELD': 'NOT_REACHED',
    'RETURNED_ZERO_RECOMMENDATION': 'NOT_REACHED',
    'VALIDATION_REFUSED': 'NOT_REACHED',
    'PERSISTENCE_FAILED': 'NOT_REACHED',
}

#: What every milestone *after* the active one is allowed to say once the state is
#: terminal. ``_TERMINAL_MILESTONE`` alone was not enough (CP-BRS-03).
#:
#: It marked the active step and left the rest ``PENDING``, so the rail for a lost
#: write rendered
#:
#:     Reserved ✓  Returned ✓  Validated × Not reached  Persisted ○ Pending
#:
#: The last cell was the one the owner reads as "not yet, but it is coming". It was
#: not: the governed write that had to carry the payload is exactly what did not
#: happen, so no later step could ever arrive on that attempt. The screen therefore
#: looked like an execution still working its way towards Persisted, which is the
#: report CP-BRS-01 was opened on -- "it stops at Validated and never reaches
#: Persisted" -- when the truth is that it ended there.
#:
#: ``PENDING`` now means strictly "this step may still arrive". A terminal state
#: must not leave a single ``PENDING`` cell behind it, and a test asserts exactly
#: that over every state in :data:`EXECUTION_STATES`.
#:
#: ``BLOCKED`` is deliberately absent. A blocked execution reserved nothing, and
#: blocking is a precondition that a later authorised attempt can clear, so its
#: four cells stay ``PENDING`` rather than claiming steps are unreachable.
_TERMINAL_TAIL = {
    'RETURNED_NOT_PERSISTED': 'NOT_REACHED',
    'PERSISTENCE_UNATTRIBUTABLE': 'UNKNOWN',
    'RETURNED_DUPLICATE_WITHHELD': 'NOT_REACHED',
    'RETURNED_ZERO_RECOMMENDATION': 'NOT_REACHED',
    'VALIDATION_REFUSED': 'NOT_REACHED',
    'PERSISTENCE_FAILED': 'NOT_REACHED',
    'FAILED': 'NOT_REACHED',
    'UNKNOWN_OUTCOME': 'UNKNOWN',
}

#: Route-recorded disposition → the reason a zero-row RETURNED reports. Only
#: the four non-happy endings map; PERSISTED and PRE_DISPATCH_ABORT never reach
#: this branch (PERSISTED contradicts a zero count; a pre-dispatch abort never
#: produced a receipt at all, so the state is FAILED/UNKNOWN before refinement).
_DISPOSITION_REASONS = {
    'DUPLICATE_WITHHELD': 'RETURNED_DUPLICATE_WITHHELD',
    'ZERO_RECOMMENDATION': 'RETURNED_ZERO_RECOMMENDATION',
    'VALIDATION_REFUSED': 'VALIDATION_REFUSED',
    'PERSISTENCE_FAILED': 'PERSISTENCE_FAILED',
}


def milestones(state: str) -> list[dict]:
    """Per-milestone presentation status derived from one authoritative state.

    Statuses are ``COMPLETED`` / ``ACTIVE`` / ``PENDING`` / ``FAILED`` /
    ``UNKNOWN`` / ``NOT_REACHED``. ``ACTIVE`` means "this is the step whose
    evidence has not arrived" -- it is never rendered as done, and never as a
    percentage. ``NOT_REACHED`` is the terminal counterpart: the step cannot
    arrive, so it must not be drawn as though it were still coming.

    ``PENDING`` is reserved for steps that really can still arrive. When the state
    is terminal the whole remaining tail takes the terminal status, because a
    ``PENDING`` cell after a lost write is a promise the attempt cannot keep.
    """
    completed, active = _STATE_MILESTONES.get(state, (0, None))
    terminal = _TERMINAL_MILESTONE.get(state)
    tail = _TERMINAL_TAIL.get(state)
    out = []
    for index, name in enumerate(MILESTONES):
        if index < completed:
            status = 'COMPLETED'
        elif index == active:
            status = (terminal
                      if terminal is not None
                      else 'FAILED' if state == 'FAILED'
                      else 'UNKNOWN' if state == 'UNKNOWN_OUTCOME'
                      else 'ACTIVE')
        else:
            status = tail if tail is not None else 'PENDING'
        out.append({'milestone': name, 'status': status})
    return out


#: How long a reservation may stand with no receipt before "in flight" becomes
#: "we do not know what happened". Derived from the configured provider timeout
#: plus a margin, so it tracks the deployment rather than a guess.
def in_flight_grace() -> 'timedelta':
    from datetime import timedelta
    return timedelta(seconds=int(settings.tokenharbor_timeout_seconds) + 30)


def provider_timeout_seconds() -> int:
    """The configured provider budget the grace period is derived from.

    Exposed so the status contract can *report* the number the deployment
    actually enforces instead of letting the client hardcode its own copy
    (the panel used to hardcode 90 s against a value clamped to 180 s).
    """
    return int(settings.tokenharbor_timeout_seconds)


#: Whether ``project1_ai.runs`` carries the objective dimension yet. The proposed
#: migration adds it; until it is applied the per-objective read must say it
#: cannot identify an execution rather than fall back to "the newest QG attempt",
#: which is what makes two objectives show each other's progress.
_RUN_OBJECTIVE_COLUMN: bool | None = None


def has_run_objective_column(session) -> bool:
    """Feature-detect the objective dimension, once per process.

    A missing column is not an error: it means the migration has not been
    applied. Callers use this to decide whether an objective-scoped read is
    *possible*, so the answer can be "not identifiable" instead of a guess.
    """
    global _RUN_OBJECTIVE_COLUMN
    if _RUN_OBJECTIVE_COLUMN is None:
        present = session.execute(text(
            "SELECT 1 FROM information_schema.columns"
            " WHERE table_schema='project1_ai' AND table_name='runs'"
            "   AND column_name='objective_id'")).first()
        _RUN_OBJECTIVE_COLUMN = present is not None
    return _RUN_OBJECTIVE_COLUMN


def is_stale(recorded_revision, current_revision, *,
             revision_bound: bool = True) -> bool:
    """Whether an execution belongs to a superseded confirmation.

    ``revision_bound`` is false for stages whose run records the QG sentinel
    ``0`` instead of a revision. Comparing that sentinel with a real revision
    would report a *current* execution as historical, so those stages are never
    called stale here; their currency is a source-fingerprint comparison made
    elsewhere.
    """
    if not revision_bound:
        return False
    if current_revision is None or recorded_revision is None:
        return False
    return int(recorded_revision) != int(current_revision)


#: Which prompt versions belong to which *purpose* at one ledger stage.
#:
#: The ledger has one ``BDJ`` stage, and both the source evaluation and the
#: objective generation reserve it. Without a family filter the newest ``BDJ``
#: attempt is whatever ran last, so a generation pass was reported as the
#: source evaluation: the findings card said "the provider answered this
#: confirmation's one recorded attempt and no result was stored", withdrew the
#: Run control, and left the source evaluation unreachable even though its stage
#: had never been touched. The stage label cannot tell the two apart, so the
#: prompt version must.
PROMPT_FAMILIES = {
    'SOURCE': 'BDJ-SOURCE-%',
    'OBJECTIVE': 'BDJ-OBJECTIVE-%',
    'QG': 'QG-FIXED-OPTION-%',
}


def prompt_family_pattern(family: str | None) -> str | None:
    if family is None:
        return None
    try:
        return PROMPT_FAMILIES[family]
    except KeyError:
        raise WorkflowHeld('PROMPT_FAMILY_UNKNOWN') from None


def _identity_basis(objective_id, prompt_family) -> str:
    """How the reading was narrowed to one purpose.

    ``STAGE`` is the historical, widest answer: whichever attempt at that stage
    ran last. It is still correct for a stage with one purpose, and it is the
    value a caller that cannot narrow gets -- but a stage shared by two purposes
    must name the narrower basis it used, or the reading is silently ambiguous.
    """
    if objective_id is not None:
        return 'OBJECTIVE'
    if prompt_family is not None:
        return 'PROMPT_FAMILY'
    return 'STAGE'


def execution_status(engine, actor_id: UUID, assessment_id: UUID, *,
                     stage: str, now=None, current_revision: int | None = None,
                     revision_bound: bool = True,
                     objective_id: str | None = None,
                     prompt_family: str | None = None) -> dict:
    """The newest attempt for one stage, as the ledger records it.

    ``state`` is ledger-only: it cannot tell whether a returned result was
    written to its domain table, because that table is not the ledger. The
    caller upgrades ``RETURNED`` to ``VALIDATING`` or ``PERSISTED`` once it has
    looked, which keeps the two facts separable instead of guessing here.

    ``current_revision`` turns the read into an *identity* check. Without it the
    newest attempt for the stage is returned whatever revision produced it, so a
    run made before the owner re-confirmed M2 could be presented as the current
    execution (CP-PROG-01). When supplied and different from the attempt's own
    ``assessment_revision``, the reading is marked ``stale`` -- but the state is
    still returned unchanged, because a superseded execution really did happen
    and erasing it would destroy evidence rather than protect the owner.

    ``revision_bound`` says whether revision is the binding assertion for this
    stage. It is **not** for QG: ``ensure_qg_run`` writes ``assessment_revision``
    as ``0`` on purpose, because QG facts bind to the confirmed-facts
    fingerprint rather than to an M2 revision. Comparing that sentinel with a
    real revision marked every QG execution stale, which is a false statement
    about a current execution. QG therefore reports
    ``currency_basis='SOURCE_FINGERPRINT'`` and is never called stale by this
    function; its currency is a fingerprint comparison, not a revision one.

    ``objective_id`` scopes the read to one approved additional research
    objective. It requires the objective dimension on ``runs`` (see the proposed
    migration). Without that column the read returns
    ``OBJECTIVE_IDENTITY_NOT_RECORDED`` rather than the newest QG attempt, since
    "newest" is exactly how one objective ends up displaying another's progress.
    """
    from datetime import datetime, timedelta, timezone

    moment = now or datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            restricted_scope(session, actor_id)
            params = {'actor': actor_id, 'assessment': assessment_id,
                      'stage': stage}
            # ``prompt_family`` is what separates two purposes that share one
            # ledger stage. It is applied to the newest-attempt read *and* to
            # the reserved count, because a count that mixes the two purposes
            # would report attempts this purpose never made.
            #
            # The count subquery below references ``:family`` unconditionally
            # (``:family IS NULL OR ...``), so the bind has to exist even when
            # no family was requested. Supplying it only inside this ``if``
            # made every unscoped read -- including the QG rail -- raise
            # "A value is required for bind parameter 'family'", which the
            # route reported as WORKFLOW_STORAGE_UNAVAILABLE while three
            # candidates were in fact persisted (DQG-01).
            family_pattern = prompt_family_pattern(prompt_family)
            params['family'] = family_pattern
            family_clause = ''
            if family_pattern is not None:
                family_clause = ' AND a.prompt_version LIKE :family'
            objective_clause = ''
            if objective_id is not None:
                if not has_run_objective_column(session):
                    session.rollback()
                    # Not an error and not "nothing ran": the ledger simply has
                    # no objective dimension yet, so an objective-scoped answer
                    # cannot be given without borrowing another objective's run.
                    return {'stage': stage, 'state': 'BLOCKED',
                            'reason': 'OBJECTIVE_IDENTITY_NOT_RECORDED',
                            'run_id': None, 'attempt_no': None,
                            'attempts_reserved': 0, 'reserved_at': None,
                            'receipt_outcome': None, 'receipt_at': None,
                            'assessment_revision': None, 'stale': False,
                            'revision_bound': revision_bound,
                            'currency_basis': 'SOURCE_FINGERPRINT',
                            'objective_id': objective_id,
                            'identity_basis': 'UNAVAILABLE',
                            'milestones': milestones('BLOCKED')}
                objective_clause = ' AND r.objective_id = :objective'
                params['objective'] = objective_id
            row = session.execute(text("""
                SELECT r.id AS run_id, r.assessment_revision,
                       a.attempt_no, a.reserved_at,
                       rec.outcome AS receipt_outcome,
                       rec.created_at AS receipt_at,
                       (SELECT count(*) FROM project1_ai.attempts a2
                         WHERE a2.run_id = r.id
                           AND a2.owner_user_id = r.owner_user_id
                           AND a2.stage = a.stage
                           AND (:family IS NULL OR a2.prompt_version LIKE :family)
                        ) AS attempts_reserved
                  FROM project1_ai.runs r
                  JOIN project1_ai.attempts a
                    ON a.run_id = r.id AND a.owner_user_id = r.owner_user_id
                  LEFT JOIN project1_ai.attempt_receipts rec
                    ON rec.run_id = a.run_id
                   AND rec.attempt_no = a.attempt_no
                   AND rec.owner_user_id = a.owner_user_id
                 WHERE r.owner_user_id = :actor
                   AND r.assessment_id = :assessment
                   AND a.stage = :stage
            """ + family_clause + objective_clause + """
                 ORDER BY a.reserved_at DESC
                 LIMIT 1
            """), params).mappings().one_or_none()
            session.rollback()
    except WorkflowHeld:
        raise
    except SQLAlchemyError:
        raise WorkflowHeld('WORKFLOW_STORAGE_UNAVAILABLE') from None

    if row is None:
        return {'stage': stage, 'state': 'BLOCKED', 'reason': 'NO_ATTEMPT_RESERVED',
                'run_id': None, 'attempt_no': None, 'attempts_reserved': 0,
                'reserved_at': None, 'receipt_outcome': None,
                'receipt_at': None, 'assessment_revision': None,
                'stale': False, 'revision_bound': revision_bound,
                'currency_basis': ('ASSESSMENT_REVISION' if revision_bound
                                   else 'SOURCE_FINGERPRINT'),
                'objective_id': objective_id,
                'identity_basis': _identity_basis(objective_id, prompt_family),
                'prompt_family': prompt_family,
                'milestones': milestones('BLOCKED')}

    reserved_at = row['reserved_at']
    if reserved_at is not None and reserved_at.tzinfo is None:
        reserved_at = reserved_at.replace(tzinfo=timezone.utc)
    receipt_at = row['receipt_at']
    if receipt_at is not None and receipt_at.tzinfo is None:
        receipt_at = receipt_at.replace(tzinfo=timezone.utc)

    outcome = row['receipt_outcome']
    if outcome is None:
        waited = (moment - reserved_at) if reserved_at is not None else timedelta(0)
        if waited <= in_flight_grace():
            state, reason = 'PROCESSING', 'RESERVED_AWAITING_RECEIPT'
        else:
            # The reservation outlived the dispatch window with no receipt. That
            # is not a failure and not a success: the peer may or may not have
            # been reached, and the attempt is spent either way.
            state, reason = 'UNKNOWN_OUTCOME', 'RESERVED_PAST_DISPATCH_WINDOW'
    elif outcome == 'returned':
        state, reason = 'RETURNED', 'RECEIPT_RETURNED'
    elif outcome == 'unknown_outcome':
        state, reason = 'UNKNOWN_OUTCOME', 'RECEIPT_UNKNOWN_OUTCOME'
    else:
        state, reason = 'FAILED', f'RECEIPT_{str(outcome).upper()}'

    # Identity check (CP-PROG-01). A run recorded at a different revision than
    # the one the owner is now looking at belongs to a superseded confirmation;
    # its result may still be true of the old facts, so the state is preserved
    # and only qualified. `stale` is a qualifier, not a state, precisely so that
    # marking an execution "not current" does not erase the evidence it carries.
    #
    # Only where revision is the binding assertion. QG writes the sentinel 0, so
    # applying this there compared 0 with the real revision and called a current
    # execution stale on every read -- a false statement, not a conservative one.
    recorded_revision = row['assessment_revision']
    stale = is_stale(recorded_revision, current_revision,
                     revision_bound=revision_bound)

    return {
        'stage': stage,
        'state': state,
        'reason': reason,
        'run_id': str(row['run_id']),
        'attempt_no': int(row['attempt_no']),
        'attempts_reserved': int(row['attempts_reserved'] or 0),
        'reserved_at': reserved_at.isoformat() if reserved_at else None,
        'receipt_outcome': outcome,
        'receipt_at': receipt_at.isoformat() if receipt_at else None,
        'assessment_revision': recorded_revision,
        'stale': stale,
        'revision_bound': revision_bound,
        'currency_basis': ('ASSESSMENT_REVISION' if revision_bound
                           else 'SOURCE_FINGERPRINT'),
        'objective_id': objective_id,
        'identity_basis': _identity_basis(objective_id, prompt_family),
        'prompt_family': prompt_family,
        'milestones': milestones(state),
    }


def refine_with_domain(status: dict, *, persisted: int,
                       pending_validation: int,
                       attributable: bool = True,
                       disposition: str | None = None) -> dict:
    """Upgrade a ledger ``RETURNED`` once the domain table has been consulted.

    The ledger records that the provider answered. Whether the governed write
    landed is a different fact, held by a different table. Keeping the upgrade
    here — rather than inside :func:`execution_status` — is what lets the
    interface say "returned but not persisted" instead of claiming a persistence
    that never happened.

    ``attributable`` is the identity gate (CP-PROG-01). It is true only when the
    domain rows can be joined to *this* attempt. ``m2_qg_candidates`` carries
    ``run_id`` and ``attempt_no``, so a QG count can be attempt-bound.
    ``m2_bdj_objective_proposals`` carries neither — its ``evaluation_id`` is a
    fresh ``uuid4()`` per evaluation (verified: 0 rows join to
    ``project1_ai.runs.id``), so an assessment-wide proposal count cannot prove
    that the current attempt wrote anything.

    When ``attributable`` is false the count is still reported (it is a true
    statement about the assessment) but it can no longer complete the
    ``PERSISTED`` milestone: the state stays ``RETURNED`` with the explicit
    reason ``PERSISTENCE_UNATTRIBUTABLE``. This fails closed, which is the point
    — a historical proposal must never mark a new attempt as persisted.

    ``disposition`` (DD-209/DD-210) is the route-recorded ending from
    ``objective_disposition``. A zero-row ``RETURNED`` with a known disposition
    names the ending instead of the catch-all: the owner can then see "the
    duplicate guard withheld this" rather than "the write failed". It refines
    only the ``persisted <= 0`` branch — a disposition claiming PERSISTED over
    a zero count is a contradictory record and is reported, never believed.
    """
    domain = {'persisted': persisted, 'pending_validation': pending_validation,
              'attributable': attributable}
    if disposition is not None:
        domain['disposition'] = disposition
    if status.get('state') != 'RETURNED':
        return {**status, 'domain': domain}
    if not attributable:
        return {**status, 'state': 'RETURNED',
                'reason': 'PERSISTENCE_UNATTRIBUTABLE',
                'domain': domain,
                'milestones': milestones('PERSISTENCE_UNATTRIBUTABLE')}
    if persisted <= 0:
        reason = _DISPOSITION_REASONS.get(disposition, 'RETURNED_NOT_PERSISTED')
        return {**status, 'state': 'RETURNED', 'reason': reason,
                'domain': domain,
                'milestones': milestones(reason)}
    if pending_validation > 0:
        return {**status, 'state': 'VALIDATING', 'reason': 'PERSISTED_PENDING_VALIDATION',
                'domain': domain, 'milestones': milestones('VALIDATING')}
    return {**status, 'state': 'PERSISTED', 'reason': 'PERSISTED_AND_VALIDATED',
            'domain': domain, 'milestones': milestones('PERSISTED')}
