"""One authoritative accepted-question projection for Stage 4 and AR input.

This service reads existing records only.  It does not approve, reject, publish
or write a selection.  It answers one question: given a confirmed revision,
which questions may be handed to coverage, composition and Adaptive Routing?

A question is accepted only when all of these are true:

* the candidate belongs to the current confirmed revision;
* its persisted review is ``APPROVE_FOR_REVIEW``;
* it is ``VALIDATED`` with affirmative structural/provenance status and a
  valid semantic basis;
* its objective resolves to ``QUESTIONNAIRE`` under the authoritative resolver;
* a live entrepreneur selection names this candidate; and
* it is not a deterministic storage fixture.

QG V7 rows enter only through separate, current owner selection and confirmation
events. Q01-Q13 preview items are never silently promoted.
"""
from __future__ import annotations

import re
from typing import Iterable

from sqlalchemy import text

from sitewise.project1 import objective_identity
from sitewise.services import objective_resolution, questionnaire_composition, question_provenance

CONTRACT = 'sitewise-confirmed-question-pool/1'
APPROVE = 'APPROVE_FOR_REVIEW'
V7_APPROVED = 'APPROVED'
VALIDATED = 'VALIDATED'
FIXTURE_MODES = frozenset({'DETERMINISTIC'})
FIXTURE_MODELS = frozenset({'deterministic-fixture'})

_QCODE = re.compile(r'Q(\d{2})(?:\s*[–-]\s*Q?(\d{2}))?')


def _baseline_objective_map() -> dict[str, tuple[str, ...]]:
    """Invert the catalogue's ``overlap`` hints into Q-code -> objective ids."""
    out: dict[str, set[str]] = {}
    for objective in objective_identity.permanent_definitions().values():
        overlap = str(objective.get('overlap') or '')
        codes: set[str] = set()
        for first, last in _QCODE.findall(overlap):
            start = int(first)
            end = int(last or first)
            for number in range(start, end + 1):
                codes.add(f'Q{number:02}')
        for code in codes:
            out.setdefault(code, set()).add(str(objective['id']))
    return {code: tuple(sorted(ids)) for code, ids in sorted(out.items())}


def baseline_questions() -> list[dict]:
    """Actual governed wording/options with its real, currently negative authority."""
    from sitewise.cq_successor.preview_catalogue import PreviewQuestionCatalogue

    objective_map = _baseline_objective_map()
    rows: list[dict] = []
    for question in PreviewQuestionCatalogue.load().questions():
        # Populate with no values so the report shows the governed wording with
        # its real unresolved placeholders rather than a silently filled copy.
        body = question.populate({}).as_dict()
        question_id = str(body.get('question_id') or '')
        approval_state = str(body.get('approval_state') or 'NOT_APPROVED')
        authority = body.get('authority_to_activate')
        measurement_status = str(body.get('measurement_status') or '')
        authorized = (
            approval_state == 'APPROVED'
            and bool(authority)
            and str(authority).upper() not in ('NONE', 'NONE_GRANTED_BY_THIS_DOCUMENT')
            and measurement_status not in ('BLOCKED_MEASUREMENT',)
        )
        rows.append({
            'question_id': question_id,
            'wording': body.get('populated_stem') or body.get('stem') or body.get('wording'),
            'options': list(body.get('options') or []),
            'codes': list(body.get('codes') or []),
            'construct': body.get('construct'),
            'measurement_status': measurement_status,
            'approval_state': approval_state,
            'authority_to_activate': authority,
            'authorized': authorized,
            'possible_objective_ids': objective_map.get(question_id, ()),
            'coverage_contribution': ('ELIGIBLE_AFTER_AUTHORIZATION'
                                      if objective_map.get(question_id) else 'NO_MAPPED_OBJECTIVE'),
        })
    return rows


def _fixture(candidate: dict) -> bool:
    return (str(candidate.get('execution_mode') or '') in FIXTURE_MODES
            or str(candidate.get('model_requested') or '') in FIXTURE_MODELS)


def exclusion_reasons(*, candidate: dict, record: dict,
                      requirement: str | None, revision: int, packet_hash=None) -> list[str]:
    """Pure acceptance gate; every reason is explicit and machine-readable."""
    reasons: list[str] = []
    applicable, why = question_provenance.applicability(candidate, revision, packet_hash)
    if not applicable:
        reasons.append(why)
    if question_provenance.eligibility(candidate) != 'ELIGIBLE':
        reasons.append('PROVENANCE_NOT_ELIGIBLE')
    if str(candidate.get('candidate_state') or '') != VALIDATED:
        reasons.append('NOT_VALIDATED')
    review = candidate.get('review') or {}
    if str(review.get('decision') or '') != APPROVE:
        reasons.append('NOT_APPROVED')
    if not questionnaire_composition.status_verdicts(candidate)[0]:
        reasons.append('VALIDATION_NOT_PASS')
    raw_objective = str(candidate.get('objective_id') or '')
    try:
        canon = objective_identity.canonical(raw_objective)
    except objective_identity.ObjectiveIdentityError:
        reasons.append('UNKNOWN_OBJECTIVE_IDENTITY')
    if requirement != objective_resolution.QUESTIONNAIRE:
        reasons.append('OBJECTIVE_NOT_QUESTIONNAIRE_ELIGIBLE')
    if record.get('selection_confirmed') is not True:
        reasons.append('NO_CONFIRMED_SELECTION')
    if _fixture(candidate):
        reasons.append('DETERMINISTIC_FIXTURE')
    return reasons


