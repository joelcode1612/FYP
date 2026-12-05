"""Restricted connector regression tests; no database provisioning."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import SQLAlchemyError

from sitewise.db.research_reader_scope import bind_research_reader
from sitewise.domain.cq_runtime import CqRefused


class Result:
    def __init__(self, row):
        self.row = row

    def one(self):
        return self.row


class Connection:
    def __init__(self, login=('reader_login', False, False),
                 effective=('p1_ee01_runtime', False, False), member=True):
        self.login, self.effective, self.member = login, effective, member
        self.statements = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append((sql, params))
        if 'WHERE rolname=session_user' in sql:
            return Result(self.login)
        if 'WHERE rolname=current_user' in sql:
            return Result(self.effective)
        if sql.startswith('SET LOCAL ROLE') and not self.member:
            exc = SQLAlchemyError('role assumption denied')
            exc.orig = SimpleNamespace(pgcode='42501')
            raise exc
        return Result(None)


@pytest.mark.parametrize('role', ['p1_ee01_runtime', 'p1ai_runtime'])
def test_existing_nonprivileged_connector_can_assume_group(role):
    c = Connection(effective=(role, False, False))
    bind_research_reader(c, role)
    assert c.statements[1][0] == f'SET LOCAL ROLE {role}'
    assert len(c.statements) == 3


@pytest.mark.parametrize('login', [
    ('postgres', True, True), ('admin', True, False), ('bypass', False, True),
])
def test_privileged_login_is_refused_even_when_effective_role_would_be_restricted(login):
    c = Connection(login=login)
    with pytest.raises(CqRefused) as caught:
        bind_research_reader(c, 'p1_ee01_runtime')
    assert caught.value.code == 'RESEARCH_READER_PRIVILEGED_LOGIN_REFUSED'
    assert len(c.statements) == 1


def test_missing_membership_does_not_grant_or_fall_back():
    c = Connection(member=False)
    with pytest.raises(CqRefused) as caught:
        bind_research_reader(c, 'p1_ee01_runtime')
    assert caught.value.code == 'RESEARCH_READER_ROLE_MEMBERSHIP_REQUIRED'
    assert all(not sql.startswith(('GRANT', 'CREATE', 'ALTER')) for sql, _ in c.statements)


@pytest.mark.parametrize('effective', [
    ('other', False, False), ('p1_ee01_runtime', True, False),
    ('p1_ee01_runtime', False, True),
])
def test_effective_role_must_match_without_bypass(effective):
    with pytest.raises(CqRefused):
        bind_research_reader(Connection(effective=effective), 'p1_ee01_runtime')


def test_unknown_role_is_refused_before_sql():
    c = Connection()
    with pytest.raises(ValueError):
        bind_research_reader(c, 'postgres; unsafe')
    assert not c.statements


def test_transient_role_switch_failure_is_not_reported_as_a_missing_grant():
    class BrokenConnection(Connection):
        def execute(self, statement, params=None):
            if str(statement).startswith('SET LOCAL ROLE'):
                exc = SQLAlchemyError('connection lost')
                exc.orig = SimpleNamespace(pgcode='08006')
                raise exc
            return super().execute(statement, params)
    with pytest.raises(SQLAlchemyError):
        bind_research_reader(BrokenConnection(), 'p1_ee01_runtime')


def test_ee01_factory_accepts_an_explicit_member_login_without_connecting(monkeypatch):
    from pydantic import SecretStr
    from sitewise.api.v1 import customer_questionnaire as api
    monkeypatch.setattr(api.settings, 'ee01_database_url',
        SecretStr('postgresql+psycopg2://reader_login:test-only@localhost:5432/test_database'))
    monkeypatch.setattr(api.settings, 'ee01_expected_database', 'test_database')
    sentinel = object()
    monkeypatch.setattr(api, '_ee01_engine', lambda raw: sentinel)
    assert api.build_ee01_service(None).engine is sentinel


def test_ee01_binds_restricted_role_before_actor_and_evidence():
    from sitewise.services.ee01_service import Ee01Service
    c = Connection()

    class Engine:
        @contextmanager
        def begin(self):
            yield c

    with Ee01Service(Engine()).connection('verified-owner') as scoped:
        scoped.execute('SELECT evidence_after_scope')
    commands = [sql for sql, _ in c.statements]
    role_index = commands.index('SET LOCAL ROLE p1_ee01_runtime')
    actor_index = next(i for i, sql in enumerate(commands) if "set_config('project1.actor_id'" in sql)
    assert role_index < actor_index < commands.index('SELECT evidence_after_scope')


def test_explanation_runtime_store_rejects_privileged_login_before_owner_scope():
    from sitewise.project1.explanation_store import PostgresExplanationStore
    c = Connection(login=('postgres', True, True))
    store = PostgresExplanationStore(None, actor_id='verified-owner')
    with pytest.raises(CqRefused):
        store._scope(c)
    assert not any('set_config' in sql for sql, _ in c.statements)
