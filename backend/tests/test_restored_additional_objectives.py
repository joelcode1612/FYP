"""Approved additional objectives must reach Stage 4 from the restored decisions.

Pure: no DB, no provider, no server. The reader's SQL filter is covered by the
live probes; these tests pin the assembly rules that decide what Stage 4 shows.
"""
from __future__ import annotations

from sitewise.project1.qg_v7_input import _append_restored_additional


def _packet(readiness):
    return {'context_version': 'BCB-RESTORED-V3/1',
            'measurement_readiness': readiness,
            'restored_v3_inputs': {'property': {'address':'Synthetic test location'}, 'details': {'occasion':'Synthetic occasion'}}}


def _decision(objective_id, decision_id='dec-1'):
    return {'decision_id': decision_id, 'objective_id': objective_id,
            'finding_key': 'BP05', 'decision': 'APPROVED',
            'objective_catalogue_version': 'restored-v3-source/x',
            'assessment_revision': 44}


def _ready(objective_id, *, ready=True, relevant=True, status='', reason=''):
    return {'id': objective_id, 'ready': ready, 'relevant': relevant,
            'status': status, 'reason': reason}


def test_approved_ready_additional_objective_is_eligible():
    added, holds = _append_restored_additional(
        [], packet=_packet([_ready('AO03')]),
        justifications={'AO03': _decision('AO03')})
    assert [o.objective_id for o in added] == ['AO03']
    objective = added[0]
    assert objective.name == 'Accessibility Barriers'
    assert objective.justification_decision == 'APPROVED'
    assert objective.decision_ref == 'decision:dec-1'
    assert objective.measurement_ready is True
    assert objective.eligible() is True
    assert holds == {}


def test_approved_but_not_ready_objective_is_shown_with_its_reason():
    added, holds = _append_restored_additional(
        [], packet=_packet([_ready('AO04', ready=False,
                                   status='BACKLOG — offline review',
                                   reason='Specific alternatives not collected.')]),
        justifications={'AO04': _decision('AO04')})
    assert [o.objective_id for o in added] == ['AO04']
    assert added[0].eligible() is False
    assert 'BACKLOG' in holds['AO04']
    assert 'Specific alternatives' in holds['AO04']


def test_approved_but_not_relevant_objective_is_not_eligible():
    added, holds = _append_restored_additional(
        [], packet=_packet([_ready('AO01', ready=True, relevant=False,
                                   status='NOT TRIGGERED by demo rules')]),
        justifications={'AO01': _decision('AO01')})
    assert added[0].relevance == 'NOT_RELEVANT'
    assert added[0].eligible() is False
    assert 'NOT TRIGGERED' in holds['AO01']


def test_permanent_objectives_are_never_duplicated():
    class _Fixed:
        objective_id = 'O01'

    added, holds = _append_restored_additional(
        [_Fixed()], packet=_packet([_ready('O01')]),
        justifications={'O01': _decision('O01')})
    assert [o.objective_id for o in added] == ['O01']
    assert holds == {}


class _Result:
    def __init__(self, row):
        self._row = row

    def scalar_one(self):
        return self._row

    def mappings(self):
        return self

    def one_or_none(self):
        return self._row


class _StubConnection:
    """Returns the queued rows in order: context, then justification."""

    def __init__(self, *rows):
        self._rows = list(rows)

    def execute(self, _sql, _params=None):
        return _Result(self._rows.pop(0))


def test_authority_accepts_a_current_justification_decision(monkeypatch):
    from sitewise.services.qg_v7_generation import _authority

    conn = _StubConnection(
        {'context_id': 'ctx-1', 'packet_hash': 'packet-hash',
         'snapshot_digest': 'snapshot'},
        {'decision_id': 'decision-1', 'objective_id': 'AO03',
         'decision': 'APPROVED', 'context_packet_hash': 'packet-hash',
         'assessment_revision': 44, 'objective_catalogue_version': 'v1'},
    )
    monkeypatch.setattr('sitewise.project1.qg_v7_input._restored_justifications', lambda *a,**k: {'AO03': {'decision_id':'decision-1'}})
    authority = _authority(conn, assessment_id='a', confirmation_id='c',
                           revision=44, objective_id='AO03')
    assert authority['authority_basis'] == 'RESTORED_V3_JUSTIFICATION'
    assert authority['decision_id'] == 'decision-1'
    assert authority['context_packet_hash'] == 'packet-hash'
    assert authority['admission_id'] is None


def test_authority_refuses_an_approval_from_another_projection(monkeypatch):
    import pytest
    from sitewise.services.qg_v7_generation import QgV7Refused, _authority

    conn = _StubConnection(
        {'context_id': 'ctx-1', 'packet_hash': 'packet-hash',
         'snapshot_digest': 'snapshot'},
        {'decision_id': 'decision-1', 'objective_id': 'AO03',
         'decision': 'APPROVED', 'context_packet_hash': 'older-projection',
         'assessment_revision': 44, 'objective_catalogue_version': 'v1'},
    )
    monkeypatch.setattr('sitewise.project1.qg_v7_input._restored_justifications', lambda *a,**k: {})
    with pytest.raises(QgV7Refused) as refused:
        _authority(conn, assessment_id='a', confirmation_id='c',
                   revision=44, objective_id='AO03')
    assert refused.value.code == 'QG_V7_ADDITIONAL_APPROVAL_NOT_CURRENT'


