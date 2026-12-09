"""Shared composition of the Stage 5 questionnaire.

One composition path
--------------------
Before this module there were two ways to think about "the questionnaire": the
Stage 4 preview endpoint assembled the fixed core inline, and Stage 5 had no
composed view at all. Two builders drift. This module is the only place the
document is assembled, and both the Stage 4 preview and the Stage 5 retrieval
route call it.

What "composed" means here
--------------------------
The composed document has exactly two sections and no others:

``A_FIXED_CORE``
    The 13 governed Q01-Q13, populated from the owner's own M2 declarations by
    :mod:`sitewise.cq_successor.preview_catalogue`. Review controls are ``NONE``
    because the fixed core is not individually reviewable -- what it needs is a
    scientific approval recorded elsewhere.

``B_ADDITIONAL``
    Questions generated for an *admitted* objective and individually approved by
    the owner. Review controls are ``PER_ITEM``. An item appears here only when
    every eligibility predicate below holds.

Eligibility is a conjunction, not a preference
----------------------------------------------
A candidate becomes an additional question only when **all** of the following
hold. Each failing predicate is reported with its own reason code, so an empty
Section B can always be explained:

============================  ==========================================
predicate                     failure code
============================  ==========================================
owner decision APPROVE_FOR_REVIEW  ``CANDIDATE_NOT_APPROVED``
``candidate_state`` VALIDATED      ``CANDIDATE_NOT_VALIDATED``
structural/semantic/provenance affirmative ``CANDIDATE_VALIDATION_NOT_PASS``
raised against the current revision ``CANDIDATE_STALE_REVISION``
carries wording                    ``CANDIDATE_WORDING_MISSING``
carries >= 2 usable options        ``CANDIDATE_OPTIONS_UNUSABLE``
============================  ==========================================

"Affirmative" is not one string. The generator records
``STRUCTURALLY_VALID`` / ``UNDER_REVIEW`` / ``SOURCE_BOUND`` and the older
fixtures recorded ``PASS`` three times, so :func:`status_verdicts` maps both
vocabularies and reports which basis satisfied the semantic disposition. See
the vocabulary block below for why the owner's review is the only reachable
semantic basis for a generated candidate.

Authority
---------
Nothing here grants any. Every item and the document itself pin
``fielding_authorized``, ``publication_authorized`` and
``scientifically_accepted`` to False. Publication and customer fielding stay
disabled, and a caller cannot infer otherwise from a composed document.
"""
from __future__ import annotations

from sitewise.services import question_provenance as provenance

from typing import Any, Iterable, Mapping, Sequence

from sqlalchemy import text

from sitewise.cq_successor.preview_catalogue import (
    COMPLETE,
    PARTIAL_UNRESOLVED,
    PopulatedCatalogue,
)
from sitewise.project1.contracts import WorkflowHeld
from sitewise.services.questionnaire_validation import validate_composition

CONTRACT_VERSION = 'sitewise-questionnaire-composition/1'

SECTION_FIXED = 'A_FIXED_CORE'
SECTION_ADDITIONAL = 'B_ADDITIONAL'

#: Composition verdicts. ``INVALID`` means the document contradicts itself;
#: it never means "not authorised" -- authority is a separate axis and is
#: always negative here.
VALID = 'VALID'
INVALID = 'INVALID'

#: Additional-section availability, so a reader can tell "no question was ever
#: generated" from "questions exist but none is approved".
ADDITIONAL_NONE_ELIGIBLE = 'NONE_ELIGIBLE'
ADDITIONAL_AVAILABLE = 'AVAILABLE'

# -- requirement codes ------------------------------------------------------
REQ_SLOT_UNRESOLVED = 'FIXED_CORE_SLOT_UNRESOLVED'
REQ_NO_ADDITIONAL = 'NO_ELIGIBLE_ADDITIONAL_QUESTION'
REQ_VALIDATION_FAILED = 'QUESTIONNAIRE_VALIDATION_FAILED'
REQ_NO_ADMITTED_OBJECTIVE = 'NO_ADMITTED_OBJECTIVE'

# -- exclusion codes --------------------------------------------------------
EX_TEST_DOUBLE = 'CANDIDATE_TEST_DOUBLE_PROVENANCE'
EX_UNKNOWN_PROVENANCE = 'CANDIDATE_PROVENANCE_UNKNOWN'
EX_NOT_APPROVED = 'CANDIDATE_NOT_APPROVED'
EX_NOT_VALIDATED = 'CANDIDATE_NOT_VALIDATED'
EX_VALIDATION_NOT_PASS = 'CANDIDATE_VALIDATION_NOT_PASS'
EX_STALE_REVISION = 'CANDIDATE_STALE_REVISION'
EX_NEEDS_REVALIDATION = 'CANDIDATE_NEEDS_REVALIDATION'
EX_WORDING_MISSING = 'CANDIDATE_WORDING_MISSING'
EX_OPTIONS_UNUSABLE = 'CANDIDATE_OPTIONS_UNUSABLE'
#: An approved question must record which option the owner expects. The
#: intention is what the report generator compares customer answers against; an
#: approved question without one can never be compared, and the gap is invisible
#: afterwards because the record looks complete.
EX_INTENTION_MISSING = 'CANDIDATE_INTENTION_MISSING'
#: The recorded codes are not a valid selection for this question: not in its
#: option set, wrong count, or contradicting an exclusive option.
EX_INTENTION_INVALID = 'CANDIDATE_INTENTION_INVALID'

