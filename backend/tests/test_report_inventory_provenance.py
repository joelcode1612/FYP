"""CP-R05 (F06): reporting-inventory provenance, hermetically.

No database, no model execution. Every assertion pins a pure classification or a
pure projection, so a live store is never needed to see the behaviour.
"""
from __future__ import annotations

import pytest

from sitewise.services import report_inventory_provenance as provenance
from sitewise.services.report_composition import summarise_additional
from sitewise.services import report_decision_register as register

PROPOSAL = 'proposal:11111111-1111-1111-1111-111111111111'


# -- objective provenance ---------------------------------------------------

@pytest.mark.parametrize('raw,expected', [
    ('O01', provenance.PERMANENT_OBJECTIVE),
    ('O06', provenance.PERMANENT_OBJECTIVE),
    ('O1', provenance.PERMANENT_OBJECTIVE),   # legacy spelling
    ('O6', provenance.PERMANENT_OBJECTIVE),
    ('AO01', provenance.APPROVED_ADDITIONAL_OBJECTIVE),
    ('AO07', provenance.APPROVED_ADDITIONAL_OBJECTIVE),
    (PROPOSAL, provenance.PROPOSAL_REFERENCE),
    ('O7', provenance.UNRESOLVED_OBJECTIVE),
    ('', provenance.UNRESOLVED_OBJECTIVE),
    (None, provenance.UNRESOLVED_OBJECTIVE),
    ('garbage', provenance.UNRESOLVED_OBJECTIVE),
])
def test_objective_identity_is_classified_without_invention(raw, expected):
    assert provenance.objective_provenance(raw) == expected


def test_no_additional_objective_is_classified_permanent():
    from sitewise.project1 import objective_identity

    for additional in objective_identity.ADDITIONAL_IDS:
        assert provenance.objective_provenance(additional) \
            == provenance.APPROVED_ADDITIONAL_OBJECTIVE
    for permanent in objective_identity.CANONICAL_IDS:
        assert provenance.objective_provenance(permanent) \
            == provenance.PERMANENT_OBJECTIVE
    assert set(objective_identity.CANONICAL_IDS).isdisjoint(
        set(objective_identity.ADDITIONAL_IDS))


# -- question provenance ----------------------------------------------------

def test_release_wins_over_confirmation():
    assert provenance.question_provenance(
        question_id='Q01', released_ids={'Q01'}, confirmed_ids={'Q01'}) \
        == provenance.RELEASED_QUESTION


def test_confirmed_but_not_released_is_a_confirmed_question():
    assert provenance.question_provenance(
        question_id='v7:abc', released_ids={'Q01'}, confirmed_ids={'v7:abc'}) \
        == provenance.CONFIRMED_QUESTION


def test_identity_in_neither_registry_is_a_design_record():
    assert provenance.question_provenance(question_id='v7:ghost') \
        == provenance.RESEARCH_DESIGN_RECORD


def test_only_a_released_question_may_carry_respondent_evidence():
    assert provenance.may_carry_respondent_evidence(provenance.RELEASED_QUESTION)
    assert not provenance.may_carry_respondent_evidence(provenance.CONFIRMED_QUESTION)
    assert not provenance.may_carry_respondent_evidence(
        provenance.RESEARCH_DESIGN_RECORD)


# -- objective class counts -------------------------------------------------

def test_counts_separate_the_three_classes_without_a_fixed_total():
    counts = provenance.objective_class_counts(['O01', 'O02', 'AO01', PROPOSAL, 'O7'])
    assert counts['by_class'][provenance.PERMANENT_OBJECTIVE] == 2
    assert counts['by_class'][provenance.APPROVED_ADDITIONAL_OBJECTIVE] == 1
    assert counts['by_class'][provenance.PROPOSAL_REFERENCE] == 1
    assert counts['by_class'][provenance.UNRESOLVED_OBJECTIVE] == 1
    # The permanent size is a property of the catalogue, not of the input list.
    assert counts['permanent_catalogue_size'] == 6
    assert counts['permanent_present'] == 2


def test_two_spellings_of_one_objective_are_counted_once():
    # ``O01`` and its legacy spelling ``O1`` are the same objective; counting
    # them twice would overstate coverage.
    counts = provenance.objective_class_counts(['O01', 'O01', 'O1'])
    assert counts['by_class'][provenance.PERMANENT_OBJECTIVE] == 1
    assert len(counts['rows']) == 1
    assert counts['rows'][0]['canonical_objective_id'] == 'O01'


