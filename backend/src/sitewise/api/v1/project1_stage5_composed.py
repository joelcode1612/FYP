"""Stage 5 composed-questionnaire retrieval.

What this route answers
-----------------------
*What is the actual questionnaire for this assessment, right now?* It returns the
13 governed core questions plus every additional question that is both approved
and eligible, with the real option sets, the objective bindings, the owner's own
intended option as entrepreneur-only metadata, and an explicit statement of what
is still unresolved and why nothing is publishable.

What it deliberately does not do
--------------------------------
* **No second approval mechanism.** Stage 5 displays what Stage 4 decided. An
  additional question enters this document only because it already carries an
  ``APPROVE_FOR_REVIEW`` decision, a ``VALIDATED`` candidate state and passing
  structural/semantic/provenance checks. This route has no approve or reject
  verb, and the fixed core has no per-question control anywhere.
* **No authority.** ``fielding_authorized``, ``publication_authorized`` and
  ``scientifically_accepted`` are false on the document and on every item.
  Publication and customer fielding stay disabled.
* **No respondent leakage.** Owner-intended options are marked
  ``ENTREPRENEUR_ONLY_METADATA``. They are never a respondent answer, never
  preselected in a customer questionnaire, and never read by an EE-01
  measurement. Customer-facing questionnaire routes do not read the review table
  this route reads.

Why it is not a duplicate of the existing preview endpoints
-----------------------------------------------------------
Two ``questionnaire-preview`` endpoints already exist and both are Stage 5
surfaces, but neither can answer this question:

* ``GET /assessments/{id}/questionnaire-preview`` is a hard-coded HOLD;
* ``GET /m2/assessments/{id}/questionnaire-preview`` returns
  ``NO_ADMITTED_OBJECTIVE`` before it returns any item, and never includes the
  fixed core.

Neither composes the governed core with approved additional questions, so this
route is additive. It reuses the same composition service as the Stage 4 preview,
which is what keeps the two stages from describing different questionnaires.
"""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import text

from sitewise.api.v1.m2_route import M2SourceRoute
from sitewise.cq_successor.preview_catalogue import (
    PreviewCatalogueError,
    PreviewQuestionCatalogue,
    build_slot_values,
)
from sitewise.db.m2_session import m2_session_for
from sitewise.dependencies import AuthenticatedUser, require_entrepreneur
from sitewise.project1.contracts import no_authority
from sitewise.project1 import questionnaire_readiness
from sitewise.services import confirmed_question_pool
from sitewise.services import questionnaire_composition as composition

router = APIRouter(route_class=M2SourceRoute)

Owner = Annotated[AuthenticatedUser, Depends(require_entrepreneur)]

#: The admission decision the schema actually permits. The count itself now
#: lives in the composition service (``count_authorised_objectives``) because the
#: progress evaluator needs it too (CP-INT-03). One copy, so the composed
#: document and the stage verdict cannot disagree about how many objectives are
#: authorised.
ADMITTED_DECISION = composition.ADMITTED_DECISION

def _refused(code: str, status: int = 409) -> HTTPException:
    return HTTPException(status_code=status, detail={'code': code})


def _dynamic_readiness(composed: dict, *, assessment_id: UUID, revision: int,
                       actor_id: UUID, confirmation_id: UUID) -> dict:
    """Attach the authoritative seven-requirement verdict to the document.

    ``questionnaire_readiness.derive`` judges a fixed-core Q01-Q13 document: its
    QR-01 asks for a populated governed core and its QR-03 asks each additional
    question to carry a legacy authorising objective. A dynamic instrument has
    neither, so running it here reported every admitted v7 question as
    unauthorised -- a false verdict, not a stricter one.

    The replacement is not a second readiness engine. It is the *same* verdict the
    publication route returns (``publication_readiness_v2``), so the Stage 5 panel
    and the Publish button can never disagree about whether the document may be
    written. ``ready`` is that verdict's ``eligible``; the flat ``blockers`` and
    ``reasons`` keys are kept because existing consumers read them, and each
    blocker now names the requirement it belongs to.
    """
    from sitewise.services import publication_readiness_v2 as readiness

    verdict = readiness.verify(actor_id=actor_id, assessment_id=assessment_id,
                               revision=revision, confirmation_id=confirmation_id)
    composed['publication_readiness'] = {
        'ready': verdict['eligible'],
        'fielding_authorized': False,
        'blockers': verdict['blockers'],
        'reasons': [row['id'] for row in verdict['requirements']
                    if row['status'] != readiness.SATISFIED],
        'basis': 'PUBLICATION_REQUIREMENTS_V2',
        'contract_version': verdict['contract_version'],
        'verdict': verdict['verdict'],
        'satisfied_count': verdict['satisfied_count'],
        'total': verdict['total'],
        'requirements': verdict['requirements'],
        'verification': verdict['verification'],
        'detail': (
            'Readiness is the seven PUB-V2 requirements, verified from the confirmed '
            'pool, the compiled execution design, the release manifest and the '
            'publication service. Publication and fielding remain separate owner '
            'decisions, so fielding_authorized stays false here.'
        ),
    }
    return composed