#: Plain-English sentence for every Section B exclusion code.
#:
#: A code alone tells an operator *that* a candidate was left out but not *why*
#: in terms they can act on, which is how an empty Section B became unreadable:
#: the preview reported ``excluded_count`` and nothing else. The sentence is
#: reported next to the code, never instead of it, so both a machine and a human
#: reader are served.
EXCLUSION_EXPLANATIONS = {
    EX_NEEDS_REVALIDATION: (
        'The business declaration changed after this question was selected, so '
        'it must be revalidated against the current declaration. It is kept, '
        'not discarded: confirm it again to reuse it.'
    ),
    EX_TEST_DOUBLE: (
        'This question was produced by a simulated or deterministic test run, '
        'not by a real generation. It is never survey evidence, however well it '
        'validates.'
    ),
    EX_UNKNOWN_PROVENANCE: (
        'This question records no provenance, so it cannot be shown to be '
        'anything other than a test double. Provenance must be stated before it '
        'can be used.'
    ),
    EX_NOT_APPROVED: (
        'This question was generated but has not been approved for review, so '
        'it cannot enter Section B.'
    ),
    EX_NOT_VALIDATED: (
        'This question has not reached the VALIDATED candidate state, so it is '
        'not eligible for Section B.'
    ),
    EX_VALIDATION_NOT_PASS: (
        'This question did not pass all of its structural, semantic and '
        'provenance checks, so it is not eligible for Section B.'
    ),
    EX_STALE_REVISION: (
        'This question was reviewed against a superseded assessment revision, '
        'so the review does not apply to the revision being published.'
    ),
    EX_WORDING_MISSING: (
        'This question carries no wording, so it cannot be shown to a '
        'respondent.'
    ),
    EX_OPTIONS_UNUSABLE: (
        'This question has fewer than two usable options, so it cannot be asked '
        'as a closed-ended question.'
    ),
    EX_INTENTION_MISSING: (
        'The owner approved this question without selecting the option they '
        'expect. Without that intention the answer cannot be compared with '
        'customer responses, so the question is not publishable.'
    ),
    EX_INTENTION_INVALID: (
        'The option the owner selected is not a valid choice for this question: '
        'it is outside the option set, the count is wrong, or it contradicts an '
        'exclusive option.'
    ),
}


def explain_exclusion(reason_code: str | None) -> str:
    """The plain-English sentence for one exclusion code.

    Unknown codes fall back to a sentence that still names the code, so a new
    predicate added without an explanation degrades to "unexplained" rather
    than to silence.
    """
    code = str(reason_code or '').strip()
    if not code:
        return 'No exclusion reason was recorded for this candidate.'
    return EXCLUSION_EXPLANATIONS.get(
        code, f'This candidate was excluded for an unstated reason ({code}).'
    )

_APPROVE = 'APPROVE_FOR_REVIEW'

# -- validation vocabularies ------------------------------------------------
#
# Two vocabularies describe the same three dispositions, and comparing them by
# string equality is how a *generated* candidate silently became ineligible:
#
# ``qg_candidate_adapter`` writes what it actually established --
# ``STRUCTURALLY_VALID`` / ``UNDER_REVIEW`` / ``SOURCE_BOUND`` -- because a
# schema validator cannot claim semantic review. The earlier fixtures wrote
# ``PASS`` in all three columns by hand, so the gate looked satisfied while no
# code path could satisfy it.
#
# Mapping both vocabularies explicitly, once, is the fix. Loosening the gate is
# not: an affirmative verdict is still required for all three dispositions.
STRUCTURAL_AFFIRMATIVE = frozenset({'PASS', 'STRUCTURALLY_VALID'})
PROVENANCE_AFFIRMATIVE = frozenset({'PASS', 'SOURCE_BOUND'})

#: The only value that means an independent validator established semantics.
SEMANTIC_VALIDATOR_PASS = 'PASS'
#: The adapter's honest "not established yet" value.
SEMANTIC_UNDER_REVIEW = 'UNDER_REVIEW'

#: How a Section B item's semantic disposition was satisfied. Reported on the
#: item so a reader can tell an independent validator verdict from the owner's
#: own recorded review, instead of both being flattened into "PASS".
SEMANTIC_BASIS_VALIDATOR = 'VALIDATOR_PASS'
SEMANTIC_BASIS_OWNER_REVIEW = 'OWNER_REVIEW'
SEMANTIC_BASES = (SEMANTIC_BASIS_VALIDATOR, SEMANTIC_BASIS_OWNER_REVIEW)

#: Declarations that populate the fixed core's slots. One query, two items,
#: because both are needed to decide whether the wording is complete.
_DECLARATIONS_SQL = """
    SELECT DISTINCT ON (iv.item_key)
           iv.item_key, ar.answer_state, ar.value_json
      FROM public.m2_answer_revisions ar
      JOIN public.m2_item_versions iv ON iv.id = ar.item_version_id
     WHERE ar.assessment_id = :assessment_id
       AND ar.assessment_revision <= :revision
       AND iv.item_key IN ('M2V2-01', 'M2V2-14')
     ORDER BY iv.item_key, ar.assessment_revision DESC
"""

_CONTEXT_SQL = """
    SELECT context_id, packet_json, packet_hash, concept_version
      FROM public.m2_business_contexts
     WHERE assessment_id = :assessment_id
       AND confirmation_id = :confirmation_id
       AND assessment_revision = :revision
       AND lifecycle_status = 'PERSISTED'
     ORDER BY created_at DESC
     LIMIT 1
"""

