"""The publication preview must explain every exclusion it reports.

The gap this covers
-------------------
``GET /api/v1/cq/publication/{assessment_id}`` returned
``question_count=13 / authorized_count=7 / excluded_count=6`` and, when a
generated candidate existed but was not in Section B, said nothing at all about
why. The owner read an empty Section B with no explanation, and the six fixed
exclusions were reported as bare codes that looked like failures.

What is asserted
----------------
1. Every Section B exclusion code has a plain-English sentence, and an unknown
   code still produces a sentence that names it.
2. ``compose`` attaches that sentence to every excluded candidate, next to the
   code (never instead of it).
3. The publication report surfaces the Section B explanation block: section
   status, eligible count, and each excluded candidate with code + sentence.
4. The six Section A exclusions are reported with an explanation and marked
   legitimate, and the two families map to the right sentences (§15).

These run against the real composer and the real release builder; only the
records ``_compose`` receives and the store's read methods are stubbed.
"""
from __future__ import annotations

import pytest

from sitewise.cq_successor.preview_catalogue import PreviewQuestionCatalogue, build_slot_values
from sitewise.services import cq_release_builder as builder
from sitewise.services import questionnaire_composition as composition
from sitewise.services.cq_publication_service import PublicationService
from sitewise.services.customer_questionnaire_candidate import load_sources

ASSESSMENT_ID = '1ec3e873-265d-4c45-a4ed-1a121bfd66c5'
CONFIRMATION_ID = '55587f34-2ace-4a61-b0a7-df7a9f2bbb61'
CONTEXT_ID = '48e3d217-dc49-5ad6-9a76-d6d20f723ab4'
REVISION = 24
CANDIDATE_ID = '43c88886-9aa2-580b-bdb4-fcb842f4e080'

ALL_SECTION_B_CODES = (
    composition.EX_NOT_APPROVED,
    composition.EX_NOT_VALIDATED,
    composition.EX_VALIDATION_NOT_PASS,
    composition.EX_STALE_REVISION,
    composition.EX_WORDING_MISSING,
    composition.EX_OPTIONS_UNUSABLE,
    composition.EX_INTENTION_MISSING,
    composition.EX_INTENTION_INVALID,
)


def _slots() -> dict:
    return build_slot_values(
        study_area={'jurisdiction': 'Johor', 'area_ref': 'MY-ADM1-1',
                    'catalogue_version': 'GEO_V1'},
        concept_version='BCB-V1-1.1.0',
        priced_offer={'decision': 'PRICED', 'amount_myr': 9.5,
                      'product_ref': 'Filter coffee, 12 oz',
                      'size_quantity': 1, 'size_unit': 'oz'},
    )


def _candidate(*, decision='APPROVE_FOR_REVIEW', revision=REVISION, intended=('PREORDER',)) -> dict:
    return {
        'candidate_id': CANDIDATE_ID,
        'assessment_id': ASSESSMENT_ID,
        'confirmation_id': CONFIRMATION_ID,
        'assessment_revision': revision,
        'objective_id': 'proposal:eeb89e19-2a2a-5ea0-95c7-bb90840eddf5',
        'objective_admission_id': None,
        'question': ('When you want coffee on a short break, how would you '
                     'choose to collect it?'),
        'response_format': 'MULTIPLE_CHOICE',
        'options': [
            {'code': 'PREORDER', 'label': 'Order ahead and collect.', 'order': 0},
            {'code': 'WALKUP', 'label': 'Walk in and queue.', 'order': 1},
            {'code': 'NONE_OF_THESE', 'label': 'Neither works for me.', 'order': 2},
        ],
        # Required by ``composition.runtime_validation`` and declared by
        # ``project1.contracts`` on every real candidate; the fixture predated
        # the composer reading it.
        'response_codes': ['PREORDER', 'WALKUP', 'NONE_OF_THESE'],
        'candidate_state': 'VALIDATED',
        'structural_status': 'STRUCTURALLY_VALID',
        'semantic_status': 'UNDER_REVIEW',
        'provenance_status': 'SOURCE_BOUND',
        'execution_mode': 'CLOUD',
        'dispatched': True,
        'review': {
            'decision': decision,
            'rationale': 'Answerable and exhaustive.',
            'recorded_at': '2026-11-26T10:00:00+08:00',
            'expected_option_codes': list(intended or []),
            'expected_option_code': (list(intended)[0]
                                     if intended and len(intended) == 1 else None),
            'reviewed': True,
        },
    }