def _canonical_objective_id(value) -> str:
    """Mirror the client's canonical spelling without redefining identity."""
    text = str(value or '').strip()
    if len(text) == 2 and text[0] == 'O' and text[1] in '123456':
        return f'O0{text[1]}'
    return text


def _objective_authority(resolution: dict, coverage: dict) -> dict:
    """Additive, authoritative objective view for both composition branches.

    The dynamic branch used to return before the legacy branch attached
    ``objective_resolution`` and ``objective_coverage``. That made the same
    route answer two different contracts depending on whether the instrument
    was fixed-core or confirmed-pool. This helper reuses the *existing* resolver
    and coverage authority; it does not classify objectives independently.

    ``objective_scope`` is a diagnostic projection of that same authority. Its
    ``status`` distinguishes a verified empty additional set from a read that
    did not yield an authoritative resolution, so a failed read cannot be
    presented as "zero approved additional objectives".
    """
    rows = list(resolution.get('objectives') or ())
    fixed_ids = [
        _canonical_objective_id(row.get('objective_id'))
        for row in rows
        if row.get('kind') == 'FIXED' and row.get('in_scope') is True
    ]
    additional_ids = [
        _canonical_objective_id(row.get('qg_identity') or row.get('objective_id'))
        for row in rows
        if (row.get('kind') == 'ADDITIONAL'
            and row.get('in_scope') is True
            and row.get('applicable') is True
            and row.get('decision') == 'APPROVED')
    ]
    known = set(fixed_ids) | set(additional_ids)
    verified = bool(resolution.get('contract_version')) and bool(rows)
    return {
        'objective_resolution': {
            'contract_version': resolution.get('contract_version'),
            'counts': resolution.get('counts'),
            'objectives': [
                {k: row.get(k) for k in
                 ('objective_id', 'kind', 'topic_code', 'disposition',
                  'evidence_requirement', 'applicable', 'measurement_ready')}
                for row in rows
            ],
        },
        'objective_coverage': {
            'contract_version': coverage.get('contract_version'),
            'complete': coverage.get('complete'),
            'counts': coverage.get('counts'),
            'blockers': coverage.get('blockers'),
        },
        'objective_scope': {
            'contract_version': 'stage5-objective-scope/1',
            'status': 'VERIFIED' if verified else 'UNAVAILABLE',
            'permanent_objective_ids': fixed_ids,
            'approved_additional_objective_ids': additional_ids,
            'counts': {
                'permanent': len(fixed_ids),
                'approved_additional': len(additional_ids),
            },
        },
    }