#: DD-093 Option A. The authoritative context is the one the build receipt
#: names, not simply the newest row.
#:
#: ``m2_business_contexts`` accumulates a row per build, and several can be
#: PERSISTED at the same (assessment, confirmation, revision) — a retry, a
#: contract change, or a deliberate re-build all append. Selecting
#: ``ORDER BY created_at DESC`` therefore makes "current" a function of wall
#: clock rather than of what the workflow actually produced, and a single stray
#: packet silently outranks the one the receipt recorded.
#:
#: ``m2_business_context_builds`` holds one row per confirmation (PRIMARY KEY
#: confirmation_id) and names the ``context_id`` that build produced. That is
#: the receipt, so it is the authority. This join is read-only and never
#: rewrites either table, so every historical context row is preserved.
_CONTEXT_FROM_RECEIPT_SQL = """
    SELECT c.context_id, c.packet_json, c.packet_hash, c.concept_version
      FROM public.m2_business_context_builds b
      JOIN public.m2_business_contexts c
        ON c.context_id = b.context_id
     WHERE b.confirmation_id = :confirmation_id
       AND b.assessment_id = :assessment_id
       AND b.assessment_revision = :revision
       AND b.status = 'PERSISTED'
       AND c.assessment_id = :assessment_id
       AND c.confirmation_id = :confirmation_id
       AND c.assessment_revision = :revision
       AND c.lifecycle_status = 'PERSISTED'
     LIMIT 1
"""


def resolve_current_context(session, *, assessment_id, confirmation_id,
                            revision: int):
    """The context this confirmation's build receipt names.

    Falls back to the newest persisted row **only** when no receipt exists —
    a confirmation built before the receipt table was introduced. The fallback
    is a compatibility path, not an alternative authority, so a receipt always
    wins even when a newer packet exists.
    """
    params = {'assessment_id': str(assessment_id),
              'confirmation_id': str(confirmation_id),
              'revision': revision}
    from_receipt = session.execute(
        text(_CONTEXT_FROM_RECEIPT_SQL), params).mappings().first()
    if from_receipt is not None:
        return from_receipt
    return session.execute(text(_CONTEXT_SQL), params).mappings().first()


def load_declarations(session, *, assessment_id, revision: int,
                      confirmation_id=None) -> dict:
    """Read the owner's declarations and business context for one revision.

    Read-only, owner-scoped by the caller's RLS session. Returns the raw values;
    :func:`sitewise.cq_successor.preview_catalogue.build_slot_values` turns them
    into slot text, so formatting stays in one place.
    """
    params = {'assessment_id': str(assessment_id), 'revision': revision}
    rows = session.execute(text(_DECLARATIONS_SQL), params).mappings().all()
    by_item = {r['item_key']: r for r in rows}

    study_area = None
    area_row = by_item.get('M2V2-01')
    if area_row is not None and area_row['answer_state'] == 'ANSWERED':
        study_area = area_row['value_json']

    priced_offer = None
    offer_row = by_item.get('M2V2-14')
    if offer_row is not None and offer_row['answer_state'] == 'ANSWERED':
        priced_offer = offer_row['value_json']

    context = None
    if confirmation_id is not None:
        context = resolve_current_context(
            session, assessment_id=assessment_id,
            confirmation_id=confirmation_id, revision=revision)

    concept_version = None
    if context is not None:
        packet = context['packet_json'] or {}
        concept = packet.get('concept') if isinstance(packet, dict) else None
        if isinstance(concept, dict):
            concept_version = concept.get('version')
        concept_version = concept_version or context['concept_version']

    restored=((context or {}).get('packet_json') or {}).get('restored_v3') or {}
    # Keep property context distinct from an explicitly declared study area;
    # F4 is a spending band, never an exact priced offer.
    return {
        'confirmed_restored_v3':{'property':restored.get('property'),
            'concept':(restored.get('fixed') or {}).get('F2'),
            'price_band':(restored.get('fixed') or {}).get('F4'),
            'products':(restored.get('details') or {}).get('products'),
            'services':(restored.get('details') or {}).get('services'),
            'declared_offer_details':restored.get('details')},
        'study_area': study_area,
        'priced_offer': priced_offer,
        'concept_version': concept_version,
        'context': dict(context) if context is not None else None,
    }


def _options(candidate: Mapping) -> list[dict]:
    raw = candidate.get('options') or []
    out: list[dict] = []
    for row in raw:
        if not isinstance(row, Mapping):
            continue
        code = str(row.get('code') or '').strip()
        if not code:
            continue
        out.append({
            'code': code,
            'label': str(row.get('label') or '').strip(),
            'order': row.get('order'),
            'order_source': row.get('order_source'),
        })
    return out


