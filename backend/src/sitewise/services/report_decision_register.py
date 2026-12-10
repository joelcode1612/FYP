"""Section 04's source of truth: the research and question decisions.

Why this module exists
----------------------
Section 04 read ``assessment['requirements']['question_decisions']`` — the
marketplace's legacy Step-2 preference blob. Once stage 2 is completed through
an M2 confirmation, ``requirements`` is NULL **by design**, so the section
carried zero items on every real assessment while still reporting
``DECISION_REGISTER_RENDERED`` and a purpose line promising *"the research
objective and every question decision in this session"*. Three separate things
were wrong with that:

* the register was never read — the reason code asserted a render that did not
  happen;
* the research objective was not in the document at all, even though the
  decision chain for it (proposal -> owner decision -> admission -> disposition)
  existed in the M2 store at the current confirmed revision;
* the only numbers it could report were the legacy form's, so a reader saw
  ``question_decision_count: 0`` beside a confirmation that had approved a BDJ
  proposal and admitted an objective.

This module reads the M2 decision chain instead, and nothing else. It is
read-only, actor-bound, and scoped to the **current** confirmation: a decision
recorded against revision 24 is not a decision for revision 25, and the report
must not present it as one.

What it distinguishes
---------------------
``DECISION_REGISTER_PRESENT``
    At least one decision record exists at the current confirmed revision.
``DECISIONS_SUPERSEDED``
    Decision records exist, but only at earlier revisions. Reported as
    ``PARTIAL`` with the superseded count: the history is visible and is
    explicitly not current.
``NO_DECISION_RECORDED``
    Nothing at the current revision and nothing earlier. A genuine absence.
``NO_M2_LINK`` / ``DECISION_REGISTER_UNAVAILABLE``
    No M2 assessment, or the store could not be read. Neither is an absence.

The four are kept apart because they call for four different sentences, and
because collapsing them is what produced the original false claim.

What it never does
------------------
It does not promote a row. A proposal is reported at its own ``review_state``,
an admission at its own ``decision``/``policy_disposition``, and a candidate at
its own review decision. No row is described as an approved research objective
unless the chain says so: ``m2_confirmed_uncertainties`` rows carry a
``verified`` flag computed by the same predicate Stage 3 uses, imported rather
than re-written so the two cannot disagree.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import text

from sitewise.services import report_inventory_provenance as provenance

CONTRACT_VERSION = 'report-decision-register/1'

#: At least one current decision record. Renders as an administrative register.
STATE_PRESENT = 'DECISION_REGISTER_PRESENT'
#: Records exist only at superseded revisions.
STATE_SUPERSEDED = 'DECISIONS_SUPERSEDED'
#: Nothing recorded at any revision.
STATE_NONE = 'NO_DECISION_RECORDED'
#: The assessment has no M2 research record to read.
STATE_NO_LINK = 'NO_M2_LINK'
#: The store could not be read. Never downgraded to "nothing recorded".
STATE_UNAVAILABLE = 'DECISION_REGISTER_UNAVAILABLE'
#: The M2 assessment exists but has no confirmed revision, so no decision can be
#: bound to it.
STATE_REVISION_UNRESOLVED = 'M2_REVISION_UNRESOLVED'

STATES = (STATE_PRESENT, STATE_SUPERSEDED, STATE_NONE, STATE_NO_LINK,
          STATE_UNAVAILABLE, STATE_REVISION_UNRESOLVED)

#: The M2 tables are RLS-scoped on ``project1.actor_id``; binding it keeps the
#: predicate transaction-local and off any pooled connection.
_BIND = text("SELECT set_config('project1.actor_id', :actor, true)")

_HEAD_SQL = text(
    'SELECT a.id, a.revision, a.confirmed_revision, '
    '       c.id AS confirmation_id, c.assessment_revision, '
    '       c.snapshot_digest '
    '  FROM public.m2_assessments a '
    '  LEFT JOIN public.m2_confirmation_snapshots c '
    '         ON c.assessment_id = a.id '
    '        AND c.assessment_revision = a.revision '
    '        AND a.confirmed_revision = a.revision '
    '        AND c.actor_user_id = a.owner_user_id '
    ' WHERE a.id = :id'
)

#: The BDJ proposal chain at the current revision. ``research_objective`` is the
#: entrepreneur-facing text of the proposal; ``review_state`` is the owner's own
#: decision on it, and is reported as such.
_PROPOSALS_SQL = text(
    'SELECT proposal_id, review_state, validation_status, recommendation_status, '
    '       research_objective, problem, execution_mode, confirmation_revision, '
    '       created_at '
    '  FROM public.m2_bdj_objective_proposals '
    ' WHERE assessment_id = :assessment AND confirmation_revision = :revision '
    ' ORDER BY created_at'
)

#: One decision per proposal: the latest. A plain join would fan out, because a
#: proposal may be re-decided.
_DECISIONS_SQL = text(
    'SELECT DISTINCT ON (proposal_id) proposal_id, decision, decided_at '
    '  FROM public.m2_bdj_objective_decisions '
    ' WHERE proposal_id = ANY(CAST(:ids AS uuid[])) '
    ' ORDER BY proposal_id, decided_at DESC'
)

#: Admissions are keyed by assessment + revision, **not** by proposal: a fixed
#: objective (O1..O6) can be admitted with no BDJ proposal behind it, and
#: ``objective_resolution.collect`` — which reads admissions by ``proposal_id`` —
#: therefore cannot see it. That is why this read is here rather than reusing
#: ``collect``'s ``admissions`` block.
_ADMISSIONS_SQL = text(
    'SELECT admission_id, objective_id, proposal_id, decision, '
    '       policy_classification, policy_disposition, confirmation_revision '
    '  FROM public.m2_bdj_objective_admissions '
    ' WHERE assessment_id = :assessment AND confirmation_revision = :revision '
    ' ORDER BY created_at'
)

#: QG candidates at the current revision, with the latest review decision.
_CANDIDATES_SQL = text(
    'SELECT qc.candidate_id, qc.objective_id, qc.objective_kind, '
    '       qc.candidate_state, qc.structural_status, qc.semantic_status, '
    '       qc.provenance_status, qc.assessment_revision, '
    '       rv.decision AS review_decision, rv.recorded_at AS review_recorded_at '
    '  FROM public.m2_qg_candidates qc '
    '  LEFT JOIN LATERAL ('
    '       SELECT r.decision, r.recorded_at '
    '         FROM public.m2_qg_candidate_reviews r '
    '        WHERE r.candidate_id = qc.candidate_id '
    '        ORDER BY r.recorded_at DESC LIMIT 1'
    '  ) rv ON true '
    ' WHERE qc.assessment_id = :assessment '
    '   AND qc.assessment_revision = :revision '
    ' ORDER BY qc.created_at'
)

#: Confirmed uncertainties bound to the current confirmation, each with the
#: shared Stage-3 verification predicate. ``{VERIFIED}`` is substituted with
#: ``assessment_progress.VERIFIED_OBJECTIVE_SQL`` so "verified" means one thing
#: in the report and in the Stage 3 contract.
_OBJECTIVES_SQL = """
WITH cur AS (
    SELECT CAST(:assessment AS uuid) AS m2_id,
           CAST(:confirmation AS uuid) AS confirmation_id,
           CAST(:revision AS integer) AS assessment_revision,
           CAST(:digest AS text) AS snapshot_digest,
           CAST(:actor AS uuid) AS owner_user_id
)
SELECT u.id, u.exact_text, s.provenance->>'priority' AS priority,
       s.provenance->>'owner_decision' AS owner_decision,
       s.provenance->>'approval_status' AS approval_status,
       s.provenance->>'objective_contract' AS objective_contract,
       COALESCE({verified}, false) AS verified
  FROM cur
  JOIN public.m2_confirmed_uncertainties u
    ON u.confirmation_id = cur.confirmation_id
  LEFT JOIN public.m2_research_objective_sources s ON s.objective_id = u.id
 ORDER BY u.created_at