# -- build_inventory --------------------------------------------------------

MANIFEST = [
    {'id': 'Q03', 'stem': 'Third item', 'version': 'fixed-3', 'objective_id': 'O01'},
    {'id': 'v7:additional', 'wording': {'EN': 'Additional item'},
     'version': 'extra-1', 'objective_id': 'AO03', 'validation': {'type': 'single_select'}},
    {'id': 'Q01', 'stem': 'First item', 'version': 'fixed-1', 'objective_id': 'O01'},
]


def test_released_inventory_follows_release_order_and_is_all_released():
    measured = [{'question_id': qid, 'state': 'NOT_SHOWN'}
                for qid in ('Q01', 'Q03', 'v7:additional')]
    inv = provenance.build_inventory(released_questions=MANIFEST, measured_rows=measured)
    assert [r['question_id'] for r in inv['released_questions']] \
        == ['Q03', 'v7:additional', 'Q01']
    assert all(r['provenance'] == provenance.RELEASED_QUESTION
               for r in inv['released_questions'])
    assert all(r['respondent_evidence'] is True for r in inv['released_questions'])
    assert inv['released_count'] == 3
    assert inv['by_question_provenance'][provenance.RELEASED_QUESTION] == 3
    assert inv['respondent_evidence_count'] == 3


def test_released_inventory_keeps_permanent_and_additional_objectives_apart():
    inv = provenance.build_inventory(
        released_questions=MANIFEST,
        measured_rows=[{'question_id': q['id']} for q in MANIFEST])
    classes = inv['released_objective_provenance']['by_class']
    # Two released questions (Q03, Q01) serve one permanent objective (O01);
    # the count is of objectives, not of questions, so it is one.
    assert classes[provenance.PERMANENT_OBJECTIVE] == 1
    assert classes[provenance.APPROVED_ADDITIONAL_OBJECTIVE] == 1  # v7 -> AO03
    assert inv['released_objective_provenance']['permanent_catalogue_size'] == 6


def test_design_records_are_listed_apart_and_never_become_respondent_evidence():
    design = [{'candidate_id': 'v7:design', 'objective_id': 'AO01'}]
    inv = provenance.build_inventory(
        released_questions=MANIFEST, measured_rows=[], design_records=design)
    assert inv['design_record_count'] == 1
    assert inv['design_records'][0]['provenance'] == provenance.RESEARCH_DESIGN_RECORD
    assert inv['design_records'][0]['respondent_evidence'] is False
    assert inv['design_records'][0]['objective_provenance'] \
        == provenance.APPROVED_ADDITIONAL_OBJECTIVE
    assert inv['released_count'] == 3


def test_a_design_record_reusing_a_released_identity_is_not_shown_as_design():
    design = [{'candidate_id': 'Q01', 'objective_id': 'O01'}]
    inv = provenance.build_inventory(released_questions=MANIFEST, design_records=design)
    assert inv['design_record_count'] == 0


def test_inventory_does_not_assume_one_question_per_objective():
    manifest = [
        {'id': 'Q01', 'stem': 'a', 'version': 'v1', 'objective_id': 'O02'},
        {'id': 'Q02', 'stem': 'b', 'version': 'v1', 'objective_id': 'O02'},
        {'id': 'Q03', 'stem': 'c', 'version': 'v1', 'objective_id': 'O02'},
    ]
    inv = provenance.build_inventory(released_questions=manifest)
    assert inv['released_count'] == 3


# -- questionnaire stability (Stage 4 immutability) -------------------------

PUBLISHED = [
    {'id': 'Q01', 'version': 'rel-1'},
    {'id': 'v7:a', 'version': 'rel-1'},
]


def test_stability_is_true_only_for_an_exact_reproduction():
    result = provenance.questionnaire_stability(
        PUBLISHED, [{'id': 'Q01', 'version': 'rel-1'}, {'id': 'v7:a', 'version': 'rel-1'}])
    assert result['stable'] is True
    assert result['code'] is None
    assert result['added'] == [] and result['removed'] == [] and result['replaced'] == []