def compose_confirmed_dynamic(pool,*,revision,confirmation_id):
    """Exact confirmed dynamic pool; no historical fixed-slot obligations.

    ``publication_readiness`` here is deliberately **not** a verdict. Composition
    answers "what is the document"; publication eligibility is answered by
    ``publication_readiness_v2`` from the pool, the compiled design, the manifest
    and the publication service. The previous constant
    (``ready: False`` plus ``USE_CURRENT_PUBLICATION_AUTHORITY``) was a verdict
    that could never be true, so a successfully published questionnaire reported
    itself unpublishable for ever. A stage that reads this key without the
    verifier must not read it as permission: ``evaluated`` is false.
    """
    items=[build_additional_item(q,order=i) for i,q in enumerate(pool['questions'])]
    return {'contract_version':'sitewise-composed-questionnaire/1',
        'assessment_id':pool['assessment_id'],'assessment_revision':revision,
        'confirmation_id':str(confirmation_id),'composition_status':'VALID',
        'population_status':'POPULATED','additional_status':'AVAILABLE',
        'sections':[{'key':SECTION_ADDITIONAL,'title':'Confirmed questionnaire',
                     'review_controls':'PER_ITEM','item_count':len(items),'items':items}],
        'items':items,'counts':{'fixed_core':0,'additional':len(items),'approved_additional':len(items)},
        'unresolved_requirements':[],'excluded_candidates':[],
        'admitted_objective_count':len({q['objective_id'] for q in pool['questions']}),
        'validation':{'status':'VALID','errors':[]},
        'publication_readiness':{'ready':False,'evaluated':False,
            'fielding_authorized':False,
            'blockers':[],'reasons':[],
            'basis':'NOT_EVALUATED_BY_COMPOSITION',
            'detail':('Publication eligibility is derived by publication_readiness_v2 '
                      'from the confirmed pool, the compiled execution design, the '
                      'release manifest and the publication service. Composition '
                      'does not answer it.')},
        'fielding_authorized':False,'publication_authorized':False}


def status_verdicts(candidate: Mapping) -> tuple[bool, str | None, str | None]:
    """``(affirmative, reason_code, semantic_basis)`` for one candidate.

    The candidate row is append-only, so a generator cannot raise its own
    disposition after the fact. The three dispositions therefore have to be read
    in their own vocabularies, and the semantic one has exactly two reachable
    affirmative forms:

    ``VALIDATOR_PASS``
        An independent validator recorded ``PASS``. Nothing in this codebase
        writes that today; it is kept so a real validator can.

    ``OWNER_REVIEW``
        The adapter recorded ``UNDER_REVIEW`` and the owner has since recorded
        ``APPROVE_FOR_REVIEW``. The review row is the only mutable record of the
        semantic judgement, so it is the only reachable basis for a generated
        candidate. It is accepted here *because* ``classify_candidate`` has
        already established the decision, and it is reported as its own basis
        rather than being flattened into ``PASS``.

    Structural and provenance dispositions have no owner-review substitute: a
    document that does not trace to confirmed facts is not made admissible by
    anybody's approval.
    """
    if str(candidate.get('structural_status') or '') not in STRUCTURAL_AFFIRMATIVE:
        return False, EX_VALIDATION_NOT_PASS, None
    if str(candidate.get('provenance_status') or '') not in PROVENANCE_AFFIRMATIVE:
        return False, EX_VALIDATION_NOT_PASS, None
    semantic = str(candidate.get('semantic_status') or '')
    if semantic == SEMANTIC_VALIDATOR_PASS:
        return True, None, SEMANTIC_BASIS_VALIDATOR
    if semantic == SEMANTIC_UNDER_REVIEW:
        review = candidate.get('review') or {}
        if review.get('decision') == _APPROVE:
            return True, None, SEMANTIC_BASIS_OWNER_REVIEW
    return False, EX_VALIDATION_NOT_PASS, None


def classify_candidate(candidate: Mapping, *, revision: int, packet_hash=None) -> tuple[bool, str | None]:
    """Decide whether one persisted candidate may enter Section B.

    Returns ``(eligible, reason_code)``. The reason code is the *first* failing
    predicate in a fixed order, so the same candidate always reports the same
    reason and a test can assert it exactly.
    """
    # Provenance is checked before anything else: a simulated or deterministic
    # candidate can be approved, validated and correctly revised and still be a
    # question no respondent was ever asked. A candidate that states no
    # provenance at all is refused too, and says so, rather than being promoted
    # on the strength of its other fields.
    if provenance.is_test_double(candidate):
        return False, EX_TEST_DOUBLE

    review = candidate.get('review') or {}
    if review.get('decision') != _APPROVE:
        return False, EX_NOT_APPROVED
    if str(candidate.get('candidate_state') or '') != 'VALIDATED':
        return False, EX_NOT_VALIDATED
    affirmative, reason, _basis = status_verdicts(candidate)
    if not affirmative:
        return False, reason
    # Applicability is keyed on the declaration, not on the revision number: a
    # save that changed nothing must not discard an approved question. A
    # question whose declaration moved is refused *for revalidation*, which is a
    # different reason from being stale and tells the owner what to do.
    applicable, why = provenance.applicability(
        candidate, revision, packet_hash)
    if not applicable:
        return False, (EX_NEEDS_REVALIDATION if why == provenance.NEEDS_REVALIDATION
                       else EX_STALE_REVISION)
    if not str(candidate.get('question') or '').strip():
        return False, EX_WORDING_MISSING
    options = _options(candidate)
    if len(options) < 2:
        return False, EX_OPTIONS_UNUSABLE

    # The owner's intention is part of what makes an approval complete, so it is
    # a publication predicate and not a display detail. Re-validated here rather
    # than trusted: a row written before the requirement existed, or by a path
    # that bypassed the validator, must not reach a release.
    recorded = review.get('expected_option_codes') or []
    if not recorded and review.get('expected_option_code'):
        # Compatibility for a row written when only the singular column existed.
        recorded = [review['expected_option_code']]
    if not recorded:
        return False, EX_INTENTION_MISSING
    available = {str(option['code']) for option in options}
    if any(str(code) not in available for code in recorded):
        return False, EX_INTENTION_INVALID
    if len(set(recorded)) != len(recorded):
        return False, EX_INTENTION_INVALID
    return True, None


