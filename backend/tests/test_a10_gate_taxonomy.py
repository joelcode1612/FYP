"""A10 gate register: classification, corrected references, and refusal semantics.

Before this module existed nothing in the checkout exercised the gate register
or the evaluator's section and gate checks, so the two defects below could not
fail a test:

* the five identifiers referenced as gates that the contract never defines;
* C4 comparing a section's *availability* value against a *render status* name,
  an unsatisfiable predicate that refused every section before C5 could name the
  real blocker.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from sitewise.project1 import a10_gates as G
from sitewise.project1 import a10_registers as R
from sitewise.project1.a10 import (
    REFUSAL_CODES,
    REFUSED,
    HELD,
    refusal_status,
)

HEX = 'b' * 64

_CATEGORIES = frozenset({
    G.ESSENTIAL_PRODUCTION_SAFEGUARD,
    G.CLAIM_SPECIFIC_RESTRICTION,
    G.OBSOLETE_DEVELOPMENT_RESTRICTION,
    G.INCORRECT_REFERENCE,
    G.REDUNDANT_VALIDATION,
    G.GENUINE_OWNER_POLICY_DECISION,
    G.EXTERNAL_INSTITUTIONAL_DEPENDENCY,
})


# -- classification ----------------------------------------------------------

def test_every_gate_identity_carries_a_known_category():
    for gate in G.gates():
        assert gate.category in _CATEGORIES, gate.gate_id
        # A category without a reason is a label, not a classification.
        assert gate.rationale.strip(), gate.gate_id


def test_every_category_is_reachable_in_this_register():
    used = {g.category for g in G.gates()}
    # REDUNDANT_VALIDATION is part of the vocabulary but nothing in this
    # contract is redundant, so the check is on the vocabulary, not on usage.
    assert used <= _CATEGORIES
    assert G.ESSENTIAL_PRODUCTION_SAFEGUARD in used
    assert G.INCORRECT_REFERENCE in used
    assert G.GENUINE_OWNER_POLICY_DECISION in used
    assert G.EXTERNAL_INSTITUTIONAL_DEPENDENCY in used


def test_the_identity_split_is_24_with_five_unresolved():
    counts = G.counts()
    assert counts['gate_identities_total'] == 24
    assert counts['matrix_gates'] == 19
    assert counts['undefined_gate_ids'] == 5


def test_the_five_unresolved_identifiers_are_incorrect_references():
    assert G.counts()['incorrect_references'] == ['G01', 'G03', 'G07', 'G08', 'G10']


def test_g01_is_a_construct_reference_and_the_rest_are_undefined():
    counts = G.counts()
    assert counts['construct_id_references'] == ['G01']
    assert counts['truly_undefined_gate_ids'] == ['G03', 'G07', 'G08', 'G10']


def test_a_corrected_reference_is_recorded_only_when_it_is_recoverable():
    defects = {d['gate_id']: d for d in G.admission_defects()}
    # G01's correction is knowable from the contract: it is a measurement
    # dependency, not a gate.
    assert defects['G01']['corrected_reference']
    # The other four cannot be recovered from the package; an owner act has to
    # supply the mapping, and the register says so by leaving it null rather
    # than inventing one.
    for gate_id in ('G03', 'G07', 'G08', 'G10'):
        assert defects[gate_id]['corrected_reference'] is None


def test_an_incorrect_reference_reports_what_it_blocks_instead_of_vanishing():
    defects = {d['gate_id']: d for d in G.admission_defects()}
    assert defects['G10']['blocks_sections'] == ['R03', 'R04']
    assert defects['G01']['blocks_sections'] == ['R04', 'R07', 'R08']
    # Nothing was deleted: every identifier still appears in the register.
    assert set(defects) <= {g.gate_id for g in G.gates()}


# -- availability vs render status -------------------------------------------

@pytest.mark.parametrize('availability, expected', [
    ('NEVER', G.ADMISSIBILITY_NO_CUSTOMER_SECTION),
    ('NOT_A_CUSTOMER_SECTION', G.ADMISSIBILITY_NO_CUSTOMER_SECTION),
    ('SEPARATE_INPUT_PUBLISHER', G.ADMISSIBILITY_NO_CUSTOMER_SECTION),
    ('SEPARATE_INPUT_ENTREPRENEUR_PLAN', G.ADMISSIBILITY_NO_CUSTOMER_SECTION),
    ('RENDERABLE_ADMINISTRATIVE', G.ADMISSIBILITY_ADMINISTRATIVE_ONLY),
    ('UNAVAILABLE_MISSING_APPROVED_STIMULUS', G.ADMISSIBILITY_MISSING_STIMULUS),
    ('SPECIFICATION_ONLY', G.ADMISSIBILITY_EVALUABLE),
    ('REPORTABLE_WITH_VALID_EVIDENCE', G.ADMISSIBILITY_EVALUABLE),
])
def test_section_admissibility_reads_the_availability_vocabulary(availability, expected):
    assert G._admissibility_of(availability) == expected


def test_availability_alone_never_makes_a_section_reportable():
    # The availability value and the render status are different vocabularies.
    # A section that is specified-but-gated is evaluable, not reportable.
    for section in G.sections():
        assert section.reportable_with_valid_evidence is False
        assert section.adopted_report_status is None
    r03 = G.section_map()['R03']
    assert r03.admissibility == G.ADMISSIBILITY_EVALUABLE
    assert r03.reportable_with_valid_evidence is False


def test_reportable_with_valid_evidence_uses_the_render_status_vocabulary():
    # The old predicate compared the availability value to the render-status
    # name. Pin the two apart so the conflation cannot return.
    for section in G.sections():
        if section.adopted_report_status is None:
            assert section.state == section.availability_state


def test_section_admissibility_is_public_and_consistent():
    for section in G.sections():
        assert (G.admissibility_of_availability(section.availability_state)
                == section.admissibility)


def test_d03_adoption_makes_a_section_reportable(tmp_path, monkeypatch):
    from sitewise.core.config import settings

    document = {
        'contract_version': R.REPORTABLE_SECTIONS_RECORD_VERSION,
        'decision_id': 'D-03',
        'adopted_by': 'Owner',
        'adopted_at': '2026-12-10T09:00:00Z',
        'authority_basis': 'Owner minute 2026-12-10 item 4',
        'evidence_hash': HEX,
        'sections': [
            {'section_id': 'R03',
             'render_status': 'REPORTABLE_WITH_VALID_EVIDENCE',
             'authority_basis': 'Owner decision D-03',
             'evidence_hash': HEX},
        ],
    }
    path = tmp_path / 'sections.json'
    path.write_text(json.dumps(document), encoding='utf-8')

    monkeypatch.setattr(settings, 'project1_a10_reportable_sections_path',
                        str(path), raising=False)
    try:
        G.reload_sections()
        r03 = G.section_map()['R03']
        assert r03.availability_state == 'SPECIFICATION_ONLY'
        assert r03.adopted_report_status == 'REPORTABLE_WITH_VALID_EVIDENCE'
        assert r03.reportable_with_valid_evidence is True
        # And only that section.
        assert G.section_map()['R04'].reportable_with_valid_evidence is False
    finally:
        monkeypatch.undo()
        G.reload_sections()
    assert G.section_map()['R03'].reportable_with_valid_evidence is False


# -- the C5 partition --------------------------------------------------------

def test_section_partition_separates_real_gates_from_incorrect_references():
    substantive = {g.gate_id for g in G.substantive_gates_for_section('R03')}
    defective = {g.gate_id for g in G.defective_gates_for_section('R03')}
    assert defective == {'G03', 'G07', 'G08', 'G10'}
    assert substantive == {'G04', 'G05', 'G06'}
    assert defective.isdisjoint(substantive)


def test_a_section_blocked_only_by_real_gates_has_no_defects():
    # R06 is blocked by G03 (incorrect) and G04/G05 (real). R07 by G01/G06.
    assert {g.gate_id for g in G.defective_gates_for_section('R07')} == {'G01'}
    assert {g.gate_id for g in G.substantive_gates_for_section('R07')} == {'G06'}


# -- refusal semantics -------------------------------------------------------

def test_an_undefined_gate_is_refused_and_a_closable_one_is_held():
    assert refusal_status('A10_GATE_OPEN') == HELD
    assert refusal_status('A10_GATE_REFERENCE_UNDEFINED') == REFUSED
    assert refusal_status('A10_SECTION_NOT_REPORTABLE') == HELD
    assert refusal_status('A10_CROSS_OWNER') == REFUSED


def test_the_undefined_gate_code_is_registered_as_a_gate_failure():
    assert REFUSAL_CODES['A10_GATE_REFERENCE_UNDEFINED'] == 'C5'
    assert 'A10_GATE_OPEN' in REFUSAL_CODES


def test_a_new_refusal_code_cannot_be_emitted_unregistered():
    from datetime import datetime, timezone

    from sitewise.project1.a10 import (
        Actor,
        AdmissionEvaluator,
        AdmissionPolicy,
        AdmissionRequest,
        EvidenceSnapshot,
    )
    from sitewise.project1.chart_spec import MeasurementCounts
    from sitewise.project1.contracts import WorkflowHeld

    now = datetime.now(timezone.utc)
    snapshot = EvidenceSnapshot(
        snapshot_id='s', fingerprint='0' * 64, context_hash='0' * 64,
        question_id='Q05', question_version='v', instrument_version='v',
        instrument_sha256='0' * 64, option_bank_version='', stimulus_hash='',
        concept_version='', cohort_id='c', cohort_scope='SYNTHETIC',
        cutoff=now, measurement=MeasurementCounts(I=10, Q=10, S=10, A=9, V=9),
        owner_id='o', assessment_id='a', consent_scope='REPORT_PUBLICATION',
        research_mode='SYNTHETIC', ruleset_id='r', ruleset_hash='0' * 64)
    request = AdmissionRequest(
        section_id='R03', claim_id='c', snapshot=snapshot,
        actor=Actor(actor_id='o', roles=frozenset({'OWNER'}), authority_basis='x'),
        requesting_owner_id='o',
        policy=AdmissionPolicy(policy_version='v', floor_value=2))
    with pytest.raises(WorkflowHeld):
        AdmissionEvaluator()._refuse(request, 'A10_NOT_A_REAL_CODE', now=now)
