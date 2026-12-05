"""Restricted routing wiring mechanics, not live PostgreSQL/LLM acceptance."""
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError
from pydantic import SecretStr

from sitewise.db import routing_session as routing
from sitewise.project1.contracts import WorkflowHeld


class Result:
    def __init__(self, row=None, scalar=None):self.row,self.value=row,scalar
    def one(self):return self.row
    def scalar(self):return self.value


class Connection:
    def __init__(self, login=None, role=None, member=True):
        self.login=login or ('Final_Location_Analysis',5432,'sitewise_routing_connector',False,False,False,False,False)
        self.role=role or ('sitewise_e2e',False,False,False,False,False)
        self.member=member;self.sql=[]
    def execute(self, statement, params=None):
        sql=str(statement);self.sql.append((sql,params))
        if 'rolname=session_user' in sql:return Result(self.login)
        if 'rolname=current_user' in sql:return Result(self.role)
        if sql.startswith('SET LOCAL ROLE') and not self.member:
            e=SQLAlchemyError('membership refused');e.orig=SimpleNamespace(pgcode='42501');raise e
        return Result(scalar=True)


@pytest.fixture(autouse=True)
def expected_target(monkeypatch):
    monkeypatch.setattr(routing.settings,'routing_expected_database','Final_Location_Analysis')
    monkeypatch.setattr(routing.settings,'routing_expected_port',5432)


def test_no_primary_engine_fallback_when_routing_dsn_missing(monkeypatch):
    monkeypatch.setattr(routing.settings,'routing_database_url',SecretStr(''))
    monkeypatch.setattr(routing,'_engine',lambda *a:pytest.fail('must not connect'))
    with pytest.raises(WorkflowHeld,match='ROUTING_DATABASE_TARGET_UNVERIFIED'):
        routing.get_routing_engine()


@pytest.mark.parametrize('url',[
    'postgresql+psycopg2://connector:test-only@remote:5432/Final_Location_Analysis',
    'postgresql+psycopg2://connector:test-only@localhost:5544/Final_Location_Analysis',
    'postgresql+psycopg2://connector:test-only@localhost:5432/another_database',
])
def test_mismatched_routing_target_is_refused(monkeypatch,url):
    monkeypatch.setattr(routing.settings,'routing_database_url',SecretStr(url))
    with pytest.raises(WorkflowHeld):routing.routing_target()


def test_role_and_actor_are_transaction_local():
    c=Connection();actor=uuid4();routing.bind_routing_principal(c,actor)
    assert c.sql[1][0]=='SET LOCAL ROLE sitewise_e2e'
    assert c.sql[-1][1]=={'actor':str(actor)}
    assert "set_config('project1.actor_id',:actor,true)" in c.sql[-1][0]


@pytest.mark.parametrize('flag',[3,4,5,6,7])
def test_privileged_login_is_refused_before_role_or_actor(flag):
    c=Connection();row=list(c.login);row[flag]=True;c.login=tuple(row)
    with pytest.raises(WorkflowHeld,match='ROUTING_PRIVILEGED_LOGIN_REFUSED'):
        routing.bind_routing_principal(c,uuid4())
    assert len(c.sql)==1


def test_server_identity_mismatch_is_refused():
    c=Connection(login=('wrong_database',5432,'connector',False,False,False,False,False))
    with pytest.raises(WorkflowHeld,match='ROUTING_DATABASE_TARGET_MISMATCH'):
        routing.bind_routing_principal(c,uuid4())


def test_unavailable_role_never_grants_membership_or_falls_back():
    c=Connection(member=False)
    with pytest.raises(WorkflowHeld,match='ROUTING_RESTRICTED_ROLE_UNAVAILABLE'):
        routing.bind_routing_principal(c,uuid4())
    assert len(c.sql)==2


def test_wrong_effective_role_is_refused_before_actor():
    c=Connection(role=('another_role',False,False,False,False,False))
    with pytest.raises(WorkflowHeld,match='ROUTING_RESTRICTED_ROLE_REQUIRED'):
        routing.bind_routing_principal(c,uuid4())
    assert not any('set_config' in q for q,_ in c.sql)


def test_invalid_actor_is_refused_before_database_access():
    c=Connection()
    with pytest.raises(WorkflowHeld,match='ROUTING_ACTOR_REQUIRED'):
        routing.bind_routing_principal(c,None)
    assert c.sql==[]


def test_cloud_route_cannot_dispatch_before_routing_storage_preflight(monkeypatch):
    from fastapi import HTTPException
    from sitewise.api.v1 import project1_routing_design as api
    from sitewise.services import routing_pool_integration
    @contextmanager
    def held(*a,**k):
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_UNVERIFIED')
        yield  # contextmanager shape only
    monkeypatch.setattr(api,'routing_session_for',held)
    monkeypatch.setattr(routing_pool_integration,'execute',lambda *a,**k:pytest.fail('paid dispatch reached'))
    dependency=api.get_routing_db(SimpleNamespace(user_id=uuid4()))
    with pytest.raises(HTTPException) as error:
        next(dependency)  # Fail before FastAPI can yield a session to the endpoint.
    assert error.value.status_code==503
    assert error.value.detail['code']=='ROUTING_DATABASE_TARGET_UNVERIFIED'
