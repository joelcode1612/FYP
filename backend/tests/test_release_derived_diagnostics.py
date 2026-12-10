"""Release-derived diagnostics: screening item and measurement inventory.

Two defects are covered here, both of which made a dynamic release read as a
legacy one:

* the eligibility cross-check assumed a fixed ``Q01`` screening slot, so a
  generated questionnaire reported every session as a missing screening answer;
* report readiness treated one snapshot for one slot as a measured release.

Neither test touches a database: the statements are exercised through small
fakes, which is what these methods are written against.
"""
from sitewise.services.cq_collection_state_service import CollectionStateService


class _Mappings:
    def __init__(self, rows):
        self._rows = rows

    def one(self):
        return self._rows[0]

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return _Mappings(self._rows)


class _Conn:
    """Routes each statement to a canned result by a marker in its SQL."""

    def __init__(self, *, manifest=None, policy=None, inventory=None, cross=None):
        self.manifest = manifest
        self.policy = policy or {}
        self.inventory = inventory
        self.cross = cross
        self.calls = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params))
        if 'FROM cq_manifest_releases' in sql:
            return _Result([{'manifest_json': self.manifest, 'policy_json': self.policy}])
        if 'cq_question_assignments' in sql and 'LEFT JOIN latest' in sql:
            return _Result(self.inventory or [])
        if 'cq_effective_answers' in sql:
            return _Result([self.cross])
        return _Result([{'stored_eligible': 60, 'sessions': 60}])


def _service():
    return CollectionStateService(None)


def _campaign():
    return {'id': 'campaign-1', 'release_id': 'release-1'}


def _dynamic_manifest(purpose='EXPLORATION', extra=None):
    questions = [
        {'id': 'v7:aaa', 'question_purpose': purpose},
        {'id': 'v7:bbb', 'question_purpose': 'VALIDATION'},
    ]
    questions.extend(extra or [])
    return {'questions': questions}


def _design_with_screen_out(source='v7:aaa'):
    return {'confirmed_pool_transitions': {'design': {
        'questions': [{'question_id': 'v7:aaa'}, {'question_id': 'v7:bbb'}],
        'terminals': [
            {'terminal_id': 'POOL_COMPLETE', 'kind': 'NORMAL_COMPLETE'},
            {'terminal_id': 'SCREENED', 'kind': 'SCREEN_OUT'},
        ],
        'transitions': [
            {'source': source, 'destination': 'SCREENED'},
            {'source': 'v7:bbb', 'destination': 'POOL_COMPLETE'},
        ],
    }}}


def test_dynamic_release_without_screening_declares_no_slot():
    conn = _Conn(manifest=_dynamic_manifest())
    slot, basis = _service()._screening_slot(conn, 'release-1')
    assert slot is None
    assert basis == 'RELEASE_HAS_NO_SCREENING_ITEM'


def test_transition_design_screen_out_identifies_the_slot():
    conn = _Conn(manifest=_dynamic_manifest(), policy=_design_with_screen_out())
    slot, basis = _service()._screening_slot(conn, 'release-1')
    assert slot == 'v7:aaa'
    assert basis == 'TRANSITION_DESIGN_SCREEN_OUT'


def test_purpose_text_alone_never_creates_a_screening_item():
    """The release contract admits only VALIDATION/EXPLORATION as purposes."""
    conn = _Conn(manifest=_dynamic_manifest(purpose='SCREENING_GATE'))
    slot, basis = _service()._screening_slot(conn, 'release-1')
    assert slot is None
    assert basis == 'RELEASE_HAS_NO_SCREENING_ITEM'


def test_screen_out_terminal_without_a_source_is_an_independent_policy():
    policy = _design_with_screen_out()
    policy['confirmed_pool_transitions']['design']['transitions'] = [
        {'source': 'v7:bbb', 'destination': 'POOL_COMPLETE'}]
    conn = _Conn(manifest=_dynamic_manifest(), policy=policy)
    slot, basis = _service()._screening_slot(conn, 'release-1')
    assert slot is None
    assert basis == 'INDEPENDENT_QUALIFICATION_POLICY'


def test_legacy_release_still_uses_the_fixed_slot():
    manifest = {'questions': [{'id': 'Q01'}, {'id': 'Q02'}]}
    conn = _Conn(manifest=manifest)
    slot, basis = _service()._screening_slot(conn, 'release-1')
    assert slot == 'Q01'
    assert basis == 'LEGACY_FIXED_SLOT'


