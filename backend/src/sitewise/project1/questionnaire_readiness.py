"""Questionnaire readiness — four requirements, each with a stated predicate.

Why this module exists
----------------------
The composed-questionnaire route used to answer "is this ready?" with a
hardcoded ``ready: False`` and an unconditionally appended
``RELEASE_AUTHORIZATION_ABSENT``. That verdict was always *correct* — nothing in
this build is authorised for fielding — but it was not *derived*, so it could not
tell the owner which requirement was outstanding or what to do about it. The
owner's finding was precise: the completion criteria were unclear.

Every requirement below is computed from the same composed document the preview
shows, so the readiness panel and the questionnaire cannot describe different
states. Nothing here grants authority; the authority flags stay false and are
reported beside the requirements rather than inside them.

The four requirements
---------------------
QR-01 Fixed questionnaire available
    The 13 governed core questions exist and every **required** population slot
    is resolved. A question whose stem still has an undeclared slot cannot be
    fielded, so this is ``BLOCKED`` with the slot names, not merely "incomplete".

QR-02 Required entrepreneur reviews completed
    Every item that is *included* carries the owner's approval. Additional
    questions enter the document only when approved, so this is satisfied by
    construction for Section B; what can still be outstanding is a blocking
    review requirement reported by composition.

    The governed core is reported **separately** and deliberately not counted
    here. It carries ``approval_state = NOT_APPROVED`` on all 13 questions and
    the document declares ``review_controls: NONE``, so there is no control that
    could ever approve it. Counting it would make this requirement permanently
    unsatisfiable and would hide the real defect behind a status the owner
    cannot act on. It is surfaced as a governance contradiction instead.

QR-03 Scientific admission requirements satisfied
    Judged **per included additional question**, not on a count. Every question
    that is actually *in* Section B must carry its own authorising objective:
    a manual admission (``objective_admission_id``), an owner-approved Stage 3
    proposal (contract 2.1 identity ``proposal:<uuid>``), or one of the six
    permanently registered fixed objectives. Questions that were excluded are
    not included and cannot satisfy or break this requirement.

    This replaced an aggregate ``admitted_objective_count > 0``. That predicate
    answered a question about a *number* while the requirement is about each
    question a respondent will actually be asked, and it produced two defects:

    * a fixed-only questionnaire (Path A) reported
      ``AWAITING_SCIENTIFIC_ADMISSION`` whenever candidates had been
      *excluded* — so declining a generated question made the 13-question core
      unpublishable, turning an optional section into a universal prerequisite;
    * one admitted objective satisfied the requirement for a *second* included
      question whose own objective was never authorised.

    When nothing is included there is nothing to admit, so the requirement is
    ``NOT_APPLICABLE``: Path A needs no admission record and no objective
    authority, whatever the count happens to be.

QR-04 Publication prerequisites satisfied
    Release authority exists. It does not in this build, so this is ``BLOCKED``
    with ``RELEASE_AUTHORIZATION_ABSENT``. It is never reported as satisfied
    merely because the other three are.

What "optional" means here
--------------------------
A rejected objective, an excluded candidate, or an empty Section B must never
block readiness. Composition already reports those as ``blocking: False``; this
module filters on that flag rather than on the presence of a requirement, and
asserts the result in ``optional_objectives_blocking`` so a regression that
promotes an optional reason to a blocker is visible.
"""
from __future__ import annotations

from typing import Mapping

CONTRACT = 'questionnaire-readiness/1'

#: The six states the owner asked to be distinguished. A requirement is in
#: exactly one of them, and the state is what the panel renders.
AVAILABLE = 'AVAILABLE'
COMPLETED = 'COMPLETED'
SATISFIED = 'SATISFIED'
AWAITING_ENTREPRENEUR_REVIEW = 'AWAITING_ENTREPRENEUR_REVIEW'
AWAITING_SCIENTIFIC_ADMISSION = 'AWAITING_SCIENTIFIC_ADMISSION'
BLOCKED = 'BLOCKED'
NOT_APPLICABLE = 'NOT_APPLICABLE'

QR_FIXED = 'QR-01'
QR_REVIEWS = 'QR-02'
QR_ADMISSION = 'QR-03'
QR_PUBLICATION = 'QR-04'

#: Reasons composition emits that describe an optional section. They are never
#: blockers, and this list is the second line of defence: if one of them ever
#: arrives with ``blocking: True`` the document is inconsistent and this module
#: refuses to call the questionnaire ready.
OPTIONAL_REASONS = frozenset({
    'NO_ELIGIBLE_ADDITIONAL_QUESTION',
    'NO_ADMITTED_OBJECTIVE',
})