def test_a_later_revision_that_changes_the_questionnaire_is_reported_not_silent():
    result = provenance.questionnaire_stability(
        PUBLISHED,
        [{'id': 'Q01', 'version': 'rel-2'},      # replaced
         {'id': 'v7:b', 'version': 'rel-1'}])    # added; v7:a removed
    assert result['stable'] is False
    assert result['code'] == 'QUESTIONNAIRE_CHANGED_AFTER_PUBLICATION'
    assert result['replaced'] == ['Q01']
    assert result['added'] == ['v7:b']
    assert result['removed'] == ['v7:a']


def test_missing_registries_are_named_states_not_stability():
    assert provenance.questionnaire_stability([], PUBLISHED)['code'] \
        == 'NO_PUBLISHED_QUESTIONNAIRE'
    assert provenance.questionnaire_stability(PUBLISHED, [])['code'] \
        == 'NO_CURRENT_QUESTIONNAIRE'


def test_a_confirmed_pool_without_versions_is_not_accused_of_replacement():
    # A design record may carry no question version. That is unverifiable, not a
    # change: the identity set still matches, so the questionnaire is stable.
    result = provenance.questionnaire_stability(
        PUBLISHED, [{'id': 'Q01'}, {'id': 'v7:a'}])
    assert result['stable'] is True
    assert result['replaced'] == []


def test_a_dropped_identity_is_still_detected_without_versions():
    result = provenance.questionnaire_stability(
        PUBLISHED, [{'id': 'Q01'}, {'id': 'v7:other'}])
    assert result['stable'] is False
    assert result['removed'] == ['v7:a']
    assert result['added'] == ['v7:other']


# -- Section 06 integration -------------------------------------------------

def test_summarise_additional_separates_permanent_proposal_and_design():
    raw = {
        'status': 'AVAILABLE',
        'objectives': [
            {'objective_id': 'O01', 'research_objective': 'Concept Interest',
             'review_state': 'APPROVED'},
            {'objective_id': PROPOSAL, 'research_objective': 'unspecified',
             'review_state': 'APPROVED'},
        ],
        'items': [
            {'candidate_id': 'v7:design', 'objective_id': 'O01',
             'review_decision': 'APPROVE_FOR_REVIEW', 'structural_status': 'VALIDATED',
             'measurement_state': 'UNMEASURED', 'objective_admission_id': None,
             'fielding_authorized': False},
        ],
    }
    summary = summarise_additional(raw)
    counts = summary['counts']
    # The old body counted both objectives as "admitted" via a
    # startswith('proposal:') test. They are counted apart now.
    assert counts['objectives'] == 2
    assert counts['objectives_permanent'] == 1
    assert counts['objectives_additional_admitted'] == 0
    assert counts['proposal_references'] == 1
    assert 'objectives_admitted' not in counts
    # The design record is labelled, and carries no respondent evidence.
    item = summary['items'][0]
    assert item['provenance'] == provenance.RESEARCH_DESIGN_RECORD
    assert item['respondent_evidence'] is False
    assert summary['objective_provenance']['by_class'][provenance.PERMANENT_OBJECTIVE] == 1


def test_summarise_additional_marks_a_released_item_as_released():
    raw = {
        'status': 'AVAILABLE',
        'objectives': [],
        'items': [
            {'candidate_id': 'v7:live', 'objective_id': 'O03',
             'review_decision': 'APPROVE_FOR_REVIEW', 'structural_status': 'VALIDATED',
             'measurement_state': 'MEASURED', 'objective_admission_id': 'adm-1',
             'fielding_authorized': True},
        ],
    }
    summary = summarise_additional(raw)
    item = summary['items'][0]
    assert item['provenance'] == provenance.RELEASED_QUESTION
    assert item['respondent_evidence'] is True
    assert summary['counts']['released_questions'] == 1
    assert summary['counts']['design_records'] == 1  # it is still one item


# -- decision register counts ----------------------------------------------

def test_decision_register_counts_objectives_by_provenance():
    counts = register._counts({
        'objectives': [
            {'verified': True, 'objective_provenance': provenance.PERMANENT_OBJECTIVE},
            {'verified': True, 'objective_provenance': provenance.PERMANENT_OBJECTIVE},
            {'verified': False,
             'objective_provenance': provenance.APPROVED_ADDITIONAL_OBJECTIVE},
        ],
        'proposals': [], 'admissions': [], 'questions': [],
    })
    assert counts['objectives'] == 3
    assert counts['objectives_permanent'] == 2
    assert counts['objectives_additional_admitted'] == 1