def build(*, session, actor_id, assessment_id, revision,
          confirmation_id=None, candidates: Iterable[dict] | None = None) -> dict:
    """Return the accepted pool and a full exclusion ledger. Read-only."""
    from sitewise.project1.qg_candidate_read import list_candidates_in_session
    from sitewise.services import objective_resolution

    session.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                    {'actor': str(actor_id)})
    raw = session.connection().connection.cursor()
    records = objective_resolution.collect(
        raw, assessment_id=assessment_id, actor_id=actor_id)
    resolution = objective_resolution.resolve_from_records(records)
    source_rows = (
        list(candidates) if candidates is not None
        else list_candidates_in_session(
            session, actor_id=actor_id, assessment_id=assessment_id)['candidates']
    )

    context = questionnaire_composition.resolve_current_context(
        session, assessment_id=assessment_id, confirmation_id=confirmation_id, revision=revision) if confirmation_id else None
    packet_hash = (context or {}).get('packet_hash')
    resolution['context_packet_hash'] = packet_hash

    by_id = {str(row['candidate_id']): row for row in records.get('candidates') or ()}
    requirement = {
        str(obj.get('qg_identity')): str(obj.get('evidence_requirement'))
        for obj in resolution.get('objectives') or ()
    }
    accepted: list[dict] = []
    excluded: list[dict] = []

    for candidate in source_rows:
        cid = str(candidate.get('candidate_id') or '')
        record = by_id.get(cid) or {}
        # A prior selection remains evidence only if applicability below proves
        # the declaration unchanged; an absent current objective still blocks.
        if candidate.get('selection_confirmed') is True:
            record = {**record, 'selection_confirmed': True}
        raw_objective = str(candidate.get('objective_id') or '')
        try:
            canon = objective_identity.canonical(raw_objective)
        except objective_identity.ObjectiveIdentityError:
            canon = raw_objective
        reasons = exclusion_reasons(
            candidate=candidate, record=record,
            requirement=requirement.get(canon), revision=revision, packet_hash=packet_hash)
        if reasons:
            excluded.append({
                'candidate_id': cid, 'objective_id': canon,
                'candidate_state': candidate.get('candidate_state'),
                'review_decision': (candidate.get('review') or {}).get('decision'),
                'reasons': reasons,
            })
            continue
        accepted.append({
            **candidate,
            'objective_id': canon,
            'canonical_objective_id': canon,
            'legacy_objective_id': objective_identity.legacy(canon),
            'selection_confirmed': True,
            'accepted_for_questionnaire': True,
        })

    from sitewise.services import v7_question_selection as v7
    source, binding = v7.current(session.get_bind(), actor_id=actor_id, assessment_id=assessment_id)
    if int(binding['revision']) != int(revision) or (confirmation_id and str(binding['confirmation_id']) != str(confirmation_id)):
        from sitewise.project1.contracts import WorkflowHeld
        raise WorkflowHeld('CONFIRMED_POOL_CONTEXT_STALE')
    v7_events = v7.events(session, assessment_id)
    v7_excluded = []
    for row in v7.rows(session, actor_id=actor_id, assessment_id=assessment_id):
        item = v7.project(row, v7_events.get(str(row['question_row_id'])), source, binding, session, requirement.get(row['objective_id']))
        reasons = list(item['selection_blockers'])
        if not item['selection_confirmed']:
            reasons.append('NO_CONFIRMED_SELECTION')
        if reasons:
            v7_excluded.append({'question_id': item['candidate_id'],
                                'objective_id': item['objective_id'], 'reasons': reasons})
        else:
            accepted.append({**item, 'accepted_for_questionnaire': True})

    baseline = baseline_questions()
    fixed_items = [
        {
            'item_id': row['question_id'], 'objective_id': oid,
            'approved': row['authorized'], 'measurement_status': row['measurement_status'],
            'measurement_blocked': row['measurement_status'] == 'BLOCKED_MEASUREMENT',
        }
        for row in baseline for oid in row['possible_objective_ids']
        if row['authorized']
    ]
    return {
        'contract': CONTRACT,
        'assessment_id': str(assessment_id),
        'confirmation_id': str(confirmation_id) if confirmation_id else None,
        'assessment_revision': int(revision),
        'resolution': resolution,
        'questions': accepted,
        'context_packet_hash': packet_hash,
        'v7_selection_schema_adopted': v7.adopted(session),
        'excluded': excluded,
        'v7_excluded': v7_excluded,
        'baseline_questions': baseline,
        'fixed_items': fixed_items,
    }


__all__ = ['CONTRACT', 'baseline_questions', 'build', 'exclusion_reasons']