RELEASE_AUTHORIZATION_ABSENT = 'RELEASE_AUTHORIZATION_ABSENT'

#: The composed document's Section B key. Repeated rather than imported so this
#: module keeps one dependency direction (``project1`` does not import
#: ``services``); ``test_the_section_key_matches_the_composer`` pins the
#: equality so the two copies cannot drift apart unnoticed.
SECTION_ADDITIONAL = 'B_ADDITIONAL'

#: The six permanent fixed objectives, per ``P1-OBJECTIVE-REGISTRY-1.0``. A
#: question anchored to one of them needs no admission record: the objective is
#: registered by a constant, not by an authorising transaction.
FIXED_OBJECTIVE_IDS = frozenset({'O1', 'O2', 'O3', 'O4', 'O5', 'O6'})

#: Contract 2.1 names a question generated under an owner-approved Stage 3
#: proposal ``proposal:<uuid>`` in ``objective_id``. That prefix is the only
#: trace of proposal authority on a composed item; the item does not carry the
#: proposal id.
PROPOSAL_IDENTITY_PREFIX = 'proposal:'

#: The three reachable bases for an included additional question's objective.
AUTH_MANUAL_ADMISSION = 'MANUAL_ADMISSION'
AUTH_OWNER_PROPOSAL = 'OWNER_STAGE3_APPROVAL'
AUTH_FIXED_OBJECTIVE = 'FIXED_OBJECTIVE'


def item_authority(item) -> str | None:
    """Which objective authority an *included* additional question carries.

    Returns ``None`` when the question carries none, which is the only case
    QR-03 blocks on. Every branch reads evidence the composed item already
    holds; nothing is inferred from the question's own approval, because a
    composed item pins ``approval_state = NOT_APPROVED`` by design and the
    owner's Stage 4 review is a separate axis from the objective's authority.
    """
    if str(item.get('objective_admission_id') or '').strip():
        return AUTH_MANUAL_ADMISSION
    objective_id = str(item.get('objective_id') or '').strip()
    if objective_id.startswith(PROPOSAL_IDENTITY_PREFIX):
        return AUTH_OWNER_PROPOSAL
    if objective_id in FIXED_OBJECTIVE_IDS:
        return AUTH_FIXED_OBJECTIVE
    return None


def _requirement(code, title, status, *, predicate, missing=None, action=None,
                 blocking=True, evidence=None):
    return {
        'code': code,
        'title': title,
        'status': status,
        'predicate': predicate,
        'missing': list(missing or []),
        'action': action,
        'blocking': bool(blocking),
        'evidence': dict(evidence or {}),
    }


