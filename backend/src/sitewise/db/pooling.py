"""Connection-pool policy for the restricted-principal M2 and CQ engines.

Both engines bind an authenticated actor into a **transaction-local** GUC
(``set_config('project1.actor_id', ..., true)``) on every ``after_begin``. That
is what makes a shared physical connection safe: the setting dies with the
transaction, so a connection returned to the pool carries no actor for the next
request to inherit.

This module centralises the pool construction so the two engines cannot drift
apart, and so the conservative ``NullPool`` behaviour remains one configuration
value away (``M2_POOL_MODE=null``) rather than a code revert. The default is
``QueuePool``: the isolation that justifies reuse is proved by
``tests/d6_pooling/``.

``pool_reset_on_return='rollback'`` is set explicitly. It is SQLAlchemy's
default, but relying on a default here would mean that a future global change
(``create_engine(..., pool_reset_on_return=None)``) silently returns a
connection with an open transaction -- and therefore a live actor setting -- to
the pool. Stating it makes the guarantee a property of this module.
"""
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool, QueuePool

from sitewise.core.config import settings

#: ``queue`` -> bounded QueuePool (default); ``null`` -> NullPool (rollback).
POOL_MODES = ('queue', 'null')


def pg_connect_args(url: str | None = None) -> dict:
    """Driver arguments that bound connection and statement time.

    Non-PostgreSQL targets keep their native defaults: the deployment uses a
    PostgreSQL URL, but refusing to create an engine for an unrelated dialect
    would make local tooling needlessly brittle.
    """
    target = str(url or settings.database_url)
    try:
        parsed = make_url(target)
        if parsed.get_backend_name() != 'postgresql':
            return {}
    except Exception:  # noqa: BLE001 - URL validation belongs to create_engine
        return {}
    return {
        'connect_timeout': settings.db_connect_timeout_seconds,
        'options': f'-c statement_timeout={settings.db_statement_timeout_ms}',
    }


def engine_timeouts(url: str | None = None) -> dict:
    """Common engine keyword arguments for the application's own pools."""
    return {
        'connect_args': pg_connect_args(url),
        'pool_timeout': settings.db_pool_timeout_seconds,
    }


def pool_mode() -> str:
    """The configured pool mode, normalised, refusing anything unknown.

    An unrecognised value fails closed at engine construction rather than
    falling back to either mode: a typo must not silently choose the less safe
    of the two.
    """
    mode = (settings.m2_pool_mode or 'queue').strip().lower()
    if mode not in POOL_MODES:
        raise RuntimeError(
            f"M2_POOL_MODE={mode!r} is not one of {POOL_MODES}; refusing to "
            "guess a connection-pool mode for a restricted-principal engine."
        )
    return mode


def pool_kwargs() -> dict:
    """Keyword arguments for ``create_engine`` on an actor-bound engine."""
    # The actor GUC is transaction-local, so a pooled connection can be reused
    # safely. A bounded checkout and statement budget keep an optional read
    # from occupying that pool until the browser times out.
    timeouts = {
        'connect_args': pg_connect_args(),
    }
    if pool_mode() == 'null':
        # One configuration value restores the pre-pooling behaviour: a fresh
        # connection per request, discarded on close.
        return {'poolclass': NullPool, **timeouts}

    return {
        'poolclass': QueuePool,
        'pool_size': settings.m2_pool_size,
        'max_overflow': settings.m2_pool_max_overflow,
        'pool_timeout': settings.db_pool_timeout_seconds,
        # Recycle below the server's idle timeout so a stale connection is
        # never handed out after the backend has closed it.
        'pool_recycle': settings.m2_pool_recycle_seconds,
        'pool_pre_ping': True,
        # Never hand back a connection with an open transaction (and therefore
        # a live actor GUC). See the module docstring.
        'pool_reset_on_return': 'rollback',
        **timeouts,
    }