def _document(candidates: list[dict]) -> dict:
    return composition.compose(
        populated=PreviewQuestionCatalogue.load().populate(_slots()),
        candidates=candidates,
        assessment_id=ASSESSMENT_ID,
        confirmation_id=CONFIRMATION_ID,
        revision=REVISION,
        declarations={'slot_values': _slots()},
        admitted_objective_count=1,
    )


def _records(candidates: list[dict]) -> dict:
    return {
        'assessment': {'id': ASSESSMENT_ID, 'revision': REVISION},
        'confirmation': {'id': CONFIRMATION_ID},
        'context': {'context_id': CONTEXT_ID, 'packet_hash': 'a' * 64,
                    'concept_version': 'BCB-V1-1.1.0'},
        'packet': {'concept': {'content': {'description': 'A small takeaway cafe.'}}},
        'slot_values': _slots(),
        'candidates': candidates,
        'admitted_objective_count': 1,
    }


class _Unit:
    """The read methods ``_report`` uses, with nothing stored."""

    def release_by_manifest_hash(self, manifest_hash):
        return None

    def campaign_for_assessment(self, assessment_id):
        return None


def _prepared(candidates: list[dict]) -> dict:
    service = PublicationService(store=object())
    contract, policy, _reference = load_sources()
    composed, assignment, stimuli, document = service._compose_full(
        _records(candidates), contract, policy)
    manifest = builder.build_manifest(
        composed, contract=contract, policy=policy, assignment=assignment,
        stimuli=stimuli,
        bank_version=f'CQ-ENTREP-{ASSESSMENT_ID[:8]}-r{REVISION}-cq-manifest-1',
        version='1', title='Test instrument', consent_version='consent/1',
        consent_text='Synthetic isolated test. No customer fielding.')
    plan = builder.plan(manifest, composed, contract, policy)
    return {'plan': plan, 'manifest': manifest, 'document': document}


# ---------------------------------------------------------------------------
# 1. Every code has a sentence
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('code', ALL_SECTION_B_CODES)
def test_every_section_b_code_has_a_plain_english_sentence(code):
    sentence = composition.explain_exclusion(code)
    assert sentence
    assert sentence != code, 'the sentence must say more than the code'
    assert sentence.endswith('.')


def test_an_unknown_code_still_produces_a_sentence_naming_it():
    sentence = composition.explain_exclusion('CANDIDATE_SOMETHING_NEW')
    assert 'CANDIDATE_SOMETHING_NEW' in sentence


def test_a_missing_code_is_explained_rather_than_silent():
    assert composition.explain_exclusion(None)
    assert composition.explain_exclusion('')


# ---------------------------------------------------------------------------
# 2. The composer attaches the sentence to every excluded candidate
# ---------------------------------------------------------------------------

def test_an_unapproved_candidate_carries_code_and_sentence():
    document = _document([_candidate(decision='REJECT')])
    excluded = document['excluded_candidates']
    assert [e['reason'] for e in excluded] == [composition.EX_NOT_APPROVED]
    assert excluded[0]['detail'] == composition.explain_exclusion(
        composition.EX_NOT_APPROVED)
    assert 'not been approved' in excluded[0]['detail']


def test_the_empty_section_requirement_names_the_excluded_count():
    document = _document([_candidate(decision='REJECT')])
    requirement = next(r for r in document['unresolved_requirements']
                       if r['code'] == composition.REQ_NO_ADDITIONAL)
    assert requirement['excluded_candidate_count'] == 1
    assert '1 generated candidate(s) were excluded' in requirement['detail']


