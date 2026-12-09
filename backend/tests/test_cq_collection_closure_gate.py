"""End Collection must refuse new respondents at the session-creation boundary.

The gate is ``public.cq_collection_closed(uuid)``, a SECURITY DEFINER predicate
consulted inside ``PostgresCqStore.create_session`` after the campaign's shared
advisory lock is taken. These tests pin the three properties that make the
closure real:

* a respondent with no session is refused once the campaign is closed;
* a respondent who already has a session is admitted without consulting the
  predicate, which is what ``LEAVE_OPEN`` continuation depends on;
* the shared advisory lock is the first statement, so a concurrent closure
  (which takes the same key exclusively) cannot be overtaken.
"""
from uuid import uuid4

import pytest

from sitewise.domain.cq_runtime import CqRefused
from sitewise.repositories.cq_repository import CqUnit


class _Mappings:
    def __init__(self, row):
        self.row = row

    def first(self):
        return self.row


class _Result:
    def __init__(self, row=None, scalar=None):
        self._row = row
        self._scalar = scalar

    def mappings(self):
        return _Mappings(self._row)

    def scalar(self):
        return self._scalar


class _Session:
    """Enough of a SQLAlchemy session for the one method under test."""

    def __init__(self, *, closed, existing=None):
        self.closed = closed
        self.existing = existing
        self.calls = []
        self.inserted = None

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append(sql)
        if 'pg_advisory_xact_lock_shared' in sql:
            return _Result()
        if 'cq_collection_closed' in sql:
            return _Result(scalar=self.closed)
        if 'INSERT INTO cq_sessions' in sql:
            # The row travels as bound values on the compiled statement, not as
            # a params dict, so read it back the way the driver would.
            self.inserted = dict(statement.compile().params)
            return _Result()
        if 'FROM cq_sessions' in sql:
            if self.inserted is not None:
                return _Result(row=self.inserted)
            return _Result(row=self.existing)
        raise AssertionError('unexpected statement: ' + sql[:120])

    def begin_nested(self):
        class _Savepoint:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *exc):
                return False

        return _Savepoint()


def _unit(session):
    """The transaction-scoped unit the service actually calls."""
    return CqUnit(session)


CAMPAIGN = {'id': uuid4(), 'release_id': uuid4()}


def test_closed_campaign_refuses_a_respondent_who_never_started():
    session = _Session(closed=True)
    with pytest.raises(CqRefused) as caught:
        _unit(session).create_session(CAMPAIGN, uuid4(), 'EN')
    assert caught.value.code == 'CQ_COLLECTION_CLOSED'
    assert caught.value.status == 409
    assert session.inserted is None


def test_existing_session_is_returned_before_the_closure_predicate():
    existing = {'id': uuid4(), 'campaign_id': CAMPAIGN['id'], 'state': 'ACTIVE',
                'revision': 3, 'locale': 'EN', 'consented': True}
    session = _Session(closed=True, existing=existing)
    out = _unit(session).create_session(CAMPAIGN, uuid4(), 'EN')
    assert out['id'] == existing['id']
    # The predicate is never consulted: an in-progress respondent continues
    # under LEAVE_OPEN even though the campaign is closed.
    assert not any('cq_collection_closed' in sql for sql in session.calls)


def test_open_campaign_admits_a_new_session():
    session = _Session(closed=False)
    actor = uuid4()
    out = _unit(session).create_session(CAMPAIGN, actor, 'EN')
    assert out['respondent_user_id'] == actor
    assert out['state'] == 'ACTIVE'
    assert any('cq_collection_closed' in sql for sql in session.calls)


def test_shared_lock_is_taken_before_any_read_or_predicate():
    session = _Session(closed=False)
    _unit(session).create_session(CAMPAIGN, uuid4(), 'EN')
    assert 'pg_advisory_xact_lock_shared' in session.calls[0]
    # ... and before the predicate that decides admission.
    predicate_at = next(i for i, sql in enumerate(session.calls)
                        if 'cq_collection_closed' in sql)
    assert predicate_at > 0