def test_cross_check_does_not_compare_when_no_screening_item_exists():
    conn = _Conn(manifest=_dynamic_manifest())
    out = _service()._eligibility_cross_check(conn, _campaign())
    assert out['applies'] is False
    assert out['screening_slot'] is None
    assert out['agrees'] is None
    assert out['stored_eligible'] == 60
    # The decisive assertion: no statement looked for a Q01 answer.
    assert not any('cq_effective_answers' in sql for sql, _ in conn.calls)


def test_cross_check_uses_the_release_slot_when_one_exists():
    conn = _Conn(
        manifest=_dynamic_manifest(),
        policy=_design_with_screen_out(),
        cross={
            'stored_eligible': 40, 'screening_substantive': 40,
            'screening_absent': 20, 'eligible_but_not_substantive': 0,
            'substantive_but_not_eligible': 0,
        },
    )
    out = _service()._eligibility_cross_check(conn, _campaign())
    assert out['applies'] is True
    assert out['screening_slot'] == 'v7:aaa'
    assert out['agrees'] is True
    params = [p for sql, p in conn.calls if 'cq_effective_answers' in sql][0]
    assert params['slot'] == 'v7:aaa'


def _inventory_rows(measured):
    rows = []
    for index in range(11):
        measured_here = index < measured
        rows.append({
            'slot_id': f'v7:{index}', 'question_id': f'v7:{index}',
            # The inventory query now selects the release version alongside the
            # snapshot's own version so a stale row can be told apart from a
            # current one; the fake mirrors the projection it feeds.
            'released_version': 'v1',
            'snapshot_version': 'v1' if measured_here else None,
            'snapshot_release': 'release' if measured_here else None,
            'snapshot_id': f'snap-{index}' if measured_here else None,
            'status': 'WITHHELD_NOT_AUTHORIZED' if measured_here else None,
            'authority': 'AUTHORITY_VERIFIED' if measured_here else None,
            'admitted': None,
            'fingerprint': 'a' * 64 if measured_here else None,
            'source_hash': 'b' * 64 if measured_here else None,
            'q': 60 if measured_here else None, 's': 60 if measured_here else None,
            'a': 60 if measured_here else None, 'v': 55 if measured_here else None,
            'cutoff': None,
        })
    return rows


def test_one_snapshot_does_not_make_a_release_measured():
    conn = _Conn(manifest=_dynamic_manifest(), inventory=_inventory_rows(1))
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['released_questions'] == 11
    assert out['inventoried_questions'] == 1
    assert out['complete'] is False
    assert len(out['unmeasured_questions']) == 10


def test_every_released_slot_inventoried_is_complete():
    conn = _Conn(manifest=_dynamic_manifest(), inventory=_inventory_rows(11))
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['complete'] is True
    assert out['unmeasured_questions'] == []


def test_release_with_no_questions_is_not_complete():
    conn = _Conn(manifest={'questions': []}, inventory=[])
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['released_questions'] == 0
    assert out['complete'] is False


def _one_slot(**overrides):
    row = dict(_inventory_rows(1)[0])
    row.update(overrides)
    return [row]


def test_a_stale_question_version_is_outdated_not_measured():
    # Same slot id, a version the release no longer ships: the row is not this
    # release's evidence, so it neither counts nor makes the release complete.
    conn = _Conn(inventory=_one_slot(snapshot_version='v0'))
    out = _service()._measurement_inventory(conn, _campaign())
    slot = out['slots'][0]
    assert slot['state'] == 'OUTDATED'
    assert slot['identity_matches_release'] is False
    assert out['outdated_questions'] == [slot['slot_id']]
    assert out['complete'] is False


def test_a_snapshot_without_integrity_is_failed_not_measured():
    conn = _Conn(inventory=_one_slot(fingerprint=None))
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['slots'][0]['state'] == 'MEASUREMENT_FAILED'
    assert out['slots'][0]['state_reason'] == 'SNAPSHOT_INTEGRITY_UNVERIFIED'
    assert out['drawable_questions'] == 0


def test_not_shown_and_not_estimable_are_explicit_outcomes():
    # Inventoried but not drawable: an adaptive questionnaire may legitimately
    # show nothing. That is a state, not a missing measurement.
    for status, expected in (('NOT_SHOWN', 'NOT_SHOWN'),
                             ('NOT_ESTIMABLE', 'NOT_ESTIMABLE')):
        conn = _Conn(inventory=_one_slot(status=status))
        out = _service()._measurement_inventory(conn, _campaign())
        assert out['slots'][0]['state'] == expected
        assert out['drawable_questions'] == 0
        assert out['by_state'][expected] == 1


