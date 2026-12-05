"""Explicit M2 target without retargeting the application's other modules."""
from contextlib import contextmanager
from functools import lru_cache
from uuid import UUID

from sqlalchemy import event, text
from sqlalchemy.exc import ArgumentError
from sqlmodel import Session, create_engine

from sitewise.core.config import settings
from sitewise.core.exceptions import AssessmentError
from sitewise.db.pooling import pool_kwargs


@lru_cache(maxsize=4)
def _engine(url):
    # The requesting owner is bound as a *transaction-local* GUC
    # (`set_config(..., true)`) on every `after_begin`, so a connection returned
    # to the pool carries no actor for the next request to inherit. That is what
    # makes reuse safe, and `sitewise.db.pooling` states the pool policy once.
    # `M2_POOL_MODE=null` restores the old one-connection-per-request behaviour
    # without a code change.
    return create_engine(url, echo=False, hide_parameters=True, **pool_kwargs())


def _verified_engine(raw: str):
    try:
        from sitewise.db.targets import verified_research_url
        verified_research_url(raw)
    except (ArgumentError, ValueError, TypeError):
        raise AssessmentError('The centralized M2 database target has not been verified.',
            code='M2_DATABASE_TARGET_UNVERIFIED', status_code=503) from None
    return _engine(raw)


def resolved_m2_database_url() -> str:
    """The single resolution path for every M2 target connection.

    DATABASE_URL is the only target. Every M2 transaction establishes the
    restricted p1_m2_runtime role before binding its authenticated actor.
    """
    return settings.database_url


def get_m2_engine():
    return _verified_engine(resolved_m2_database_url())


def get_bcb_engine():
    """BCB persistence engine on the resolved M2 target.

    The restricted M2 principal is bound transaction-locally by the BCB store,
    so the connection target and the effective principal are verified
    independently. No superuser or BYPASSRLS session is ever accepted.
    """
    return _verified_engine(resolved_m2_database_url())



def bind_m2_actor(connection, actor_id: UUID):
    """Bind one authenticated actor to an M2 transaction; never trust a UUID GUC in protected mode."""
    if settings.m2_protected_identity_enabled:
        from sitewise.db.m2_identity_assertion import mint_m2_assertion
        try:
            assertion = mint_m2_assertion(actor_id, settings.m2_identity_assertion_key.get_secret_value())
        except ValueError:
            raise AssessmentError('Protected M2 identity is not configured.',
                code='M2_PROTECTED_IDENTITY_UNAVAILABLE', status_code=503) from None
        connection.execute(text("SELECT set_config('project1.identity_assertion', :value, true)"),
                           {'value': assertion})
        verified = connection.execute(text('SELECT project1_identity.verified_actor()')).scalar_one()
        if str(verified) != str(actor_id):
            raise AssessmentError('Protected M2 identity could not be verified.',
                code='M2_PROTECTED_IDENTITY_UNAVAILABLE', status_code=503)
        return
    connection.execute(text("SELECT set_config('project1.actor_id', :actor, true)"),
                       {'actor': str(actor_id)})


@contextmanager
def m2_session_for(actor_id: UUID):
    """Owner-scoped M2 session.

    The M2 tables have RLS enabled with owner policies keyed on
    ``project1.actor_id``. Binding it here is what makes those policies
    meaningful. Rebind on every transaction: projection reads roll back, and
    writes may commit before reading the saved result. A binding made only at
    session creation is undone by a rollback and makes later owned rows vanish.
    """
    engine = get_m2_engine()
    with Session(engine) as session:
        def bind_actor(_session, _transaction, connection):
            from sitewise.repositories.m2_context_bindings import bind_restricted_principal
            bind_restricted_principal(connection, actor_id)

        # Transaction-local scope resets on commit/rollback and is restored for
        # this same verified actor when SQLAlchemy starts the next transaction.
        event.listen(session, 'after_begin', bind_actor)
        try:
            yield session
        finally:
            event.remove(session, 'after_begin', bind_actor)


def get_m2_db():
    """Unscoped session for schema probes only; routes use ``m2_session_for``."""
    with Session(get_m2_engine()) as session:
        yield session