#: The five structured formats, mapped to the runtime's *answer-shape* vocabulary.
#:
#: `classify_answer` reads one distinction: whether a value is a list of codes or a
#: single code. The scalar formats differ in what they mean, not in how they are
#: read, so they share a runtime type. Nothing here decides a measurement question;
#: it decides how a submitted value is parsed.
_RUNTIME_TYPE = {
    'MULTIPLE_CHOICE': 'multi_select',
    'SINGLE_CHOICE': 'nominal_single',
    'BINARY_CHOICE': 'nominal_single',
    'ORDERED_SCALE': 'ordinal_single',
    'NUMERIC_RANGE_OPTIONS': 'ordinal_single',
}


def runtime_validation(candidate: Mapping) -> dict:
    """The seven fields the runtime reads from an additional item's `validation`.

    `classify_answer` takes the whole answer definition from `validation`, and for a
    Section B item `validation` *is* the composition record. A record without these
    fields raises `KeyError` on the first respondent answer, which is what D-20 was.

    Every field is derived from something the candidate actually declares. Nothing
    is defaulted into existence:

    ``id``
        the candidate id -- the same value the item is keyed by.
    ``type``
        ``response_format`` through :data:`_RUNTIME_TYPE`.
    ``codes``
        ``response_codes``, in the candidate's own order, and required to agree
        with the item's options.
    ``substantive_codes``
        the codes that are not the declared abstention.
    ``exclusive_codes``
        empty. No format declares an exclusive option today, and inventing one
        would silently change how a multi-select answer is validated.
    ``option_to_state_map``
        every code maps to ``ANSWERED_SUBSTANTIVE`` except ``abstention_code``,
        which maps to ``REFUSED``. A candidate that declares no abstention has no
        REFUSED route; that absence is recorded rather than filled in, because
        guessing which option "looks like" a refusal is how a substantive answer
        becomes a refusal.
    ``max_selections``
        one for a scalar format; every code for a multi-select, since the format
        declares no narrower cap.

    A candidate whose declarations are insufficient or mutually inconsistent is
    refused here, at composition, rather than repaired into something plausible.
    """
    body=candidate.get('v7_question')
    if body:
        from sitewise.project1.qg_v7 import GeneratedQuestion
        from sitewise.project1.contracts import digest
        GeneratedQuestion.model_validate(body)
        if digest(body)!=candidate.get('question_version'):
            raise WorkflowHeld('CQ_ADDITIONAL_QUESTION_VERSION_MISMATCH')
        codes=[o['code'] for o in body['options']]
        substantive=set(body['measurement_rules']['denominator_codes'])
        non=set(body['measurement_rules']['non_substantive_codes'])
        if substantive & non or substantive|non!=set(codes):
            raise WorkflowHeld('CQ_ADDITIONAL_MEASUREMENT_PARTITION_INVALID')
        fmt=body['response_format']
        if fmt not in _RUNTIME_TYPE: raise WorkflowHeld('CQ_ADDITIONAL_FORMAT_UNSUPPORTED')
        return {'id':candidate['candidate_id'],'type':_RUNTIME_TYPE[fmt],'codes':codes,
            'substantive_codes':[c for c in codes if c in substantive],
            'exclusive_codes':[o['code'] for o in body['options'] if o.get('exclusive')],
            'option_to_state_map':{c:'ANSWERED_SUBSTANTIVE' if c in substantive else 'ANSWERED_NON_SUBSTANTIVE' for c in codes},
            'max_selections':body['max_selections'],'min_selections':body['min_selections'],
            'counts_toward_max_selections':codes}
    response_format = str(candidate.get('response_format') or '')
    if response_format not in _RUNTIME_TYPE:
        raise WorkflowHeld('CQ_ADDITIONAL_FORMAT_UNSUPPORTED')

    codes = [str(code).strip() for code in (candidate.get('response_codes') or [])]
    if len(codes) < 2 or len(set(codes)) != len(codes) or any(not c for c in codes):
        raise WorkflowHeld('CQ_ADDITIONAL_CODES_INCOMPLETE')
    if [option['code'] for option in _options(candidate)] != codes:
        raise WorkflowHeld('CQ_ADDITIONAL_CODES_DISAGREE_WITH_OPTIONS')

    abstention = candidate.get('abstention_code')
    if abstention is not None and str(abstention) not in codes:
        raise WorkflowHeld('CQ_ADDITIONAL_ABSTENTION_NOT_A_CODE')

    states = {code: ('REFUSED' if str(abstention or '') == code
                     else 'ANSWERED_SUBSTANTIVE') for code in codes}
    multi = response_format == 'MULTIPLE_CHOICE'
    return {
        'id': str(candidate.get('candidate_id')),
        'type': _RUNTIME_TYPE[response_format],
        'codes': codes,
        'substantive_codes': [code for code in codes if states[code] != 'REFUSED'],
        'exclusive_codes': [],
        'option_to_state_map': states,
        'max_selections': len(codes) if multi else 1,
    }