@router.get('/assessments/{assessment_id}/stage5/composed-questionnaire')
def composed_questionnaire(
        assessment_id: UUID,
        expected_revision: Annotated[int, Query(ge=0)],
        confirmation_id: UUID,
        user: Owner,
        response: Response) -> dict:
    """The composed questionnaire for one assessment at one revision.

    Read-only: writes nothing, calls no model, grants no authority.
    """
    response.headers['Cache-Control'] = 'no-store'

    with m2_session_for(user.user_id) as session:
        row = session.execute(
            text("""
                SELECT id, owner_user_id, revision, confirmed_revision
                  FROM public.m2_assessments
                 WHERE id = :assessment_id
            """),
            {'assessment_id': str(assessment_id)},
        ).mappings().first()

        # RLS already filters to the caller; this is the explicit second check so
        # a policy change cannot silently widen the read.
        if row is None or str(row['owner_user_id']) != str(user.user_id):
            raise _refused('COMPOSITION_ASSESSMENT_NOT_FOUND', 404)
        if row['revision'] != expected_revision:
            raise _refused('COMPOSITION_REVISION_STALE')
        if row['confirmed_revision'] != expected_revision:
            raise _refused('COMPOSITION_CONFIRMATION_REQUIRED')

        confirmation = session.execute(
            text("""
                SELECT id, assessment_revision
                  FROM public.m2_confirmation_snapshots
                 WHERE id = :confirmation_id
                   AND assessment_id = :assessment_id
            """),
            {'confirmation_id': str(confirmation_id),
             'assessment_id': str(assessment_id)},
        ).mappings().first()
        if confirmation is None:
            raise _refused('COMPOSITION_CONFIRMATION_NOT_FOUND', 404)
        if confirmation['assessment_revision'] != expected_revision:
            raise _refused('COMPOSITION_CONFIRMATION_STALE')

        declarations = composition.load_declarations(
            session,
            assessment_id=assessment_id,
            revision=expected_revision,
            confirmation_id=confirmation_id,
        )
        context = declarations['context']

        admitted_count = composition.count_authorised_objectives(
            session,
            assessment_id=assessment_id,
            confirmation_id=confirmation_id,
            revision=expected_revision,
            decision=ADMITTED_DECISION,
        )

        # One confirmed-question projection feeds composition and coverage in
        # this same transaction. It is the same service Stage 4 uses, so an
        # approved-but-unselected or OTHER_EVIDENCE candidate cannot appear in
        # one view while being absent from the other.
        from sitewise.services import question_coverage

        pool = confirmed_question_pool.build(
            session=session, actor_id=user.user_id, assessment_id=assessment_id,
            revision=expected_revision, confirmation_id=confirmation_id)
        resolution = pool['resolution']
        objective_coverage = question_coverage.derive(
            resolution, pool['questions'], fixed_items=pool['fixed_items'])

    values = build_slot_values(
        study_area=declarations['study_area'],
        concept_version=declarations['concept_version'],
        priced_offer=declarations['priced_offer'],
    )

    if pool['questions'] and all(q.get('v7_question') for q in pool['questions']):
        composed = composition.compose_confirmed_dynamic(
            pool, revision=expected_revision, confirmation_id=confirmation_id)
        # CP-S5-06: the dynamic branch must carry the same authoritative
        # objective view as the legacy branch. It is additive and uses the
        # resolver/coverage values already derived above.
        composed.update(_objective_authority(resolution, objective_coverage))
        return _dynamic_readiness(
            composed,
            assessment_id=assessment_id, revision=expected_revision,
            actor_id=user.user_id, confirmation_id=confirmation_id)
    try:
        populated = PreviewQuestionCatalogue.load().populate(values)
    except PreviewCatalogueError as exc:
        raise _refused(str(exc), 503) from None

    composed = composition.compose(
        populated=populated,
        candidates=pool['questions'],
        assessment_id=str(assessment_id),
        confirmation_id=str(confirmation_id),
        revision=expected_revision,
        declarations={
            'slot_values': values,
            # The raw declarations travel with the composition so an unresolved
            # slot can say *why* it is empty (undecided / unregistered reference
            # / absent) instead of blaming a declaration that exists.
            'study_area': declarations['study_area'],
            'priced_offer': declarations['priced_offer'],
            'context_available': context is not None,
            'context_id': str(context['context_id']) if context is not None else None,
            'context_packet_hash': context['packet_hash'] if context is not None else None,
        },
        admitted_objective_count=admitted_count,
    )

    # Composition validity and publication authority are different questions.
    # A composition can reach zero blocking requirements, which previously left
    # ``ready: False`` with an empty ``blockers`` list and no stated reason -- a
    # verdict that could not be audited. The four requirements are now *derived*
    # from this document by ``questionnaire_readiness``, so the panel can say
    # which condition is outstanding instead of asserting a verdict. The
    # authority flags stay false and are reported beside the requirements.
    #
    # CP-TEMP-03: while the interim testing policy is active *and* its separate
    # test-publication switch is on, a TEST ONLY release is authorized here. The
    # flag is not a constant any more and not a UI toggle: it comes from one
    # policy module, and the publisher stamps the release TEST ONLY. Scientific
    # acceptance and unrestricted fielding stay false either way.
    from sitewise.services import interim_testing_policy as interim

    test_release = interim.test_publication_allowed()
    readiness_report = questionnaire_readiness.derive(
        composed=composed,
        admitted_objective_count=admitted_count,
        publication_authorized=test_release,
    )
    composition_blockers = readiness_report['composition_blockers']
    counts = composed['counts']
    readiness_reasons = []
    if composition_blockers:
        readiness_reasons.append('COMPOSITION_BLOCKERS_UNRESOLVED')
    if counts['approved_fixed_core'] < counts['fixed_core']:
        readiness_reasons.append('FIXED_CORE_NOT_APPROVED')
    if not test_release:
        readiness_reasons.append(questionnaire_readiness.RELEASE_AUTHORIZATION_ABSENT)

    composed.update({
        'admitted_objective_count': admitted_count,
        # CP-INT-01 / CP-S5-06: the resolver's own view and coverage, now
        # attached by one helper so the dynamic and legacy branches cannot
        # disagree about the response contract.
        **_objective_authority(resolution, objective_coverage),
        # Per-requirement readiness: status, the predicate it was judged on, what
        # is missing, and what the owner can do. This is the answer to "why is
        # this not ready" that a single boolean could not give.
        'questionnaire_readiness': readiness_report,
        # Publication is a separate decision from composition validity. This
        # states the blockers rather than implying readiness. Derived from the
        # same requirements as above, never from constants.
        'publication_readiness': {
            'ready': readiness_report['ready_for_publication'],
            'blockers': composition_blockers,
            'reasons': readiness_reasons,
            'approved_fixed_core': counts['approved_fixed_core'],
            'fixed_core': counts['fixed_core'],
            # CP-TEMP-03: a test release is authorized by the interim policy and
            # is labelled as such everywhere it is reported. `test_only` is
            # derived from the policy, never from a client flag.
            'test_only': test_release,
            'test_release_marker': interim.TEST_RELEASE_MARKER if test_release else None,
            'detail': (
                'Composition and publication are different decisions. '
                + ('This document may be published as a TEST ONLY instrument: it '
                   'is not scientifically accepted and not authorised for '
                   'unrestricted fielding.'
                   if test_release else
                   'Nothing in this document is scientifically accepted or '
                   'authorised for fielding, so it cannot be published.')
                + ' questionnaire_readiness names the requirement each blocker '
                  'belongs to.'
            ),
        },
        **no_authority(),
    })
    return composed