def derive(*, composed: Mapping, admitted_objective_count: int,
           publication_authorized: bool = False) -> dict:
    """Derive the four requirements from one composed document.

    Read-only. ``composed`` is the dict ``questionnaire_composition.compose``
    returns, so every number here is the number the preview shows.
    """
    counts = composed.get('counts') or {}
    requirements = list(composed.get('unresolved_requirements') or [])
    population_status = composed.get('population_status')

    fixed_core = int(counts.get('fixed_core') or 0)
    approved_fixed = int(counts.get('approved_fixed_core') or 0)
    additional = int(counts.get('additional') or 0)
    excluded_count = int(counts.get('excluded_candidates') or 0)

    blocking = [r for r in requirements if r.get('blocking')]
    blocking_codes = [r.get('code') for r in blocking]

    # An optional reason must never be a blocker. If it is, composition and this
    # module disagree and the safe answer is "not ready", with the disagreement
    # named rather than resolved silently.
    promoted = [r for r in blocking if r.get('code') in OPTIONAL_REASONS]

    # ---- QR-01 fixed questionnaire available ------------------------------
    unresolved_slots = [
        {
            'item_id': r.get('item_id'),
            'slot': r.get('slot'),
            'source': r.get('source'),
        }
        for r in blocking if r.get('code') == 'FIXED_CORE_SLOT_UNRESOLVED'
    ]
    if fixed_core == 0:
        qr1 = _requirement(
            QR_FIXED, 'Fixed questionnaire available', BLOCKED,
            predicate='at least one governed core question exists',
            missing=['no governed core question is populated'],
            action='The governed core could not be loaded. This is a server '
                   'fault, not an owner action.',
            evidence={'fixed_core': 0},
        )
    elif unresolved_slots:
        sources = sorted({s['source'] for s in unresolved_slots if s['source']})
        qr1 = _requirement(
            QR_FIXED, 'Fixed questionnaire available', BLOCKED,
            predicate='every required population slot is declared',
            missing=[f'{len(unresolved_slots)} required slot(s) unresolved: '
                     + ', '.join(sources or ['unnamed'])],
            action='Declare the missing value(s) in the assessment '
                   'declarations — ' + ', '.join(sources or ['the named slots'])
                   + ' — then confirm the assessment again.',
            evidence={'fixed_core': fixed_core,
                      'population_status': population_status,
                      'unresolved_slots': unresolved_slots},
        )
    else:
        qr1 = _requirement(
            QR_FIXED, 'Fixed questionnaire available', AVAILABLE,
            predicate='every required population slot is declared',
            blocking=False,
            evidence={'fixed_core': fixed_core,
                      'population_status': population_status},
        )

    # ---- QR-02 required entrepreneur reviews completed ---------------------
    # Section B is approved by construction; the only thing that can be
    # outstanding is a *blocking* review requirement. The governed core's
    # approval state is reported as a separate contradiction, never folded in.
    blocking_reviews = [
        r for r in blocking
        if r.get('code') in ('CANDIDATE_NOT_APPROVED', 'ITEM_NOT_APPROVED')
    ]
    if blocking_reviews:
        qr2 = _requirement(
            QR_REVIEWS, 'Required entrepreneur reviews completed',
            AWAITING_ENTREPRENEUR_REVIEW,
            predicate='every included item carries the owner approval',
            missing=[r.get('detail') or r.get('code') for r in blocking_reviews],
            action='Approve or reject the named question(s) at Stage 4.',
            evidence={'approved_fixed_core': approved_fixed,
                      'fixed_core': fixed_core,
                      'additional': additional},
        )
    else:
        qr2 = _requirement(
            QR_REVIEWS, 'Required entrepreneur reviews completed', COMPLETED,
            predicate='every included item carries the owner approval',
            blocking=False,
            evidence={'approved_fixed_core': approved_fixed,
                      'fixed_core': fixed_core,
                      'additional': additional,
                      'note': (
                          'Section B items enter only when approved. The '
                          'governed core reports NOT_APPROVED and offers no '
                          'review control; that is reported as a governance '
                          'contradiction, not as an outstanding review.'
                      )},
        )

    # ---- QR-03 scientific admission ---------------------------------------
    # Verified question by question over what is *included*. ``excluded_count``
    # deliberately appears nowhere in the predicate: an excluded candidate is
    # not in the document and must not be able to move this requirement.
    included = [
        item for item in (composed.get('items') or ())
        if item.get('section') == SECTION_ADDITIONAL
    ]
    admission_evidence = {
        'included_additional': len(included),
        'excluded_candidates': excluded_count,
        'admitted_objective_count': int(admitted_objective_count or 0),
    }

    if additional and not included:
        # ``counts.additional`` says Section B has items and the document does
        # not enumerate them. Per-question eligibility cannot be established
        # from a count, and a predicate that cannot be checked is not satisfied.
        qr3 = _requirement(
            QR_ADMISSION, 'Scientific admission requirements satisfied', BLOCKED,
            predicate='every included additional question is authorised '
                      'individually',
            missing=[f'{additional} additional question(s) are counted but not '
                     'enumerated, so each one\'s authorisation cannot be '
                     'verified'],
            action='Compose through '
                   'services.questionnaire_composition.compose so Section B '
                   'items carry their objective identity.',
            evidence=dict(admission_evidence, enumerated=0),
        )
    elif not included:
        qr3 = _requirement(
            QR_ADMISSION, 'Scientific admission requirements satisfied',
            NOT_APPLICABLE,
            predicate='an authorising objective is required only for an '
                      'additional question that is actually included',
            blocking=False,
            evidence=dict(admission_evidence, note=(
                'No additional question is included, so the composed '
                'questionnaire is the fixed core on its own (Path A). Path A '
                'needs no admission record and no objective authority, and the '
                'number of objectives authorised elsewhere, or of candidates '
                'excluded, does not change that.')),
        )
    else:
        unauthorised = [
            {'item_id': item.get('item_id'),
             'objective_id': item.get('objective_id')}
            for item in included if item_authority(item) is None
        ]
        bases: dict[str, int] = {}
        for item in included:
            basis = item_authority(item)
            if basis:
                bases[basis] = bases.get(basis, 0) + 1
        if unauthorised:
            qr3 = _requirement(
                QR_ADMISSION, 'Scientific admission requirements satisfied',
                AWAITING_SCIENTIFIC_ADMISSION,
                predicate='every included additional question is authorised '
                          'individually',
                missing=[
                    f'{len(unauthorised)} of {len(included)} included '
                    'additional question(s) carry no authorising objective: '
                    + ', '.join(str(u['item_id']) for u in unauthorised)
                ],
                action='Authorise the objective these questions belong to — '
                       'approve it at Stage 3, or record an admission — or '
                       'exclude the questions, then compose again.',
                evidence=dict(admission_evidence, authorised=bases,
                              unauthorised=unauthorised),
            )
        else:
            qr3 = _requirement(
                QR_ADMISSION, 'Scientific admission requirements satisfied',
                SATISFIED,
                predicate='every included additional question is authorised '
                          'individually',
                blocking=False,
                evidence=dict(admission_evidence, authorised=bases),
            )

    # ---- QR-04 publication prerequisites ----------------------------------
    publication_missing = []
    if blocking_codes:
        publication_missing.append(
            'unresolved composition blockers: ' + ', '.join(blocking_codes))
    if not publication_authorized:
        publication_missing.append(
            'release authorization is absent — nothing in this build is '
            'authorised for fielding')
    if publication_authorized and not blocking_codes:
        # Reachable only in a fixture that grants authority. The requirement is
        # derived, not asserted, so this branch exists to prove that: a status
        # that cannot flip is a constant wearing a status's clothes.
        qr4 = _requirement(
            QR_PUBLICATION, 'Publication prerequisites satisfied', SATISFIED,
            predicate='release authority exists and no composition blocker '
                      'remains',
            blocking=False,
            evidence={'publication_authorized': True,
                      'composition_blockers': []},
        )
    else:
        qr4 = _requirement(
            QR_PUBLICATION, 'Publication prerequisites satisfied', BLOCKED,
            predicate='release authority exists and no composition blocker '
                      'remains',
            missing=publication_missing,
            action='Publication is a governance decision outside this screen. '
                   'No control here can grant it.',
            evidence={'publication_authorized': bool(publication_authorized),
                      'composition_blockers': blocking_codes},
        )

    requirements_out = [qr1, qr2, qr3, qr4]

    # Questionnaire *availability* and publication *authority* are separate
    # questions. A preview is possible as soon as the core is populated; that
    # says nothing about whether it may be published.
    questionnaire_available = qr1['status'] in (AVAILABLE,)
    ready_for_publication = (
        publication_authorized
        and all(r['status'] in (AVAILABLE, COMPLETED, SATISFIED, NOT_APPLICABLE)
                for r in requirements_out)
        and not promoted
    )

    return {
        'contract': CONTRACT,
        'requirements': requirements_out,
        'questionnaire_available': questionnaire_available,
        'ready_for_publication': bool(ready_for_publication),
        # Stated explicitly so a test can pin it: an optional section, a
        # rejected objective or an excluded candidate never blocks readiness.
        'optional_objectives_blocking': bool(promoted),
        'composition_blockers': blocking_codes,
        'authority': {
            'publication_authorized': bool(publication_authorized),
            'fielding_authorized': False,
            'scientifically_accepted': False,
            'customer_fielding_enabled': False,
        },
        'contradictions': [
            {
                'code': 'GOVERNED_CORE_CANNOT_BE_APPROVED',
                'detail': (
                    'All 13 governed core questions report '
                    'approval_state=NOT_APPROVED and the document declares '
                    'review_controls=NONE, so composition reason '
                    'FIXED_CORE_NOT_APPROVED can never be cleared by any action '
                    'available to the owner. Either the predicate or the control '
                    'must change; this module does not choose which.'
                ),
            },
        ] if approved_fixed < fixed_core else [],
    }


__all__ = [
    'AUTH_FIXED_OBJECTIVE', 'AUTH_MANUAL_ADMISSION', 'AUTH_OWNER_PROPOSAL',
    'AVAILABLE', 'AWAITING_ENTREPRENEUR_REVIEW', 'AWAITING_SCIENTIFIC_ADMISSION',
    'BLOCKED', 'COMPLETED', 'CONTRACT', 'FIXED_OBJECTIVE_IDS',
    'NOT_APPLICABLE', 'OPTIONAL_REASONS', 'PROPOSAL_IDENTITY_PREFIX',
    'QR_ADMISSION', 'QR_FIXED', 'QR_PUBLICATION', 'QR_REVIEWS',
    'RELEASE_AUTHORIZATION_ABSENT', 'SATISFIED', 'SECTION_ADDITIONAL',
    'derive', 'item_authority',
]