def build_additional_item(candidate: Mapping, *, order: int) -> dict:
    """One approved candidate as a Section B item.

    ``item_id`` is the candidate id: the candidate row is the single
    authoritative record of this wording, and a second identifier would let the
    two drift apart.
    """
    review = candidate.get('review') or {}
    _affirmative, _reason, basis = status_verdicts(candidate)
    return {
        **({key:candidate.get(key) for key in (
            'question_purpose','measurement_purpose','measurement_rules',
            'business_anchor','reporting_basis','potential_improvement_only')}
           if candidate.get('question_purpose') else {}),
        'item_id': str(candidate.get('candidate_id')),
        'section': SECTION_ADDITIONAL,
        'display_order': order,
        'source': 'QG_CANDIDATE',
        'stem': str(candidate.get('question') or ''),
        'response_format': candidate.get('response_format'),
        'options': _options(candidate),
        # The runtime answer definition (D-20). `validation` on the released item
        # is this record, and `classify_answer` reads the answer shape from it.
        # Derived from the candidate's own declarations, and refused when they are
        # insufficient rather than defaulted into plausibility.
        **runtime_validation(candidate),
        'objective_id': candidate.get('objective_id'),
        'objective_admission_id': candidate.get('objective_admission_id'),
        'measurement_id': candidate.get('measurement_id'),
        'measurement_version': candidate.get('measurement_version'),
        **({'question_version':candidate['question_version'],
            'measurement_specification':(candidate['v7_question'].get('legacy_candidate') or {}).get('fixed_measurement')
                                       or candidate['v7_question']['measurement_rules'],
            'question_obligation':candidate['v7_question']['obligation']}
           if candidate.get('v7_question') else {}),
        'review_decision': review.get('decision'),
        'review_recorded_at': review.get('recorded_at'),
        # The owner's *intended* answer, entrepreneur-only metadata. It is not a
        # respondent answer, is never written to a customer-response table, and
        # must never be preselected in a respondent-facing questionnaire or read
        # by an EE-01 measurement.
        #
        # Bound to the exact question version being released: this item is built
        # from the candidate row, so the codes travel with the candidate the
        # release names. The set is authoritative; the singular value is the
        # compatibility projection and is NULL for a multi-select intention.
        'owner_intended_option': review.get('expected_option_code'),
        'owner_intended_options': list(
            review.get('expected_option_codes')
            or ([review['expected_option_code']]
                if review.get('expected_option_code') else [])),
        'owner_intended_option_scope': 'ENTREPRENEUR_ONLY_METADATA',
        'candidate_state': candidate.get('candidate_state'),
        'structural_status': candidate.get('structural_status'),
        'semantic_status': candidate.get('semantic_status'),
        'provenance_status': candidate.get('provenance_status'),
        # Which reachable basis satisfied the semantic disposition:
        # VALIDATOR_PASS (an independent validator said PASS) or OWNER_REVIEW
        # (the adapter left it UNDER_REVIEW and the owner recorded the review).
        # Stated rather than flattened into "PASS", so a reader can see how much
        # of the validation actually happened.
        'semantic_basis': basis,
        'execution_mode': candidate.get('execution_mode'),
        'dispatched': candidate.get('dispatched'),
        'unresolved_slots': [],
        # A composed item never carries authority, whatever the candidate said.
        'approval_state': 'NOT_APPROVED',
        'fielding_authorized': False,
        'publication_authorized': False,
        'scientifically_accepted': False,
        'review_controls': 'PER_ITEM',
    }


def _fixed_item(populated_question, order: int) -> dict:
    body = populated_question.as_dict()
    return {
        'item_id': body['question_id'],
        'section': SECTION_FIXED,
        'display_order': order,
        'source': 'GOVERNED_CORE',
        'stem': body['populated_stem'],
        'stem_template': body['stem_template'],
        'response_format': body['response_type'],
        'options': [{'code': code, 'label': ''} for code in body['codes']],
        'construct': body['construct'],
        'question_class': body['question_class'],
        'measurement_status': body['measurement_status'],
        'approval_state': body['approval_state'],
        'authority_to_activate': body['authority_to_activate'],
        'population_status': body['population_status'],
        'unresolved_slots': body['unresolved_slots'],
        'fielding_authorized': False,
        'publication_authorized': False,
        'scientifically_accepted': False,
        'review_controls': 'NONE',
    }


def _sort_key(candidate: Mapping) -> tuple:
    """Deterministic order: objective, then creation, then id."""
    return (
        str(candidate.get('objective_id') or ''),
        str(candidate.get('created_at') or ''),
        str(candidate.get('candidate_id') or ''),
    )


#: The admission decision the schema actually permits. There is no ``ADMITTED``
#: value in ``m2_bdj_objective_admissions``; the CHECK constraint allows only
#: ``WORTH_RESEARCHING``, so counting ``ADMITTED`` would always return zero and
#: silently misreport why Section B is empty.
ADMITTED_DECISION = 'WORTH_RESEARCHING'

#: Count the objectives that are actually authorised, from **either** authority.
#:
#: Before contract 2.1 this counted manual admissions only, so an objective the
#: owner had approved in Stage 3 produced ``admitted_objective_count = 0`` and
#: Section B stayed empty with ``NO_ADMITTED_OBJECTIVE`` -- the composition was
#: reporting the absence of a step the directive removes. The two sources are
#: counted as distinct identities rather than merged, because mapping a proposal
#: to a registry objective is a policy decision made in Python; merging them in
#: SQL would claim a correspondence this query cannot establish. Only "is
#: anything authorised" and "how many authorities exist" are asserted here.
#:
#: Lives here rather than in the Stage 5 route because two callers now need it:
#: the route and the progress evaluator (CP-INT-03). Two copies would eventually
#: disagree about how many objectives are authorised, and the composed document
#: and the stage verdict would then contradict each other.
_AUTHORISED_SQL = """
    SELECT count(*) AS n FROM (
        SELECT 'admission:' || objective_id AS identity
          FROM public.m2_bdj_objective_admissions
         WHERE assessment_id = :assessment_id
           AND confirmation_id = :confirmation_id
           AND confirmation_revision = :revision
           AND decision = :decision
           AND objective_id IS NOT NULL
        UNION
        SELECT 'proposal:' || d.proposal_id::text AS identity
          FROM public.m2_bdj_objective_decisions d
          JOIN public.m2_bdj_objective_proposals p
            ON p.proposal_id = d.proposal_id
         WHERE p.assessment_id = :assessment_id
           AND d.confirmation_id = :confirmation_id
           AND p.confirmation_revision = :revision
           AND d.decision = 'APPROVED'
    ) authorised
"""


