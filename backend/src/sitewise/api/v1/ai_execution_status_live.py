"""AI execution status: what the ledger actually recorded, for BDJ and QG.

Why this route exists
---------------------
The existing "AI Execution Status" card told the owner the truth and nothing
else: that the read response it was built from carried no execution status, so
none was claimed. That is honest but useless — the ledger *does* know, it just
had no owner-scoped read.

This route is that read. It composes three facts that are already persisted:

* ``project1_ai.runs`` / ``attempts`` / ``attempt_receipts`` — whether an attempt
  was reserved, and what the provider recorded;
* the domain table for each purpose — whether a governed write landed, *and
  whether it can be attributed to this attempt*;
* nothing else.

What it deliberately does not do
--------------------------------
* No percentage. The ledger records discrete states, not fractions, so
  ``progress_percent`` is present and ``null`` rather than an invented number.
* No second ledger and no progress table. If the ledger has no row, the answer is
  ``BLOCKED`` — "no attempt has been reserved" — not an estimate.
* It does not dispatch anything. Reading this never invokes a model, which is
  what makes it safe to poll.
* It grants no authority: ``scientific_approval`` and ``fielding_authorized``
  are false because a progress reading is not a permission.
* No ``DISPATCHED`` milestone. See ``runs.MILESTONES`` — nothing durable records
  dispatch, so the contract does not claim it (CP-PROG-03).

Owner scoping
-------------
The ledger is read under the restricted execution principal and filtered by
``owner_user_id``; the domain counts are read through the M2 principal, whose
policies are anchored on the acting owner. A foreign assessment yields an empty
reading, not another owner's run.

Identity (CP-PROG-01)
---------------------
Every purpose is read with ``current_revision`` so an attempt made before the
owner re-confirmed M2 is reported as ``stale`` instead of as the current
execution. Domain counts are attempt-bound where the schema allows it: QG
candidates carry ``run_id``/``attempt_no``, BDJ proposals do not, so BDJ
persistence is reported as *unattributable* and can never complete the
``PERSISTED`` milestone for a new attempt.
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import create_engine as sa_create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from sitewise.core.config import settings
from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
from sitewise.project1 import runs
from sitewise.project1 import objective_disposition as objective_disposition_module
from sitewise.project1.contracts import WorkflowHeld

router = APIRouter()

Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]


@lru_cache(maxsize=2)
def _status_engine(url: str):
    return sa_create_engine(url, hide_parameters=True, pool_pre_ping=True)


def get_status_ledger_engine():
    """Read-only ledger engine for the consolidated research database.

    The write-side objective-proposal guards pin a disposable target and are
    deliberately not reused here: a status read must work against an assessment
    whose attempts were recorded in the consolidated database. ``runs.execution_status``
    still switches every transaction to ``p1ai_runtime`` and refuses a
    superuser/BYPASSRLS session, so this read grants no write authority and
    bypasses no row-level security.
    """
    raw = settings.project1_runtime_database_url.get_secret_value() or settings.database_url
    try:
        url = make_url(raw)
    except (ArgumentError, ValueError, TypeError):
        raise HTTPException(503, detail={'code': 'AI_EXECUTION_LEDGER_UNAVAILABLE'}) from None
    if url.drivername != 'postgresql+psycopg2' or url.database != settings.m2_expected_database:
        raise HTTPException(503, detail={'code': 'AI_EXECUTION_LEDGER_UNAVAILABLE'})
    return _status_engine(raw)


def get_status_m2_engine():
    from sitewise.db.m2_session import get_m2_engine
    return get_m2_engine()


StatusLedgerEngine = Annotated[object, Depends(get_status_ledger_engine)]
StatusM2Engine = Annotated[object, Depends(get_status_m2_engine)]

#: Contract identity. Bumped when a consumer-visible field changes meaning.
#: ``/2`` adds attempt-bound persistence, the revision guard, per-milestone
#: status and the reported timing policy. Additive only: every ``/1`` field is
#: still present with its original meaning.
#:
#: ``/3`` narrows ``BDJ`` to the *source* evaluation and adds ``BDJ_OBJECTIVE``
#: for the generation pass. Both reserve the one ``BDJ`` ledger stage, so ``/2``
#: reported whichever ran last: after a generation pass the findings card read
#: that attempt as its own, said the source attempt was spent, and withdrew the
#: Run control on a source that had never been evaluated. The meaning of ``BDJ``
#: therefore changed, which is exactly when this constant is supposed to move.
CONTRACT = 'sitewise-ai-execution-status/3'

#: The purposes the owner asked to see. ``EXPLANATION`` runs exist in the
#: ledger but belong to the Stage 4 report surface, not to this card.
#:
#: ``(purpose, ledger stage, prompt family)``. The family is what makes two
#: purposes that share a stage distinguishable; ``None`` means the stage has one
#: purpose and the stage label alone identifies it.
PURPOSES = (
    ('BDJ', 'BDJ', 'SOURCE'),
    ('BDJ_OBJECTIVE', 'BDJ', 'OBJECTIVE'),
    ('QG', 'QG', None),
)

#: Which table each purpose's "persisted" figure is counted from, and which
#: table holds its *result*. They are different tables for BDJ because objective
#: proposal generation and the BDJ source evaluation are different pipelines
#: (DD-124): the card used to print a green "Persisted" rail above
#: "NO_CURRENT_RESULT" without saying that the rail counts proposals and the
#: status line reads results. Naming both removes the apparent contradiction
#: without inserting a row into either.
DOMAIN_STORES = {
    'BDJ': 'project1_ai.bdj_results',
    'BDJ_OBJECTIVE': 'public.m2_bdj_objective_proposals',
    'QG': 'public.m2_qg_candidates',
}

#: The store the *assessment-wide* figure is counted from.
#:
#: This is a different table from ``DOMAIN_STORES`` for the BDJ purpose, and
#: saying so is the whole point. ``DOMAIN_STORES['BDJ']`` names where the
#: attempt-bound ``persisted`` figure comes from (``bdj_results``, via
#: ``_bdj_result_count``), while ``domain_assessment_wide`` is taken from
#: ``_domain_counts()['BDJ']``, which counts rows in
#: ``m2_bdj_objective_proposals``. One label over both figures claimed they came
#: from the same table, so "0 persisted" beside "31 assessment-wide" read as a
#: contradiction when it was two true counts over two different stores.
WIDE_STORES = {
    'BDJ': 'public.m2_bdj_objective_proposals',
    'BDJ_OBJECTIVE': 'public.m2_bdj_objective_proposals',
    'QG': 'public.m2_qg_candidates',
}

#: The store the BDJ "current result" line reads. Empty is a real answer here:
#: it means the source evaluation has not been run, not that it was lost.
BDJ_RESULT_STORE = 'project1_ai.bdj_results'

#: Baseline attribution capability, per purpose.
#:
#: QG candidates carry ``run_id`` and ``attempt_no``, so a QG figure can always
#: be narrowed to an attempt. BDJ objective proposals carry neither *until*
#: migration 20261126_01 adds them — ``evaluation_id`` is a fresh ``uuid4()`` per
#: evaluation and joins to no ledger row (measured: 0 of 20 rows join
#: ``project1_ai.runs.id``). The constant therefore records the pre-migration
#: baseline; the route upgrades BDJ at request time when the columns exist
#: (``_has_bdj_identity``). Keeping the baseline here means the limitation is
#: visible in one place and cannot be quietly "fixed" by counting harder.
ATTRIBUTABLE = {'BDJ': False, 'BDJ_OBJECTIVE': False, 'QG': True}


def _bdj_result_count(ledger_engine, actor_id, run_id, attempt_no) -> int | None:
    """How many ``bdj_results`` rows this exact attempt wrote.

    The source evaluation's result lives in ``project1_ai.bdj_results``, not in
    the proposals table, so it has to be counted through the ledger principal.
    ``None`` means the count could not be read, which is not zero: the caller
    reports it as unattributable rather than as "nothing was persisted".
    """
    if run_id is None or attempt_no is None:
        return None
    try:
        with ledger_engine.connect() as conn:
            return int(conn.execute(text(
                'SELECT count(*) FROM project1_ai.bdj_results'
                ' WHERE run_id = :run AND attempt_no = :n'
                '   AND owner_user_id = :actor'),
                {'run': str(run_id), 'n': int(attempt_no),
                 'actor': str(actor_id)}).scalar_one())
    except Exception:  # noqa: BLE001 - an unreadable count is not a zero
        return None


def _current_revision(engine, assessment_id, owner_user_id) -> int | None:
    """The M2 revision the owner is looking at, or ``None`` if unreadable.

    ``None`` disables the staleness qualifier rather than guessing a revision:
    an unreadable revision must not silently make every execution look current,
    and it must not make every execution look stale either.
    """
    try:
        # m2_assessments is RLS-scoped. Reading it through the app principal
        # returned no row and the rail reported ``current_revision: null``,
        # which disabled the staleness qualifier for every purpose. Bind the
        # same restricted principal the other M2 reads use, with the owner in
        # the actor GUC, so a real revision is reported as a real revision and
        # only a genuinely unreadable one is left unknown.
        from sitewise.repositories.m2_context_bindings import (
            bind_restricted_principal,
        )

        with engine.connect() as conn:
            bind_restricted_principal(conn, owner_user_id)
            value = conn.execute(text(
                'SELECT revision FROM public.m2_assessments WHERE id = :a'),
                {'a': str(assessment_id)}).scalar()
            return None if value is None else int(value)
    except Exception:  # noqa: BLE001 - an unreadable revision is "not checked"
        return None


#: Whether the proposals table carries the attempt identity yet (proposed
#: migration 20261126_01). Cached: the answer cannot change while the process
#: runs except by applying that migration, which restarts the app anyway.
_BDJ_IDENTITY: bool | None = None


def _has_bdj_identity(conn) -> bool:
    """Whether a BDJ proposal row can carry its attempt identity.

    A probe that cannot run (no ``information_schema``) answers False: an
    unattributable reading is the conservative answer, and it is already what the
    projection reports when the migration is absent.
    """
    global _BDJ_IDENTITY
    if _BDJ_IDENTITY is None:
        try:
            _BDJ_IDENTITY = conn.execute(text(
                "SELECT 1 FROM information_schema.columns"
                " WHERE table_schema='public'"
                "   AND table_name='m2_bdj_objective_proposals'"
                "   AND column_name='run_id'")).first() is not None
        except Exception:  # noqa: BLE001 - unknown schema is "cannot bind"
            return False
    return _BDJ_IDENTITY


def _domain_counts(engine, actor_id, assessment_id, *, qg_run_id, qg_attempt_no,
                   bdj_run_id=None, bdj_attempt_no=None) -> dict:
    """How many governed rows each purpose has written for this assessment.

    Read through the M2 principal so the owner policies apply. A failure here is
    reported as "unknown", never as zero: zero would read as "nothing was
    persisted", which is a much stronger claim than "the count could not be
    read".

    The QG figure is returned twice: assessment-wide, and narrowed to the exact
    attempt when that attempt is known. Only the narrow figure may complete the
    ``PERSISTED`` milestone.
    """
    from sitewise.repositories.m2_context_bindings import bind_restricted_principal
    from sitewise.services.business_context_v1 import ContextRefused

    try:
        with engine.connect() as conn:
            try:
                bind_restricted_principal(conn, actor_id)
            except ContextRefused as exc:
                raise WorkflowHeld(exc.code) from None
            proposals, approved = conn.execute(text("""
                SELECT count(*),
                       count(*) FILTER (WHERE review_state = 'APPROVED')
                  FROM public.m2_bdj_objective_proposals
                 WHERE assessment_id = :a
            """), {'a': str(assessment_id)}).one()
            # Admission is a *different* fact from the owner's approval, and it
            # is recorded in its own table: an approved objective can still be
            # refused as research-unsuitable (BUSINESS_DECISION_REQUIRED). Both
            # numbers are reported so the interface cannot present one as the
            # other (DD-061).
            admitted = conn.execute(text("""
                SELECT count(*) FROM public.m2_bdj_objective_admissions
                 WHERE assessment_id = :a AND decision = 'WORTH_RESEARCHING'
            """), {'a': str(assessment_id)}).scalar_one()
            candidates, pending, run_bound = conn.execute(text("""
                SELECT count(*),
                       count(*) FILTER (
                           WHERE candidate_state NOT IN ('VALIDATED', 'ABSTAINED')),
                       count(*) FILTER (WHERE run_id IS NOT NULL)
                  FROM public.m2_qg_candidates
                 WHERE assessment_id = :a
            """), {'a': str(assessment_id)}).one()

            # Attempt-bound QG counts. Absent a run id there is nothing to bind
            # to, and the caller is told so rather than shown the wide figure.
            qg_bound = {'persisted': 0, 'pending_validation': 0, 'bound': False}
            if qg_run_id is not None and qg_attempt_no is not None:
                bound_persisted, bound_pending = conn.execute(text("""
                    SELECT count(*),
                           count(*) FILTER (
                               WHERE candidate_state NOT IN ('VALIDATED', 'ABSTAINED'))
                      FROM public.m2_qg_candidates
                     WHERE assessment_id = :a
                       AND run_id = :run
                       AND attempt_no = :n
                """), {'a': str(assessment_id), 'run': str(qg_run_id),
                       'n': int(qg_attempt_no)}).one()
                qg_bound = {'persisted': int(bound_persisted),
                            'pending_validation': int(bound_pending),
                            'bound': True}

            # The same narrowing for BDJ, available only once the identity
            # columns exist. Before that the answer stays "not attributable",
            # which is what stops six historical proposals from completing a
            # brand-new attempt (CP-PROG-01 / CP-FINAL-02).
            bdj_bound = {'persisted': 0, 'pending_validation': 0, 'bound': False}
            if (bdj_run_id is not None and bdj_attempt_no is not None
                    and _has_bdj_identity(conn)):
                bdj_persisted = conn.execute(text("""
                    SELECT count(*)
                      FROM public.m2_bdj_objective_proposals
                     WHERE assessment_id = :a
                       AND run_id = :run
                       AND attempt_no = :n
                """), {'a': str(assessment_id), 'run': str(bdj_run_id),
                       'n': int(bdj_attempt_no)}).scalar_one()
                bdj_bound = {'persisted': int(bdj_persisted),
                             'pending_validation': 0, 'bound': True}
    except WorkflowHeld:
        raise
    except Exception:  # noqa: BLE001 - a count failure must not read as zero
        return {'readable': False,
                'BDJ': {'persisted': 0, 'pending_validation': 0,
                        'approved': 0, 'admitted': 0,
                        'bound': {'persisted': 0, 'pending_validation': 0,
                                  'bound': False}},
                'QG': {'persisted': 0, 'pending_validation': 0,
                       'run_bound': 0, 'bound': {'persisted': 0,
                                                 'pending_validation': 0,
                                                 'bound': False}}}
    return {
        'readable': True,
        'BDJ': {'persisted': int(proposals),
                'pending_validation': 0,
                'approved': int(approved),
                'admitted': int(admitted),
                'bound': bdj_bound},
        'QG': {'persisted': int(candidates), 'pending_validation': int(pending),
               'run_bound': int(run_bound), 'bound': qg_bound},
    }


@router.get('/assessments/{assessment_id}/ai-execution-status')
def read_execution_status(assessment_id: UUID, user: Owner, response: Response,
                          ledger_engine: StatusLedgerEngine,
                          m2_engine: StatusM2Engine,
                          revision: int | None = None,
                          objective_id: str | None = None):
    """Per-purpose execution state, derived from the persisted ledger.

    ``revision`` is optional and defaults to the assessment's current M2
    revision. Supplying it explicitly lets a caller ask "was this execution made
    against revision N?" rather than "is it current?".

    ``objective_id`` scopes the QG reading to one approved additional research
    objective. Without it the QG rail is a stage-wide reading, which is correct
    for a single objective and misleading for two: it shows the newest attempt
    whichever objective produced it (CP-FINAL-04).
    """
    response.headers['Cache-Control'] = 'no-store'
    actor = user.user_id

    # Resolve the revision *before* the ledger is read.
    #
    # This used to happen after the loop below, which made the staleness
    # qualifier dead in production: `execution_status` received
    # `current_revision=None`, `is_stale` treats "unknown revision" as "not
    # checked" (correctly — an unreadable revision must not mark everything
    # stale), and every execution was therefore reported `stale: false`. The
    # response then printed the resolved revision beside that `false`, so a
    # superseded execution looked like a current one that had passed the check
    # (CP-PROG-01 / CP-P04). The client sends no `revision`, so this was the
    # default path, not an edge case.
    if revision is None:
        revision = _current_revision(m2_engine, assessment_id, user.user_id)

    # Ledger first: the QG domain counts have to be narrowed to the attempt the
    # ledger names, so the identity is needed before the counts are read.
    statuses: dict[str, dict] = {}
    for purpose, stage, family in PURPOSES:
        try:
            statuses[purpose] = runs.execution_status(
                ledger_engine, actor, assessment_id, stage=stage,
                prompt_family=family,
                # Revision binds BDJ; QG records the sentinel 0 on purpose, so
                # comparing it with a real revision would call every QG
                # execution stale. QG currency is a fingerprint comparison.
                revision_bound=(stage != 'QG'),
                current_revision=revision,
                objective_id=(objective_id if purpose == 'QG' else None))
        except WorkflowHeld as exc:
            # A ledger that cannot be read is not a stage that never ran.
            statuses[purpose] = {
                'stage': stage, 'state': 'UNKNOWN_OUTCOME',
                'reason': str(exc), 'run_id': None, 'attempt_no': None,
                'attempts_reserved': 0, 'reserved_at': None,
                'receipt_outcome': None, 'receipt_at': None,
                'assessment_revision': None, 'stale': False,
                'revision_bound': (stage != 'QG'),
                'currency_basis': ('ASSESSMENT_REVISION' if stage != 'QG'
                                   else 'SOURCE_FINGERPRINT'),
                'objective_id': objective_id if purpose == 'QG' else None,
                'identity_basis': 'UNAVAILABLE',
                'milestones': runs.milestones('UNKNOWN_OUTCOME'),
                'ledger_readable': False,
            }

    qg = statuses['QG']
    bdj = statuses['BDJ']
    bdj_objective = statuses['BDJ_OBJECTIVE']
    # Proposals are written by the generation pass, so the proposal counts bind
    # to *that* run. Binding them to the source run would attribute one
    # purpose's rows to the other's attempt.
    domain = _domain_counts(m2_engine, actor, assessment_id,
                            qg_run_id=qg.get('run_id'),
                            qg_attempt_no=qg.get('attempt_no'),
                            bdj_run_id=bdj_objective.get('run_id'),
                            bdj_attempt_no=bdj_objective.get('attempt_no'))
    domain['BDJ_OBJECTIVE'] = domain['BDJ']
    # The source purpose's persisted figure is its own table, read through the
    # ledger principal. None (unreadable) stays unattributable rather than 0.
    source_results = _bdj_result_count(ledger_engine, actor,
                                       bdj.get('run_id'), bdj.get('attempt_no'))
    # Capability, not this reading's outcome: "can BDJ persistence be bound to an
    # attempt at all in this schema?" The per-purpose flag below says whether
    # *this* figure is bound, which is a different question.
    try:
        with m2_engine.connect() as _conn:
            bdj_capable = _has_bdj_identity(_conn)
    except Exception:  # noqa: BLE001 - unknown capability is reported as absent
        bdj_capable = False

    # DD-209/DD-210: the route records *why* an objective attempt ended with no
    # row (duplicate withheld / valid empty set / validation refused / write
    # failed). Fetch the attempt-bound disposition so the refinement below can
    # name the ending instead of the catch-all. Unreadable or unrecorded is
    # None, which leaves the reason exactly as it was — the disposition is an
    # upgrade, never a downgrade, and never a precondition.
    objective_disposition = None
    if bdj_objective.get('run_id') and bdj_objective.get('attempt_no'):
        objective_disposition = objective_disposition_module.latest_for_attempt(
            ledger_engine, actor_id=actor,
            run_id=bdj_objective['run_id'],
            attempt_no=int(bdj_objective['attempt_no']))

    purposes = []
    for purpose, stage, family in PURPOSES:
        status = statuses[purpose]
        counts = domain[purpose]
        attributable = bool(ATTRIBUTABLE[purpose])
        if purpose == 'BDJ':
            # The source evaluation persists to ``bdj_results``. A row there for
            # this exact attempt is what completes PERSISTED; an unreadable
            # count does not.
            #
            # Attribution is *readability*, not size. ``_bdj_result_count``
            # filters on ``run_id`` + ``attempt_no`` + owner, so a count that
            # came back is by construction bound to this attempt — including a
            # count of zero, which is the strongest possible statement that the
            # governed write did not land. Requiring ``> 0`` here made a zero
            # indistinguishable from "cannot tell" and forced every failed
            # persist into PERSISTENCE_UNATTRIBUTABLE, which is why the
            # interface never learned that the result was lost and kept
            # withdrawing the completion action with a claim that the ledger
            # forbids it. The ledger does permit one completion attempt.
            persisted = source_results or 0
            pending = 0
            attributable = source_results is not None
        elif purpose == 'QG':
            bound = counts.get('bound') or {}
            persisted = int(bound.get('persisted', 0))
            pending = int(bound.get('pending_validation', 0))
            # A QG count is attempt-bound only when the ledger named the attempt
            # *and* the rows carry that binding. Otherwise it is a true figure
            # about the assessment that cannot complete this attempt.
            attributable = bool(bound.get('bound'))
        else:
            bound = counts.get('bound') or {}
            persisted = int(bound.get('persisted', 0))
            pending = 0
            attributable = bool(bound.get('bound'))
        refined = runs.refine_with_domain(
            status, persisted=persisted, pending_validation=pending,
            attributable=attributable,
            disposition=(objective_disposition['disposition']
                         if (purpose == 'BDJ_OBJECTIVE'
                             and objective_disposition) else None))
        purposes.append({
            'purpose': purpose,
            **refined,
            # Say what the number above was counted from. Without this, a
            # "Persisted" rail and a "NO_CURRENT_RESULT" status line read as a
            # contradiction when they are two true facts about two stores.
            'domain_store': DOMAIN_STORES[purpose],
            # The wide figure is reported beside the narrow one so the interface
            # can say "6 stored, none attributable to this attempt" instead of
            # silently dropping history.
            'domain_assessment_wide': {
                'persisted': counts.get('persisted', 0),
                'pending_validation': counts.get('pending_validation', 0),
                'run_bound': counts.get('run_bound', 0),
                # Named separately because for the BDJ purpose this figure is
                # counted from a different table than ``domain_store`` above.
                'store': WIDE_STORES[purpose],
            },
        })

    return {
        'contract': CONTRACT,
        'assessment_id': str(assessment_id),
        'current_revision': revision,
        # Echoed so a client polling two objectives can discard a response that
        # belongs to the other one (CP-FINAL-04).
        'objective_id': objective_id,
        'objective_scoped': objective_id is not None,
        'ledger': ('project1_ai.runs, project1_ai.attempts, '
                   'project1_ai.attempt_receipts'),
        # The rail is refined by the attempt-bound count named in each purpose;
        # the current-result line reads ``result_store`` instead. They are
        # different tables for BDJ (DD-124).
        'result_store': BDJ_RESULT_STORE,
        'states': list(runs.EXECUTION_STATES),
        # Four, not five. ``DISPATCHED`` is absent because nothing durable
        # records it; listed explicitly so a client cannot mistake the omission
        # for an oversight and draw a fifth tick.
        'milestones': list(runs.MILESTONES),
        'unprovable_milestones': ['DISPATCHED'],
        'timing': {
            'provider_timeout_seconds': runs.provider_timeout_seconds(),
            'grace_seconds': int(runs.in_flight_grace().total_seconds()),
        },
        'purposes': purposes,
        # Present and null on purpose: an omitted key would look like an
        # oversight, and a number here would be invented.
        'progress_percent': None,
        'progress_note': ('No percentage is reported. The ledger records '
                          'discrete states, not fractional progress.'),
        'domain_readable': domain['readable'],
        # The owner's approval and the scientific admission are reported side by
        # side because they are different acts with different outcomes. Stage 3
        # previously counted a legacy list that never held a proposal, so it
        # printed "0 / 0 approved" beside a card saying "Approved by you"
        # (DD-061).
        'bdj_objectives': {
            'proposed': domain['BDJ']['persisted'],
            'approved': domain['BDJ']['approved'],
            'admitted': domain['BDJ']['admitted'],
            'readable': domain['readable'],
            # Whether *this* figure is bound to the attempt, and separately
            # whether this schema can bind one at all. Before the identity
            # migration both are false and the rail stops at Returned; after it,
            # a bound figure can complete Persisted and an unbound one still
            # cannot.
            'persistence_attributable': bool(
                (domain['BDJ'].get('bound') or {}).get('bound')),
            'attribution_capability': ('EXACT' if bdj_capable
                                       else 'UNAVAILABLE'),
        },
        'scientific_approval': False,
        'fielding_authorized': False,
    }