@router.get('/assessments/{assessment_id}/confirmed-question-pool')
def confirmed_pool(assessment_id: UUID, expected_revision: Annotated[int, Query(ge=0)],
                   confirmation_id: UUID, user: Owner, response: Response):
    response.headers['Cache-Control'] = 'no-store'
    with m2_session_for(user.user_id) as session:
        a = session.execute(text('SELECT owner_user_id,revision,confirmed_revision FROM public.m2_assessments WHERE id=:a'),
                            {'a':str(assessment_id)}).mappings().first()
        if not a or str(a['owner_user_id']) != str(user.user_id):
            raise _refused('POOL_ASSESSMENT_NOT_FOUND',404)
        if a['revision'] != expected_revision or a['confirmed_revision'] != expected_revision:
            raise _refused('POOL_REVISION_STALE')
        c = session.execute(text('SELECT id FROM public.m2_confirmation_snapshots WHERE id=:c AND assessment_id=:a AND assessment_revision=:r'),
                            {'a':str(assessment_id),'c':str(confirmation_id),'r':expected_revision}).first()
        if not c: raise _refused('POOL_CONFIRMATION_STALE')
        from sitewise.project1.contracts import WorkflowHeld
        try:
            return confirmed_question_pool.build(session=session,actor_id=user.user_id,
                assessment_id=assessment_id,revision=expected_revision,confirmation_id=confirmation_id)
        except WorkflowHeld as exc:
            raise _refused(str(exc)) from None