def count_authorised_objectives(session, *, assessment_id, confirmation_id,
                                revision: int,
                                decision: str = ADMITTED_DECISION) -> int:
    """How many research objectives are authorised for this confirmation.

    Read-only. Owner-scoped by the caller's RLS session.
    """
    row = session.execute(
        text(_AUTHORISED_SQL),
        {'assessment_id': str(assessment_id),
         'confirmation_id': str(confirmation_id),
         'revision': int(revision),
         'decision': decision},
    ).mappings().first()
    return int(row['n']) if row else 0


_UNDECIDED_AREA = frozenset({'UNDECIDED', 'NOT_DECIDED', 'UNKNOWN', 'NONE'})


def _unresolved_detail(item_id: str, slot: Mapping,
                       declarations: Mapping | None) -> str:
    """Why this slot is empty, named after the thing that is actually missing.

    The previous sentence said every unresolved required slot was waiting for an
    M2 declaration. That is false in three distinct records, and the falsehood
    matters because each one sends an operator somewhere else:

    * the area is *declared as undecided* -- the answer exists and is the
      problem, so looking for a missing answer finds nothing wrong;
    * the area is declared but its geographical reference is not in the current
      catalogue -- the answer exists, the catalogue binding is what needs work;
    * the slot's source is the business context, not a declaration -- no
      declaration would ever fill it.

    A slot whose source is unknown still gets a neutral sentence rather than a
    guess, because naming the wrong cause is worse than naming none.
    """
    source = str(slot.get('source') or '')
    declared = declarations or {}

    if source.startswith('M2V2-01'):
        area = declared.get('study_area')
        if area is None:
            return f'{item_id} cannot be fielded until {source} is declared.'
        if isinstance(area, str) and area.strip().upper() in _UNDECIDED_AREA:
            return (f'{item_id} cannot be fielded: {source} is declared as '
                    'undecided, so there is no study area to name.')
        return (f'{item_id} cannot be fielded: {source} is declared, but its '
                'geographical reference is not in the current catalogue.')

    if source.startswith('M2V2-14'):
        offer = declared.get('priced_offer')
        if offer is None:
            return f'{item_id} cannot be fielded until {source} is declared.'
        decision = str((offer or {}).get('decision') or '').strip().upper()
        if decision and decision != 'PRICED':
            return (f'{item_id} cannot be fielded: {source} is declared as '
                    f'{decision}, so there is no exact offer to show.')
        return (f'{item_id} cannot be fielded: {source} is declared, but it '
                'carries no exact MYR amount.')

    if source.startswith('BCB.'):
        if not declared.get('context_available'):
            return (f'{item_id} cannot be fielded: no confirmed business context '
                    f'is bound to this revision, so {source} is absent.')
        return (f'{item_id} cannot be fielded: the bound business context does '
                f'not carry {source}.')

    return f'{item_id} cannot be fielded until {source} is resolved.'