def _card(reviewable=True, justification='just-1'):
    return {'id': 'BP05', 'map': 'AO03', 'reviewable': reviewable,
            'justification_sha256': justification}


def _old(*, confirmation='conf-old', context='ctx-old', justification='just-1',
         decision='APPROVED'):
    from sitewise.services.restored_v3_review import CATALOGUE_VERSION, SOURCE_SHA
    return {'decision': decision, 'confirmation_id': confirmation,
            'context_packet_hash': context, 'justification_sha256': justification,
            'objective_id': 'AO03', 'rules_source_sha256': SOURCE_SHA,
            'objective_catalogue_version': CATALOGUE_VERSION}


def test_decision_from_an_earlier_revision_is_revalidated_not_re_requested():
    from sitewise.services.restored_v3_review import decision_state

    state = decision_state(_card(), _old(),
                           confirmation_id='conf-new',
                           context_packet_hash='ctx-new')
    assert state['decision'] == 'APPROVED'
    assert state['decision_applicability'] == 'REVALIDATED'
    assert state['can_decide'] is False


def test_decision_taken_against_this_projection_is_current():
    from sitewise.services.restored_v3_review import decision_state

    state = decision_state(_card(), _old(confirmation='conf-new',
                                         context='ctx-new'),
                           confirmation_id='conf-new',
                           context_packet_hash='ctx-new')
    assert state['decision_applicability'] == 'CURRENT'
    assert state['can_decide'] is False


def test_changed_justification_keeps_the_historical_decision_without_reversal():
    from sitewise.services.restored_v3_review import decision_state

    old = _old()
    state = decision_state(_card(justification='just-2'), old,
                           confirmation_id='conf-new',
                           context_packet_hash='ctx-new')
    # The decision route refuses every second write on this finding, so the
    # GET must not advertise an approval/rejection control either. The recorded
    # decision stays visible, but only CURRENT/REVALIDATED are applicable to
    # Stage 4.
    assert state['decision'] == 'APPROVED'
    assert state['decision_receipt'] == old
    assert state['decision_applicability'] == 'REVALIDATION_REQUIRED'
    assert state['can_decide'] is False


def test_every_recorded_decision_is_final_in_the_get_contract():
    """GET authorization mirrors the POST's immutable-decision guard."""
    from sitewise.services.restored_v3_review import decision_state

    cases = [
        ('conf-new', 'ctx-new', 'just-1', 'just-1', 'CURRENT'),
        ('conf-old', 'ctx-old', 'just-1', 'just-1', 'REVALIDATED'),
        ('conf-new', 'ctx-new', 'just-1', 'just-2', 'REVALIDATION_REQUIRED'),
    ]
    for (confirmation, context, recorded_justification,
         current_justification, applicability) in cases:
        old = _old(confirmation=confirmation, context=context,
                   justification=recorded_justification)
        state = decision_state(_card(justification=current_justification), old,
                               confirmation_id='conf-new',
                               context_packet_hash='ctx-new')
        assert state['decision'] == 'APPROVED', applicability
        assert state['decision_receipt'] == old, applicability
        assert state['decision_applicability'] == applicability
        assert state['can_decide'] is False, applicability


def test_no_history_offers_a_first_decision():
    from sitewise.services.restored_v3_review import decision_state

    state = decision_state(_card(), None, confirmation_id='conf-new',
                           context_packet_hash='ctx-new')
    assert state['decision_applicability'] == 'NO_DECISION'
    assert state['can_decide'] is True


def test_stage4_still_consumes_only_current_or_revalidated_approvals(monkeypatch):
    """Recording a historical decision must not widen Stage 4 authority."""
    from sitewise.services.restored_v3_review import RestoredV3Review

    service = RestoredV3Review(object())
    review = {'findings': [
        {'id': 'BP05', 'decision': 'APPROVED',
         'decision_applicability': 'CURRENT'},
        {'id': 'BP06', 'decision': 'APPROVED',
         'decision_applicability': 'REVALIDATED'},
        {'id': 'BP07', 'decision': 'APPROVED',
         'decision_applicability': 'REVALIDATION_REQUIRED'},
        {'id': 'BP08', 'decision': 'REJECTED',
         'decision_applicability': 'CURRENT'},
    ]}
    monkeypatch.setattr(service, 'read', lambda *args: review)
    prepared = service.qg_preparation('assessment', 'owner')
    assert [f['id'] for f in prepared['approved_justifications']] == [
        'BP05', 'BP06']
    assert prepared['qg_execution_authorized'] is False


def test_authority_accepts_a_decision_revalidated_for_a_new_confirmation(monkeypatch):
    """The carried decision is authority at the new revision, without a re-approval."""
    from sitewise.services.qg_v7_generation import _authority

    conn = _StubConnection(
        {'context_id': 'ctx-1', 'packet_hash': 'packet-hash',
         'snapshot_digest': 'snapshot'}, {})
    monkeypatch.setattr('sitewise.project1.qg_v7_input._restored_justifications', lambda *a,**k: {'AO03': {'decision_id':'decision-from-rev-44'}})
    authority = _authority(conn, assessment_id='a', confirmation_id='confirmation-46',
                           revision=46, objective_id='AO03',
                           restored_decisions={'AO03': 'decision-from-rev-44'})
    assert authority['authority_basis'] == 'RESTORED_V3_JUSTIFICATION'
    assert authority['decision_id'] == 'decision-from-rev-44'
    assert authority['context_packet_hash'] == 'packet-hash'