# ---------------------------------------------------------------------------
# 3. The publication report surfaces the Section B explanation
# ---------------------------------------------------------------------------

def test_the_preview_reports_why_section_b_is_empty():
    prepared = _prepared([_candidate(decision='REJECT')])
    report = PublicationService(store=object())._report(
        _Unit(), prepared, ASSESSMENT_ID, 'actor', state='PREVIEW')

    section = report['additional_questions']
    assert section['status'] == composition.ADDITIONAL_NONE_ELIGIBLE
    assert section['eligible_count'] == 0
    assert [c['candidate_id'] for c in section['excluded_candidates']] == [CANDIDATE_ID]
    assert section['excluded_candidates'][0]['reason'] == composition.EX_NOT_APPROVED
    assert section['excluded_candidates'][0]['detail']
    assert any(r['code'] == composition.REQ_NO_ADDITIONAL
               for r in section['requirements'])


def test_the_preview_reports_an_eligible_candidate_as_available():
    prepared = _prepared([_candidate()])
    report = PublicationService(store=object())._report(
        _Unit(), prepared, ASSESSMENT_ID, 'actor', state='PREVIEW')
    section = report['additional_questions']
    assert section['status'] == composition.ADDITIONAL_AVAILABLE
    assert section['eligible_count'] == 1
    assert section['excluded_candidates'] == []


def test_a_prepared_dict_without_a_document_degrades_honestly():
    prepared = _prepared([_candidate()])
    prepared.pop('document')
    section = PublicationService._additional_section_report(prepared)
    assert section['status'] == 'UNKNOWN'
    assert section['excluded_candidates'] == []


# ---------------------------------------------------------------------------
# 4. The six Section A exclusions are legitimate, not failures
# ---------------------------------------------------------------------------

def test_every_fixed_exclusion_carries_an_explanation_and_is_structural():
    prepared = _prepared([])
    report = PublicationService(store=object())._report(
        _Unit(), prepared, ASSESSMENT_ID, 'actor', state='PREVIEW')

    exclusions = report['exclusions']
    assert {e['question_id'] for e in exclusions} == {
        'Q06', 'Q09', 'Q10', 'Q11', 'Q12', 'Q13'}
    for entry in exclusions:
        # Computed from the codes, not asserted. A future exclusion code must
        # not inherit a clean bill, so the flag is derived, not hardcoded.
        assert entry['structural'] is True
        assert entry['explanations'], 'every reason must be explained'
        assert len(entry['explanations']) == len(entry['reasons'])


def test_an_unrecognised_exclusion_code_is_not_reported_as_structural():
    """The guard for a hardcoded ``legitimate: True``.

    An unknown code is *not* structural until someone decides that it is, so a
    genuine defect cannot be dressed up as an expected exclusion.
    """
    assert builder.exclusion_is_structural('STIMULUS_NOT_IN_RELEASE:menu') is True
    assert builder.exclusion_is_structural('DECLARATION_OFF:optional_context') is True
    assert builder.exclusion_is_structural('SOMETHING_ELSE:detail') is False
    assert builder.exclusion_is_structural('SLOT_UNRESOLVED') is False
    assert builder.exclusion_is_structural('') is False


def test_the_stimulus_and_declaration_families_map_to_distinct_sentences():
    stimulus = builder.explain_exclusion('STIMULUS_NOT_IN_RELEASE:menu')
    declaration = builder.explain_exclusion('DECLARATION_OFF:optional_context')

    assert 'menu' in stimulus and 'by design' in stimulus
    assert 'optional_context' in declaration
    # The optional declaration is a limit of the publication path, not an owner
    # preference: `publish(optional_context=True)` is refused outright, so the
    # sentence must not tell the owner they chose this.
    assert 'cannot be enabled' in declaration
    assert 'owner has not enabled' not in declaration
    assert 'deliberate configuration choice' not in declaration
    assert stimulus != declaration


def test_an_unknown_section_a_reason_is_still_explained():
    sentence = builder.explain_exclusion('SOMETHING_ELSE:detail')
    assert 'SOMETHING_ELSE' in sentence
