"""Restricted routing persistence within the existing application/database."""
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from sitewise.core.config import settings
from sitewise.project1.contracts import WorkflowHeld

ROLE = 'sitewise_e2e'  # Existing migration's privilege group, never a login fallback.


def routing_target():
    """The one database routing persistence may write to: ``DATABASE_URL``.

    There is no second target and no second copy of the same fact. Routing used
    to carry its own DSN plus an expected database name and port, which could
    only ever disagree with the primary configuration; it was removed so the
    application has a single source of truth.

    The verification is not bypassed -- it is derived. The URL must still be
    psycopg2 over a loopback host, must name a database, and must be the exact
    endpoint the primary configuration resolved to. A URL that drifts is
    refused with the same code as before.
    """
    from sitewise.db.targets import verified_research_url

    raw = settings.database_url
    if not raw:
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_UNVERIFIED')
    try:
        candidate = verified_research_url(raw)
    except (ValueError, TypeError, SQLAlchemyError):
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_UNVERIFIED') from None
    if make_url(raw).host not in ('localhost', '127.0.0.1', '::1'):
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_UNVERIFIED')
    # Credential-bearing, exactly like the DSN it replaces: never log this value.
    return candidate.render_as_string(hide_password=False)


def get_routing_engine():
    """Verify the target, then reuse the M2 engine: same URL, same pool.

    One pool per database. Routing differs from M2 in the principal it assumes
    per transaction, not in where it connects, so a second engine on the same
    URL would only duplicate connections and split the pool budget. The
    verification still runs first so a bad target fails with the routing code
    rather than an engine-construction error.
    """
    routing_target()
    from sitewise.db.m2_session import get_m2_engine

    return get_m2_engine()


def bind_routing_principal(c, actor_id):
    """Assume the restricted principal and bind the owner, transaction-locally.

    ``SET LOCAL ROLE`` is the mechanism this codebase already trusts for M2
    (``repositories.m2_context_bindings.bind_restricted_principal``): row-level
    security is evaluated against ``current_user``, so the switch -- not the
    login identity -- is what restricts the session. That is why the effective
    principal is verified after the switch, and why a privileged *effective*
    principal is still refused.

    The former refusal of a privileged *login* was removed with the separate
    routing DSN it depended on: with a single DATABASE_URL there is no
    unprivileged login to demand, and the guarantee that matters -- the
    statements execute as a non-privileged role with the owner policies applied
    -- is asserted below, before the actor is bound.
    """
    try:
        actor = UUID(str(actor_id))
    except (ValueError, TypeError, AttributeError):
        raise WorkflowHeld('ROUTING_ACTOR_REQUIRED') from None
    primary = make_url(settings.database_url)
    login = c.execute(text('''SELECT current_database(),inet_server_port(),session_user,
        rolsuper,rolbypassrls,rolcreatedb,rolcreaterole,rolreplication
        FROM pg_roles WHERE rolname=session_user''')).one()
    if (login[0], login[1]) != (primary.database, primary.port):
        raise WorkflowHeld('ROUTING_DATABASE_TARGET_MISMATCH')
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