def test_withheld_is_explicit_and_never_drawable():
    conn = _Conn(inventory=_one_slot(status='WITHHELD_NOT_AUTHORIZED'))
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['slots'][0]['state'] == 'WITHHELD'
    assert out['drawable_questions'] == 0


def test_a_verified_measurement_is_drawable_and_a_plain_one_is_measured():
    # ``status`` must be one the register does not treat as a held outcome, or
    # the withheld mapping wins first.
    conn = _Conn(inventory=_one_slot(status='MEASURED',
                                     authority='AUTHORITY_MEASUREMENT_AUTHORIZED'))
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['slots'][0]['state'] == 'MEASURED'
    assert out['authorized_questions'] == 0

    conn = _Conn(inventory=_one_slot(status='MEASURED', authority='AUTHORITY_VERIFIED'))
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['slots'][0]['state'] == 'VERIFIED'
    assert out['authorized_questions'] == 1
    assert out['drawable_questions'] == 1


def test_a_recorded_report_admission_outranks_a_verified_measurement():
    conn = _Conn(inventory=_one_slot(status='MEASURED',
                                     authority='AUTHORITY_VERIFIED',
                                     admitted='true'))
    out = _service()._measurement_inventory(conn, _campaign())
    assert out['slots'][0]['state'] == 'REPORT_ADMITTED'
    assert out['report_admitted_questions'] == 1


def test_the_inventory_join_carries_the_release_predicate():
    # The join must be on (slot_id, release_id). Joining on slot_id alone would
    # let a row from another release complete this one.
    conn = _Conn(inventory=_one_slot())
    _service()._measurement_inventory(conn, _campaign())
    sql = [s for s, _ in conn.calls if 'cq_question_assignments' in s][0]
    assert 'WHERE release_id = :rid' in sql


# -- real_reportable precision (CP-R00H #15) --------------------------------

def _stub_progress(svc, monkeypatch, *, scope, valid, target=10):
    """Drive ``_progress`` without a database by stubbing its four reads."""
    monkeypatch.setattr(svc, '_receipts', lambda c, cid: {
        '_valid_sessions': frozenset(), 'total_receipts': valid,
        'valid_receipts': valid, 'integrity_failures': 0,
        'receipts_for_non_submitted_sessions': 0,
        'sessions_with_multiple_receipts': 0, 'routing_replay_equality': True})
    monkeypatch.setattr(svc, '_counts', lambda c, cid, sessions: {
        'total_sessions': 20, 'distinct_respondents': 20, 'open_sessions': 0,
        'submitted_sessions': valid, 'valid_eligible_submitted_respondents': valid,
        'eligible_submitted_respondents': valid, 'screened_out_respondents': 0,
        'unresolved_respondents': 0, 'withdrawn_respondents': 0,
        'synthetic_sessions': 0, 'genuine_sessions': 20})
    monkeypatch.setattr(svc, '_ee01', lambda c, cid: {'qualified_sessions': valid})
    monkeypatch.setattr(svc, '_scope_of', lambda c, cid: scope)
    monkeypatch.setattr(svc, '_open_reasons', lambda c, cid: {})
    monkeypatch.setattr(svc, '_eligibility_cross_check', lambda c, camp: {'applies': False})
    monkeypatch.setattr(svc, '_measurement_inventory', lambda c, camp: {
        'released_questions': 11, 'inventoried_questions': 1,
        'unmeasured_questions': [], 'complete': False, 'authorized_questions': 0})
    return svc._progress(_Conn(), _campaign(), {'respondent_target': target})


def test_real_reportable_is_false_for_a_customer_research_campaign_with_no_responses(
        monkeypatch):
    # The earlier expression tested only the scope, so a real-research campaign
    # with nothing submitted still reported real_reportable True.
    out = _stub_progress(_service(), monkeypatch,
                         scope='CUSTOMER_RESEARCH', valid=0)
    assert out['real_reportable'] is False
    assert out['evidence_scope'] == 'CUSTOMER_RESEARCH'


def test_real_reportable_is_true_for_a_customer_research_campaign_with_responses(
        monkeypatch):
    out = _stub_progress(_service(), monkeypatch,
                         scope='CUSTOMER_RESEARCH', valid=12)
    assert out['real_reportable'] is True


def test_real_reportable_stays_false_for_a_developer_preview_with_responses(
        monkeypatch):
    out = _stub_progress(_service(), monkeypatch,
                         scope='SYNTHETIC_DEVELOPER_PREVIEW', valid=12)
    assert out['real_reportable'] is False
