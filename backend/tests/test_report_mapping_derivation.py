"""A released question's report section comes from the adopted objective contract.

F01. Charting required a ``REPORT_MAPPING`` authority event whose only producer
was the retired Stage 5 approval form, so the entrepreneur had to complete an
interface that no longer exists. The mapping is not a per-campaign decision: it
is the adopted objective-to-report contract, and each V7 question carries the
objective it was generated for.

The tests also pin the two refusals, because inventing an R-number for an
objective the contract leaves unmapped would be worse than holding it.
"""
import pytest

from sitewise.domain.cq_runtime import CqRefused
from sitewise.services import cq_production_authority as authority


def _release(questions, manifest_hash='a' * 64):
    return {'id': 'release-1', 'manifest_hash': manifest_hash,
            'manifest_json': {'questions': questions}, 'policy_json': {}}


def _question(qid='v7:aaa', version='v1', objective='O1'):
    return {'id': qid, 'version': version, 'objective_id': objective}


def test_objective_contract_supplies_the_section():
    out = authority.derived_report_mapping(
        _release([_question(objective='O1')]), question_id='v7:aaa', question_version='v1')
    assert out['policy_json']['report_sections'] == {'v7:aaa': ['R03']}
    assert out['policy_json']['version'] == authority.REPORT_MAPPING_DERIVED_VERSION
    assert out['event_id'].startswith('OBJECTIVE_REGISTRY:')
    assert out['derived'] is True


def test_padded_objective_id_resolves_against_the_registry():
    """The QG generator writes O01..O06; the registry keys O1..O6."""
    for padded, expected in (('O01', 'R03'), ('O02', 'R04'), ('O03', 'R05'), ('O05', 'R07')):
        out = authority.derived_report_mapping(
            _release([_question(objective=padded)]),
            question_id='v7:aaa', question_version='v1')
        assert out['policy_json']['report_sections']['v7:aaa'] == [expected]


def test_normalisation_does_not_invent_an_objective():
    for unknown in ('O07', 'O00', 'X01', ''):
        with pytest.raises(CqRefused):
            authority.derived_report_mapping(
                _release([_question(objective=unknown)]),
                question_id='v7:aaa', question_version='v1')


def test_normalisation_is_idempotent_for_registry_keys():
    assert authority.objective_registry_key('O1') == 'O1'
    assert authority.objective_registry_key('O01') == 'O1'
    assert authority.objective_registry_key(' o05 ') == 'O5'


def test_every_mapped_objective_resolves_to_a_canonical_section():
    from sitewise.project1 import objective_registry
    from sitewise.project1.chart_spec import CANONICAL_REPORT_SECTIONS
    for objective in objective_registry.OBJECTIVES:
        if not objective.report_section:
            continue
        out = authority.derived_report_mapping(
            _release([_question(objective=objective.objective_id)]),
            question_id='v7:aaa', question_version='v1')
        assert out['policy_json']['report_sections']['v7:aaa'] == [objective.report_section]
        assert objective.report_section in CANONICAL_REPORT_SECTIONS


def test_unmapped_objective_is_refused_not_invented():
    # O4 and O6 are declared without a report section by the contract itself.
    with pytest.raises(CqRefused) as exc:
        authority.derived_report_mapping(
            _release([_question(objective='O4')]), question_id='v7:aaa', question_version='v1')
    assert exc.value.code == 'CQ_REPORT_MAPPING_NOT_ESTABLISHED'


def test_unknown_objective_is_refused():
    with pytest.raises(CqRefused) as exc:
        authority.derived_report_mapping(
            _release([_question(objective='O99')]), question_id='v7:aaa', question_version='v1')
    assert exc.value.code == 'CQ_REPORT_MAPPING_NOT_ESTABLISHED'


def test_absent_objective_is_refused():
    with pytest.raises(CqRefused) as exc:
        authority.derived_report_mapping(
            _release([{'id': 'v7:aaa', 'version': 'v1'}]),
            question_id='v7:aaa', question_version='v1')
    assert exc.value.code == 'CQ_REPORT_MAPPING_NOT_ESTABLISHED'


def test_question_version_mismatch_is_refused():
    with pytest.raises(CqRefused) as exc:
        authority.derived_report_mapping(
            _release([_question(version='v2')]), question_id='v7:aaa', question_version='v1')
    assert exc.value.code == 'CQ_REPORT_MAPPING_BINDING_INVALID'


def test_unknown_question_is_refused():
    with pytest.raises(CqRefused) as exc:
        authority.derived_report_mapping(
            _release([_question(qid='v7:bbb')]), question_id='v7:aaa', question_version='v1')
    assert exc.value.code == 'CQ_REPORT_MAPPING_BINDING_INVALID'


def test_explicit_owner_mapping_is_preferred_over_derivation(monkeypatch):
    stored = {'event_id': 'event-1', 'policy_json': {
        'version': 'CQ_REPORT_MAPPING_V1',
        'question_versions': {'v7:aaa': 'v1'},
        'report_sections': {'v7:aaa': ['R09']}}}
    monkeypatch.setattr(authority, 'current', lambda *a, **k: stored)
    out = authority.require_report_mapping(
        object(), campaign_id='c1', release=_release([_question(objective='O1')]),
        question_id='v7:aaa', question_version='v1')
    assert out is stored
    assert out['policy_json']['report_sections']['v7:aaa'] == ['R09']


def test_missing_owner_mapping_falls_back_to_the_contract(monkeypatch):
    def absent(*_a, **_k):
        raise CqRefused('CQ_REPORT_MAPPING_AUTHORIZATION_REQUIRED', 409)
    monkeypatch.setattr(authority, 'current', absent)
    out = authority.require_report_mapping(
        object(), campaign_id='c1', release=_release([_question(objective='O2')]),
        question_id='v7:aaa', question_version='v1')
    assert out['derived'] is True
    assert out['policy_json']['report_sections'] == {'v7:aaa': ['R04']}


def test_a_non_authorization_refusal_is_not_swallowed(monkeypatch):
    def broken(*_a, **_k):
        raise CqRefused('CQ_RELEASE_AUTHORITY_BINDING_INVALID', 503)
    monkeypatch.setattr(authority, 'current', broken)
    with pytest.raises(CqRefused) as exc:
        authority.require_report_mapping(
            object(), campaign_id='c1', release=_release([_question()]),
            question_id='v7:aaa', question_version='v1')
    assert exc.value.code == 'CQ_RELEASE_AUTHORITY_BINDING_INVALID'
