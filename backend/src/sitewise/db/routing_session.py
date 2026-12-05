"""Restricted routing persistence within the existing application/database."""
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from sitewise.core.config import settings
from sitewise.project1.contracts import WorkflowHeld

ROLE = 'sitewise_e2e'  # Existing migration's privilege group, never a login fallback.


def routing_target():
    raw = settings.routing_database_url.get_secret_value()
    if not raw or not settings.routing_expected_database or not settings.routing_expected_port:
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_UNVERIFIED')
    try:
        u, primary = make_url(raw), make_url(settings.database_url)
    except (ValueError, TypeError, SQLAlchemyError):
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_UNVERIFIED') from None
    if (u.drivername != 'postgresql+psycopg2' or not u.username
            or u.host not in ('localhost','127.0.0.1')
            or u.database != settings.routing_expected_database or u.database != primary.database
            or u.port != settings.routing_expected_port or u.port != primary.port
            or primary.host not in ('localhost','127.0.0.1')):
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_UNVERIFIED')
    return raw


@lru_cache(maxsize=2)
def _engine(raw):
    return create_engine(raw, hide_parameters=True, pool_pre_ping=True)


def get_routing_engine():
    return _engine(routing_target())


def bind_routing_principal(c, actor_id):
    try:
        actor = UUID(str(actor_id))
    except (ValueError, TypeError, AttributeError):
        raise WorkflowHeld('ROUTING_ACTOR_REQUIRED') from None
    login = c.execute(text('''SELECT current_database(),inet_server_port(),session_user,
        rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication
        FROM pg_roles WHERE rolname=session_user''')).one()
    if (login[0],login[1]) != (settings.routing_expected_database,settings.routing_expected_port):
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_MISMATCH')
    if any(login[3:]):
        raise WorkflowHeld('ROUTING_PRIVILEGED_LOGIN_REFUSED')
    try:
        c.execute(text('SET LOCAL ROLE sitewise_e2e'))
    except SQLAlchemyError as exc:
        state = getattr(getattr(exc,'orig',None),'pgcode',None)
        if state in ('42501','42704'):
            raise WorkflowHeld('ROUTING_RESTRICTED_ROLE_UNAVAILABLE') from None
        raise
    role = c.execute(text('''SELECT current_user,rolsuper,rolbypassrls,rolcreatedb,
        rolcreaterole,rolreplication FROM pg_roles WHERE rolname=current_user''')).one()
    if role[0] != ROLE or any(role[1:]):
        raise WorkflowHeld('ROUTING_RESTRICTED_ROLE_REQUIRED')
    c.execute(text("SELECT set_config('project1.actor_id',:actor,true)"), {'actor':str(actor)})


def preflight(session, *, write=False):
    # Force the role/target check before any cloud dispatch. A lazy Session
    # dependency alone would discover missing storage only after paying.
    for table in ('routing_design_candidates','routing_design_rules','routing_design_events'):
        session.execute(text(f'SELECT 1 FROM project1.{table} LIMIT 0'))
        if write:
            needed = ('INSERT','UPDATE') if table != 'routing_design_events' else ('INSERT',)
            for privilege in needed:
                if not session.execute(text('SELECT has_table_privilege(current_user,:table,:privilege)'),
                        {'table':'project1.'+table,'privilege':privilege}).scalar():
                    raise WorkflowHeld('ROUTING_STORAGE_PRIVILEGES_REQUIRED')


@contextmanager
def routing_session_for(actor_id, *, write=False):
    with Session(get_routing_engine(), autoflush=False) as session:
        def scope(_session, _transaction, connection):
            bind_routing_principal(connection, actor_id)
        event.listen(session, 'after_begin', scope)
        try:
            preflight(session, write=write)
            yield session
        except SQLAlchemyError as exc:
            state=getattr(getattr(exc,'orig',None),'pgcode',None)
            code=('ROUTING_SCHEMA_UNAVAILABLE' if state in ('42P01','3F000') else
                  'ROUTING_STORAGE_PRIVILEGES_REQUIRED' if state=='42501' else
                  'ROUTING_STORAGE_UNAVAILABLE')
            raise WorkflowHeld(code) from None
        finally:
            session.rollback()
            event.remove(session, 'after_begin', scope)
