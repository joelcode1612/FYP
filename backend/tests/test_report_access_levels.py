"""Report access and disclosure are five separate levels, not one gate.

CP-R03 §5.1. The defect these pin is a conflation: `view_report_available` used
to require every released question to be measured, so one unmeasured question
closed a document whose other sections were perfectly readable. The correction
splits the answer into:

1. may the entrepreneur open the report,
2. is any measurement available,
3. may a descriptive distribution be drawn,
4. may an analytical finding be disclosed,
5. is a business recommendation supported.

Access never implies 3, 4 or 5. Nothing here weakens a safeguard: level 1 still
requires the saved respondent target, an accepted snapshot and non-preview
evidence, and level 3 and 4 still require measurement authority.

The service's SQL is stubbed rather than mocked away: the four private reads are
replaced with fixed values and the two remaining queries return fixed rows, so
the level logic under test is the real one.
"""
from __future__ import annotations

import contextlib

import pytest

from sitewise.services.cq_collection_state_service import CollectionStateService


class _Result:
    def __init__(self, mapping=None, first=None):
        self._mapping = mapping
        self._first = first

    def mappings(self):
        return self

    def one(self):
        return self._mapping

    def first(self):
        return self._first


class _Conn:
    """Answers only the two queries `report_eligibility` still runs."""

    def __init__(self, authority, gaps, readback_status):
        self.authority = authority
        self.gaps = gaps
        self.readback_status = readback_status

    def execute(self, sql, params=None):
        text = str(sql)
        if 'ee01_measurement_snapshots' in text:
            return _Result(mapping={'metadata_json': {
                'authority': self.authority,
                'scientific_gaps': self.gaps}})
        if 'ee01_report_readbacks' in text:
            return _Result(first=({'status': self.readback_status}
                                  if self.readback_status else None))
        raise AssertionError(f'unexpected query: {text[:80]}')


def _service(*, inventory, target_reached, readback_status='REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE',
             reportable_scope=True, authority='AUTHORITY_MEASUREMENT_AUTHORIZED',
             gaps=('POPULATION_MEMBERSHIP_NOT_VERIFIED',)):
    service = CollectionStateService(engine=None)
    conn = _Conn(authority, list(gaps), readback_status)

    @contextlib.contextmanager
    def connection(actor):
        yield conn

    progress = {
        'ee01': {'reason': None, 'snapshot_id': 'snap-1', 'slot_id': 'v7:a',
                 'cutoff': None, 'qualified_sessions': 12, 'status': 'MEASURED'},
        'respondent_target': 10,
        'eligible_submitted_respondents': 12 if target_reached else 3,
        'operational_target_reached': target_reached,
        'remaining_respondents': 0 if target_reached else 7,
        'real_reportable': reportable_scope,
        'evidence_scope': 'SYNTHETIC_TEST' if not reportable_scope else 'PRODUCTION',
    }
    service.connection = connection
    service._campaign = lambda c, actor, assessment_id: {
        'id': 'campaign-1', 'release_id': 'release-1'}
    service._state = lambda c, campaign_id: None
    service._progress = lambda c, campaign, state: progress
    service._measurement_inventory = lambda c, campaign: dict(inventory)
    return service


PARTIAL = {
    'released_questions': 3,
    'inventoried_questions': 2,
    'authorized_questions': 0,
    'unmeasured_questions': ['v7:c'],
    'complete': False,
    'slots': [],
}
ACCEPTED = dict(PARTIAL, authorized_questions=2)
NOTHING_MEASURED = dict(PARTIAL, inventoried_questions=0,
                        unmeasured_questions=['v7:a', 'v7:b', 'v7:c'])


def test_partial_measurement_opens_the_report_with_a_limitation():
    eligibility = _service(inventory=PARTIAL, target_reached=True).report_eligibility(
        'owner', 'assessment')
    # Two of three questions measured: readable, not complete.
    assert eligibility['report_access'] is True
    assert eligibility['view_report_available'] is True
    assert eligibility['measurement_available'] is True
    # No measurement authority, so nothing may be drawn or disclosed.
    assert eligibility['chart_disclosure'] is False
    assert eligibility['finding_disclosure'] is False
    assert eligibility['recommendation_support'] is False
    # The incompleteness is a limitation, never an access blocker.
    assert 'MEASUREMENT_NOT_COMPUTED' in eligibility['limitations']
    assert 'MEASUREMENT_NOT_COMPUTED' not in eligibility['reasons']


def test_access_never_implies_disclosure():
    eligibility = _service(inventory=PARTIAL, target_reached=True).report_eligibility(
        'owner', 'assessment')
    assert eligibility['report_access'] is True
    assert eligibility['chart_disclosure'] is False
    assert eligibility['concepts']['chart_disclosure']['reason'] == (
        'SCIENTIFIC_AUTHORITY_UNVERIFIED')


def test_measurement_authority_enables_charts_and_findings_but_not_recommendations():
    eligibility = _service(inventory=ACCEPTED, target_reached=True).report_eligibility(
        'owner', 'assessment')
    assert eligibility['chart_disclosure'] is True
    assert eligibility['finding_disclosure'] is True
    # A10 admits descriptive claims only; no recommendation is ever supported.
    assert eligibility['recommendation_support'] is False
    assert eligibility['concepts']['recommendation_support']['reason'] == (
        'NO_ADMITTED_RECOMMENDATION_EVIDENCE')


def test_unmet_target_still_closes_the_report_and_every_level():
    eligibility = _service(inventory=ACCEPTED, target_reached=False).report_eligibility(
        'owner', 'assessment')
    assert eligibility['report_access'] is False
    assert eligibility['view_report_available'] is False
    assert eligibility['chart_disclosure'] is False
    assert eligibility['finding_disclosure'] is False
    assert eligibility['reasons'][0] == 'COLLECTION_TARGET_NOT_REACHED'


def test_no_measurement_at_all_does_not_open_the_report():
    eligibility = _service(inventory=NOTHING_MEASURED, target_reached=True).report_eligibility(
        'owner', 'assessment')
    assert eligibility['measurement_available'] is False
    assert eligibility['report_access'] is False


def test_developer_preview_evidence_still_cannot_be_opened():
    eligibility = _service(inventory=ACCEPTED, target_reached=True,
                           reportable_scope=False).report_eligibility(
        'owner', 'assessment')
    assert eligibility['report_access'] is False
    assert 'DEVELOPER_PREVIEW_EVIDENCE_NOT_REPORTABLE' in eligibility['reasons']


def test_missing_report_context_still_closes_the_report():
    eligibility = _service(inventory=ACCEPTED, target_reached=True,
                           readback_status=None).report_eligibility(
        'owner', 'assessment')
    assert eligibility['report_access'] is False
    assert 'REPORT_CONTEXT_UNAVAILABLE' in eligibility['reasons']


def test_collection_closure_is_never_required():
    eligibility = _service(inventory=ACCEPTED, target_reached=True).report_eligibility(
        'owner', 'assessment')
    assert eligibility['collection_closure_required'] is False
    assert eligibility['concepts']['collection_closed']['value'] is False


def test_the_five_levels_are_all_present_and_boolean():
    eligibility = _service(inventory=ACCEPTED, target_reached=True).report_eligibility(
        'owner', 'assessment')
    for key in ('report_access', 'measurement_available', 'chart_disclosure',
                'finding_disclosure', 'recommendation_support'):
        assert isinstance(eligibility[key], bool), key
        assert key in eligibility['concepts'], key
