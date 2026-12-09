"""Restricted routing wiring mechanics, not live PostgreSQL/LLM acceptance.

Routing no longer has a database target of its own. These tests pin the
consolidated arrangement: one target derived from ``DATABASE_URL``, one engine
(the verified M2 engine), and a restricted principal assumed per transaction.
The security property under test is the *effective* principal, because that is
what PostgreSQL evaluates row-level security against.
"""
from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from sitewise.db import routing_session as routing
from sitewise.project1.contracts import WorkflowHeld


class Result:
    def __init__(self, row=None, scalar=None):self.row,self.value=row,scalar
    def one(self):return self.row
    def scalar(self):return self.value


class Connection:
    def __init__(self, login=None, role=None, member=True):
        self.login=login or ('Final_Location_Analysis',5432,'postgres',True,True,True,True,True)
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
def primary_target(monkeypatch):
    """The single source of truth every routing assertion is derived from."""
    monkeypatch.setattr(routing.settings,'database_url',
                        'postgresql+psycopg2://postgres:test-only@localhost:5432/Final_Location_Analysis')
    monkeypatch.setattr(routing.settings,'m2_expected_database','Final_Location_Analysis')


def test_the_routing_target_is_the_primary_target():
    """No second DSN, and no second copy of the same fact."""
    assert routing.routing_target() == routing.settings.database_url
    for removed in ('routing_database_url','routing_expected_database','routing_expected_port'):
        assert not hasattr(routing.settings, removed), removed


def test_a_missing_primary_target_is_refused(monkeypatch):
    monkeypatch.setattr(routing.settings,'database_url','')
    monkeypatch.setattr('sitewise.db.m2_session.get_m2_engine',lambda:pytest.fail('must not connect'))
    with pytest.raises(WorkflowHeld,match='ROUTING_DATABASE_TARGET_UNVERIFIED'):
        routing.get_routing_engine()


@pytest.mark.parametrize('url',[
    # A primary target that is not the verified research target. Host and port
    # are deliberately absent from this list: under consolidation they follow
    # DATABASE_URL by definition, and a server that answers on a different port
    # than configured is caught at bind time instead.
    'postgresql+psycopg2://postgres:test-only@localhost:5432/another_database',
    'postgresql+psycopg2://postgres:test-only@remote.example:5432/Final_Location_Analysis',
    'postgresql://postgres:test-only@localhost:5432/Final_Location_Analysis',
    'postgresql+psycopg2://postgres:test-only@localhost:5432/',
])
def test_a_primary_target_that_is_not_the_verified_research_target_is_refused(monkeypatch,url):
    monkeypatch.setattr(routing.settings,'database_url',url)
    with pytest.raises(WorkflowHeld,match='ROUTING_DATABASE_TARGET_UNVERIFIED'):
        routing.routing_target()


def test_the_engine_is_the_shared_verified_engine(monkeypatch):
    """One pool per database; routing differs by principal, not by target."""
    sentinel=object()
    monkeypatch.setattr('sitewise.db.m2_session.get_m2_engine',lambda:sentinel)
    assert routing.get_routing_engine() is sentinel


def test_role_and_actor_are_transaction_local():
    c=Connection();actor=uuid4();routing.bind_routing_principal(c,actor)
    assert c.sql[1][0]=='SET LOCAL ROLE sitewise_e2e'
    assert c.sql[-1][1]=={'actor':str(actor)}
    assert "set_config('project1.actor_id',:actor,true)" in c.sql[-1][0]


def test_a_privileged_login_may_assume_the_restricted_role():
    """``SET LOCAL ROLE`` from the primary login is the codebase's M2 pattern.

    Row-level security is evaluated against ``current_user``, so the switch --
    not the login identity -- is the control. The default fixture login here is
    the superuser ``postgres``, exactly as ``DATABASE_URL`` resolves in this
    deployment, and the binding must still succeed.
    """
    c=Connection();routing.bind_routing_principal(c,uuid4())
    assert c.login[2]=='postgres' and c.login[3] is True
    assert c.role[0]=='sitewise_e2e' and not any(c.role[1:])


@pytest.mark.parametrize('flag',[1,2,3,4,5])
def test_a_privileged_effective_principal_is_refused_before_actor(flag):
    """The guarantee is the effective principal, and it fails closed."""
    role=list(Connection().role);role[flag]=True
    c=Connection(role=tuple(role))
    with pytest.raises(WorkflowHeld,match='ROUTING_RESTRICTED_ROLE_REQUIRED'):
        routing.bind_routing_principal(c,uuid4())
    assert not any('set_config' in q for q,_ in c.sql)


def test_server_identity_mismatch_is_refused():
    c=Connection(login=('wrong_database',5432,'postgres',True,True,True,True,True))
    with pytest.raises(WorkflowHeld,match='ROUTING_DATABASE_TARGET_MISMATCH'):
        routing.bind_routing_principal(c,uuid4())


def test_server_port_mismatch_is_refused():
    c=Connection(login=('Final_Location_Analysis',5544,'postgres',True,True,True,True,True))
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