def compose(*, populated: PopulatedCatalogue,
            candidates: Iterable[Mapping],
            assessment_id: str,
            confirmation_id: str | None,
            revision: int,
            declarations: Mapping | None = None,
            admitted_objective_count: int | None = None) -> dict:
    """Assemble the composed questionnaire. Pure: no I/O, no clock.

    ``candidates`` is every persisted candidate for the assessment; the
    eligibility filter happens here so that exclusions are reported rather than
    silently dropped.
    """
    fixed_items = [
        _fixed_item(q, order)
        for order, q in enumerate(populated.questions, start=1)
    ]

    additional_items: list[dict] = []
    excluded: list[dict] = []
    for candidate in sorted(candidates, key=_sort_key):
        eligible, reason = classify_candidate(candidate, revision=revision,
            packet_hash=(declarations or {}).get('context_packet_hash'))
        if eligible:
            additional_items.append(
                build_additional_item(
                    candidate,
                    order=len(fixed_items) + len(additional_items) + 1,
                )
            )
        else:
            excluded.append({
                'candidate_id': str(candidate.get('candidate_id')),
                'objective_id': candidate.get('objective_id'),
                'reason': reason,
                # The code is the machine-readable verdict; the sentence is what
                # makes an empty Section B legible to the owner. Both are always
                # present, so an exclusion can never be reported as a bare count.
                'detail': explain_exclusion(reason),
                # The rejected candidate's own wording. Without it the owner is
                # told an opaque id was excluded and cannot tell which question
                # they declined to approve. It is reported for the owner's
                # reading only: it is never composed into an item, never enters
                # Section B, and never reaches a respondent.
                'question': str(candidate.get('question') or ''),
                'assessment_revision': candidate.get('assessment_revision'),
            })

    items = fixed_items + additional_items

    # -- unresolved requirements -------------------------------------------
    unresolved: list[dict] = []
    for item in fixed_items:
        for slot in item['unresolved_slots']:
            if not slot.get('required'):
                continue
            unresolved.append({
                'code': REQ_SLOT_UNRESOLVED,
                'scope': SECTION_FIXED,
                'item_id': item['item_id'],
                'slot': slot.get('slot'),
                'source': slot.get('source'),
                'required': True,
                'blocking': True,
                'detail': _unresolved_detail(
                    item['item_id'], slot, declarations),
            })

    if not additional_items:
        # Section B being empty is *reported*, never *blocking*. There are two
        # legitimate questionnaire paths: Path A is the 13 governed core
        # templates on their own, Path B adds eligible approved additional
        # questions. Treating an absent optional section as a release blocker
        # made Path A unpublishable, which turned "no additional question was
        # generated" into a universal prerequisite for publication.
        unresolved.append({
            'code': REQ_NO_ADDITIONAL,
            'scope': SECTION_ADDITIONAL,
            'required': False,
            'blocking': False,
            'detail': (
                'No additional question is eligible. Section B is empty, so the '
                'composed questionnaire is the fixed core only (Path A).'
                + (f' {len(excluded)} generated candidate(s) were excluded; '
                   'excluded_candidates names the reason for each.'
                   if excluded else ' No additional question has been generated.')
            ),
            'excluded_candidate_count': len(excluded),
        })
        if not admitted_objective_count:
            unresolved.append({
                'code': REQ_NO_ADMITTED_OBJECTIVE,
                'scope': SECTION_ADDITIONAL,
                'required': False,
                'blocking': False,
                'detail': (
                    'No research objective has been admitted for this '
                    'confirmation, so no additional question can be generated. '
                    'This does not prevent publishing the fixed core.'
                ),
            })

    validation = validate_composition(
        items=items, excluded=excluded, unresolved=unresolved,
    )
    if validation['status'] != 'PASS':
        unresolved.append({
            'code': REQ_VALIDATION_FAILED,
            'scope': 'DOCUMENT',
            'required': False,
            'blocking': True,
            'detail': 'The composed document failed its own validation: '
                      + ', '.join(validation['failed_checks']),
        })

    fixed_population = (
        PARTIAL_UNRESOLVED
        if any(r['code'] == REQ_SLOT_UNRESOLVED for r in unresolved)
        else COMPLETE
    )

    return {
        'contract_version': CONTRACT_VERSION,
        'assessment_id': str(assessment_id),
        'confirmation_id': str(confirmation_id) if confirmation_id else None,
        'assessment_revision': revision,
        'sections': [
            {
                'key': SECTION_FIXED,
                'title': 'Fixed core questionnaire',
                'review_controls': 'NONE',
                'item_count': len(fixed_items),
                'items': fixed_items,
            },
            {
                'key': SECTION_ADDITIONAL,
                'title': 'Additional question candidates',
                'review_controls': 'PER_ITEM',
                'item_count': len(additional_items),
                'items': additional_items,
            },
        ],
        'items': items,
        'counts': {
            'fixed_core': len(fixed_items),
            'additional': len(additional_items),
            'total': len(items),
            'approved_fixed_core': sum(
                1 for i in fixed_items if i['approval_state'] == 'APPROVED'
            ),
            'approved_additional': sum(
                1 for i in additional_items
                if i['review_decision'] == _APPROVE
            ),
            'excluded_candidates': len(excluded),
        },
        'composition_status': (
            VALID if validation['status'] == 'PASS' else INVALID
        ),
        'population_status': fixed_population,
        'additional_status': (
            ADDITIONAL_AVAILABLE if additional_items else ADDITIONAL_NONE_ELIGIBLE
        ),
        'unresolved_requirements': unresolved,
        'excluded_candidates': excluded,
        'validation': validation,
        'declarations': dict(declarations or {}),
        # Authority is a separate axis from validity, and it is always negative.
        'fielding_authorized': False,
        'publication_authorized': False,
        'scientifically_accepted': False,
        'customer_fielding_enabled': False,
        'report_release_authorized': False,
    }


__all__ = [
    'ADDITIONAL_AVAILABLE',
    'ADDITIONAL_NONE_ELIGIBLE',
    'CONTRACT_VERSION',
    'EXCLUSION_EXPLANATIONS',
    'EX_INTENTION_INVALID',
    'EX_INTENTION_MISSING',
    'EX_NOT_APPROVED',
    'EX_NOT_VALIDATED',
    'EX_OPTIONS_UNUSABLE',
    'EX_STALE_REVISION',
    'EX_VALIDATION_NOT_PASS',
    'EX_WORDING_MISSING',
    'INVALID',
    'REQ_NO_ADDITIONAL',
    'REQ_NO_ADMITTED_OBJECTIVE',
    'REQ_SLOT_UNRESOLVED',
    'REQ_VALIDATION_FAILED',
    'PROVENANCE_AFFIRMATIVE',
    'SECTION_ADDITIONAL',
    'SECTION_FIXED',
    'SEMANTIC_BASES',
    'SEMANTIC_BASIS_OWNER_REVIEW',
    'SEMANTIC_BASIS_VALIDATOR',
    'STRUCTURAL_AFFIRMATIVE',
    'VALID',
    'build_additional_item',
    'classify_candidate',
    'compose',
    'explain_exclusion',
    'status_verdicts',
    'load_declarations',
]
