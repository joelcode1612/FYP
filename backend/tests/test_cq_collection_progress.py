"""Respondent-target counts must use valid completion receipts."""
from sitewise.services.cq_collection_state_service import CollectionStateService


class _Mappings:
    def __init__(self, row):
        self.row = row

    def one(self):
        return self.row


class _Result:
    def __init__(self, row=None, scalar=None):
        self._row = row
        self._scalar = scalar

    def mappings(self):
        return _Mappings(self._row)

    def scalar(self):
        return self._scalar


class _Connection:
    def __init__(self, first_row, valid_count):
        self.first_row = first_row
        self.valid_count = valid_count
        self.calls = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params))
        if 'count(DISTINCT s.respondent_user_id)' in sql and 'valid_ids' in sql:
            return _Result(scalar=self.valid_count)
        return _Result(row=self.first_row)


def test_counts_intersect_eligible_submissions_with_valid_receipts():
    conn = _Connection(
        {
            'total_sessions': 4,
            'distinct_respondents': 3,
            'open_sessions': 1,
            'submitted_sessions': 3,
            'withdrawn_respondents': 0,
            'eligible_submitted_respondents': 2,
            'screened_out_respondents': 1,
            'unresolved_respondents': 0,
            'synthetic_sessions': 0,
            'genuine_sessions': 4,
        },
        1,
    )
    out = CollectionStateService(None)._counts(
        conn, 'campaign-1', frozenset({'session-1', 'session-2'})
    )
    assert out['eligible_submitted_respondents'] == 2
    assert out['valid_eligible_submitted_respondents'] == 1
    assert set(conn.calls[-1][1]['valid_ids']) == {'session-1', 'session-2'}


def test_no_valid_receipts_means_no_progress(monkeypatch):
    service = CollectionStateService(None)
    monkeypatch.setattr(
        service,
        '_receipts',
        lambda _c, _cid: {
            '_valid_sessions': set(),
            'valid_receipts': 0,
            'total_receipts': 0,
            'integrity_failures': 0,
            'receipts_for_non_submitted_sessions': 0,
            'sessions_with_multiple_receipts': 0,
            'routing_replay_equality': 'NOT_REVERIFYING',
        },
    )
    monkeypatch.setattr(
        service,
        '_counts',
        lambda _c, _cid, _valid=None: {
            'valid_eligible_submitted_respondents': 0,
            'eligible_submitted_respondents': 2,
            'total_sessions': 2,
            'distinct_respondents': 2,
            'open_sessions': 0,
            'submitted_sessions': 2,
            'screened_out_respondents': 0,
            'unresolved_respondents': 0,
            'withdrawn_respondents': 0,
            'qualified_sessions_used_by_ee01': None,
            'valid_submission_receipts': 0,
            'receipt_integrity': {},
            'ee01': {},
            'open_session_reasons': {},
            'eligibility_cross_check': {},
            'evidence_scope': 'CUSTOMER_RESEARCH',
            'synthetic_sessions': 0,
            'genuine_sessions': 2,
            'real_reportable': True,
        },
    )
    monkeypatch.setattr(service, '_ee01', lambda _c, _cid: {'qualified_sessions': None})
    monkeypatch.setattr(service, '_scope_of', lambda _c, _cid: 'CUSTOMER_RESEARCH')
    monkeypatch.setattr(service, '_open_reasons', lambda _c, _cid: {})
    monkeypatch.setattr(service, '_eligibility_cross_check', lambda _c, _campaign: {})
    monkeypatch.setattr(
        service, '_measurement_inventory',
        lambda _c, _campaign: {'complete': False, 'released_questions': 0,
                               'inventoried_questions': 0, 'unmeasured_questions': []},
    )
    progress = service._progress(
        object(),
        {'id': 'campaign-1', 'release_id': 'release-1'},
        {'respondent_target': 3, 'lifecycle_state': 'OPEN'},
    )
    assert progress['eligible_submitted_respondents'] == 0
    assert progress['eligible_submitted_respondents_before_receipt_check'] == 2
    assert progress['remaining_respondents'] == 3
    assert progress['progress_percent'] == 0.0
    assert progress['operational_target_reached'] is False
