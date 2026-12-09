"""The cumulative scope must never read a column that does not exist.

``superseded_by_question_id`` is a derived annotation, not a column on
``m2_qg_v7_questions``. Selecting it raised ``psycopg2.errors.UndefinedColumn``
and took the entire generation-status read down with it, so the retry dashboard
could not render at all. These tests pin the authoritative lineage predicate
without needing a database.
"""
from __future__ import annotations

from sitewise.services import qg_generation_scope as scope


class _Result:
    def __init__(self, rows=(), scalar=None):
        self._rows = list(rows)
        self._scalar = scalar

    def mappings(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class _Conn:
    """Records every statement; answers the lineage-adoption probe."""

    def __init__(self, *, lineage_adopted, rows=()):
        self.lineage_adopted = lineage_adopted
        self.statements = []
        self._rows = rows

    def execute(self, statement, parameters=None):
        sql = str(statement)
        self.statements.append(sql)
        if 'to_regclass' in sql:
            return _Result(scalar=self.lineage_adopted)
        return _Result(rows=self._rows)

    @property
    def persisted_sql(self):
        return next(s for s in self.statements if 'qg_authorization_id' in s)


_CAMPAIGN = {'campaign_id': 'c-1', 'ids': {'auth-1'}, 'summary': {}, 'plan': {},
             'results': []}


def test_scope_never_selects_the_phantom_superseded_column():
    conn = _Conn(lineage_adopted=True)
    scope._persisted_by_authorization(conn, [_CAMPAIGN])
    sql = conn.persisted_sql
    assert 'superseded_by_question_id' not in sql
    assert 'm2_qg_live_question_revisions' in sql


def test_supersession_is_read_from_the_lineage_table_not_a_column():
    conn = _Conn(lineage_adopted=True)
    scope._persisted_by_authorization(conn, [_CAMPAIGN])
    sql = conn.persisted_sql
    assert 'NOT EXISTS' in sql
    assert 'l.parent_question_id = q.question_row_id' in sql


def test_a_deployment_without_lineage_treats_nothing_as_superseded():
    conn = _Conn(lineage_adopted=False)
    scope._persisted_by_authorization(conn, [_CAMPAIGN])
    assert 'm2_qg_live_question_revisions' not in conn.persisted_sql


def test_no_authorized_campaign_short_circuits_without_a_query():
    conn = _Conn(lineage_adopted=True)
    assert scope._persisted_by_authorization(conn, [{'ids': set()}]) == {}
    assert conn.statements == []


def test_persisted_ids_are_grouped_by_authorization():
    rows = [{'authorization_id': 'auth-1', 'question_id': 'q-1'},
            {'authorization_id': 'auth-1', 'question_id': 'q-2'}]
    conn = _Conn(lineage_adopted=True, rows=rows)
    result = scope._persisted_by_authorization(conn, [_CAMPAIGN])
    assert result == {'auth-1': {'q-1', 'q-2'}}