"""

#: Everything recorded *before* the current revision. Counted, never rendered as
#: current, so a reader can see that decisions exist without being told they
#: apply to the revision this report describes.
_SUPERSEDED_SQL = text(
    'SELECT '
    ' (SELECT count(*) FROM public.m2_bdj_objective_proposals '
    '   WHERE assessment_id = :assessment '
    '     AND confirmation_revision < :revision) AS proposals, '
    ' (SELECT count(*) FROM public.m2_bdj_objective_admissions '
    '   WHERE assessment_id = :assessment '
    '     AND confirmation_revision < :revision) AS admissions, '
    ' (SELECT count(*) FROM public.m2_qg_candidates '
    '   WHERE assessment_id = :assessment '
    '     AND assessment_revision < :revision) AS questions, '
    ' (SELECT count(*) FROM public.m2_confirmed_uncertainties u '
    '    JOIN public.m2_confirmation_snapshots c '
    '      ON c.id = u.confirmation_id '
    '   WHERE c.assessment_id = :assessment '
    '     AND c.assessment_revision < :revision) AS objectives'
)


def _register(state: str, reason: str, detail: str, **extra: Any) -> dict:
    payload = {
        'contract_version': CONTRACT_VERSION,
        'state': state,
        'reason_code': reason,
        'detail': detail,
        'm2_assessment_id': None,
        'confirmation_id': None,
        'assessment_revision': None,
        'objectives': [],
        'proposals': [],
        'admissions': [],
        'questions': [],
        'superseded': {},
        'counts': {},
    }
    payload.update(extra)
    return payload


def _counts(register: dict) -> dict:
    """Per-kind counts, kept apart.

    One total would let "3 items" stand for any mix of proposals, admissions,
    candidates and objectives — and those are four different kinds of authority.
    """
    return {
        'objectives': len(register['objectives']),
        'objectives_verified': sum(1 for o in register['objectives'] if o['verified']),
        'objectives_permanent': sum(
            1 for o in register['objectives']
            if o.get('objective_provenance') == provenance.PERMANENT_OBJECTIVE),
        'objectives_additional_admitted': sum(
            1 for o in register['objectives']
            if o.get('objective_provenance')
            == provenance.APPROVED_ADDITIONAL_OBJECTIVE),
        'proposals': len(register['proposals']),
        'proposals_approved': sum(
            1 for p in register['proposals'] if p['review_state'] == 'APPROVED'),
        'admissions': len(register['admissions']),
        'questions': len(register['questions']),
        'questions_reviewed': sum(
            1 for q in register['questions'] if q['review_decision']),
    }


def load_decision_register(
    session: Any, *, actor_id: Any, m2_assessment_id: str | None,
    restored_sources: dict | None = None,
) -> dict:
    """Read the decision chain for one M2 assessment at its confirmed revision.

    ``session`` must be an M2-bound session. Every failure degrades to a named
    state: a report may not claim a decision exists because a query failed, and
    may not claim none exists either.
    """
    if restored_sources is not None:
        return restored_sources['decisions']
    if not m2_assessment_id:
        return _register(
            STATE_NO_LINK, STATE_NO_LINK,
            'This assessment has no confirmed M2 research record, so no research '
            'objective or question decision can be recorded for it.')

    try:
        session.execute(_BIND, {'actor': str(actor_id)})
        head = session.execute(
            _HEAD_SQL, {'id': str(m2_assessment_id)}).mappings().first()
        if head is None:
            session.rollback()
            return _register(
                STATE_UNAVAILABLE, 'M2_ASSESSMENT_NOT_READABLE',
                'The M2 assessment this report is bound to could not be read, so '
                'nothing is claimed about its research or question decisions.')

        revision = head['assessment_revision']
        if revision is None:
            session.rollback()
            return _register(
                STATE_REVISION_UNRESOLVED, STATE_REVISION_UNRESOLVED,
                'The M2 assessment has no current confirmed revision, so no '
                'decision can be bound to the revision this report describes.',
                m2_assessment_id=str(head['id']))

        params = {'assessment': str(m2_assessment_id), 'revision': int(revision)}

        proposals = [dict(r) for r in session.execute(
            _PROPOSALS_SQL, params).mappings().all()]
        decisions = {}
        if proposals:
            for row in session.execute(_DECISIONS_SQL, {
                    'ids': [str(p['proposal_id']) for p in proposals]}).mappings():
                decisions[str(row['proposal_id'])] = row['decision']
        admissions = [dict(r) for r in session.execute(
            _ADMISSIONS_SQL, params).mappings().all()]
        questions = [dict(r) for r in session.execute(
            _CANDIDATES_SQL, params).mappings().all()]
        superseded = dict(session.execute(
            _SUPERSEDED_SQL, params).mappings().first() or {})

        objectives: list[dict] = []
        if head['confirmation_id'] is not None:
            from sitewise.services.assessment_progress import VERIFIED_OBJECTIVE_SQL

            rows = session.execute(
                text(_OBJECTIVES_SQL.format(verified=VERIFIED_OBJECTIVE_SQL)),
                {'assessment': str(m2_assessment_id),
                 'confirmation': str(head['confirmation_id']),
                 'revision': int(revision),
                 'digest': head['snapshot_digest'],
                 'actor': str(actor_id)}).mappings().all()
            objectives = [dict(r) for r in rows]
        session.rollback()
    except Exception as exc:  # noqa: BLE001 - a report never fails on this read
        try:
            session.rollback()
        except Exception:  # noqa: BLE001 - the original failure is the useful one
            pass
        return _register(
            STATE_UNAVAILABLE, STATE_UNAVAILABLE,
            'The decision record could not be read while this report was '
            f'composed, so nothing is claimed about it. ({type(exc).__name__})')

    register = _register(
        STATE_NONE, STATE_NONE,
        'No research objective or question decision is recorded at this '
        'confirmed revision.',
        m2_assessment_id=str(head['id']),
        confirmation_id=(str(head['confirmation_id'])
                         if head['confirmation_id'] else None),
        assessment_revision=int(revision),
        objectives=[{
            'id': str(o['id']),
            'exact_text': (o['exact_text'] or '').strip() or None,
            'priority': o['priority'],
            'owner_decision': o['owner_decision'],
            'approval_status': o['approval_status'],
            'objective_contract': o['objective_contract'],
            'objective_provenance': provenance.objective_provenance(o['id']),
            'verified': bool(o['verified']),
            'assessment_revision': int(revision),
        } for o in objectives],
        proposals=[{
            'proposal_id': str(p['proposal_id']),
            'review_state': p['review_state'],
            'validation_status': p['validation_status'],
            'recommendation_status': p['recommendation_status'],
            'research_objective': (p['research_objective'] or '').strip() or None,
            'problem': (p['problem'] or '').strip() or None,
            'execution_mode': p['execution_mode'],
            'owner_decision': decisions.get(str(p['proposal_id'])),
            'assessment_revision': int(p['confirmation_revision']),
        } for p in proposals],
        admissions=[{
            'admission_id': str(a['admission_id']),
            'objective_id': a['objective_id'],
            'proposal_id': str(a['proposal_id']) if a['proposal_id'] else None,
            'decision': a['decision'],
            'policy_classification': a['policy_classification'],
            'policy_disposition': a['policy_disposition'],
            'assessment_revision': int(a['confirmation_revision']),
        } for a in admissions],
        questions=[{
            'candidate_id': str(q['candidate_id']),
            'objective_id': q['objective_id'],
            'objective_kind': q['objective_kind'],
            'candidate_state': q['candidate_state'],
            'structural_status': q['structural_status'],
            'semantic_status': q['semantic_status'],
            'provenance_status': q['provenance_status'],
            'review_decision': q['review_decision'],
            'review_recorded_at': (q['review_recorded_at'].isoformat()
                                   if q['review_recorded_at'] else None),
            'assessment_revision': int(q['assessment_revision']),
        } for q in questions],
        superseded={k: int(v or 0) for k, v in superseded.items()},
    )
    register['counts'] = _counts(register)

    current = sum(register['counts'][k] for k in
                  ('objectives', 'proposals', 'admissions', 'questions'))
    if current:
        register.update(
            state=STATE_PRESENT, reason_code=STATE_PRESENT,
            detail='The research objective and the question decisions recorded '
                   'at this confirmed revision. These are design decisions, not '
                   'findings.')
        return register

    historical = sum(register['superseded'].values())
    if historical:
        register.update(
            state=STATE_SUPERSEDED, reason_code=STATE_SUPERSEDED,
            detail=f'No decision is recorded at this confirmed revision '
                   f'(revision {int(revision)}). {historical} decision '
                   f'record(s) exist at earlier revisions; they describe a '
                   f'previous version of the business declaration and are not '
                   f'decisions for this report.')
    return register


__all__ = ['CONTRACT_VERSION', 'STATES', 'STATE_PRESENT', 'STATE_SUPERSEDED',
           'STATE_NONE', 'STATE_NO_LINK', 'STATE_UNAVAILABLE',
           'STATE_REVISION_UNRESOLVED', 'load_decision_register']
