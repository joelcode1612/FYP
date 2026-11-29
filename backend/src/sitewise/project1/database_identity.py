"""Exact workflow database binding; private targets require explicit server config."""
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sitewise.core.config import settings
from sitewise.project1.contracts import WorkflowHeld

#: The restricted principal that owns the ``public.m2_*`` grants. It is
#: NOSUPERUSER / NOBYPASSRLS, so the owner policies on those tables actually
#: apply to it. Same constant the BCB store and the proposal adapter bind.
RESTRICTED_PRINCIPAL = 'p1_m2_runtime'


def configured_target():
    name = settings.project1_isolated_database_name
    port = settings.project1_isolated_database_port
    if not name and not port:
        # The research tables were consolidated into the application database.
        # The declared M2 target is now the authoritative default; the old
        # literal "Dss" described a retired database and made every workflow
        # read fail WORKFLOW_DATABASE_IDENTITY_MISMATCH.
        return settings.m2_expected_database, None
    # The suffix rule identifies a dedicated disposable test database. The
    # authorised checkpoint target is ``project1_workflow_tests`` (plural), so
    # accepting only ``_test`` made the configured target unusable: every
    # workflow request failed WORKFLOW_ISOLATED_TARGET_INVALID before reaching
    # authentication. Both spellings are accepted; every other condition
    # (project1_ prefix, non-default port, M2 database agreement) is unchanged.
    if (not name.startswith('project1_') or
            not (name.endswith('_test') or name.endswith('_tests')) or
            not 1024 <= port <= 65535 or port == 5432 or
            settings.m2_expected_database != name):
        raise WorkflowHeld('WORKFLOW_ISOLATED_TARGET_INVALID')
    return name, port


def _establish_restricted_principal(session) -> str:
    """Put this transaction on the restricted principal; return its name.

    The consolidated deployment logs in as the application's own superuser and
    assumes ``p1_m2_runtime`` per transaction — that is how every BCB
    transaction, the proposal storage adapter and the attempt ledger already
    run. This function performs the same switch for the workflow source reads,
    and refuses unless the switch produced a principal that is neither a
    superuser nor BYPASSRLS.

    Why this replaces the old bare-login test
    -----------------------------------------
    The previous check rejected the *login* when it was privileged
    (``session_user``). On this deployment that login is the application's
    normal one, so the gate refused every workflow request with
    ``SOURCE_PRINCIPAL_REVIEW_REQUIRED`` — a 409 raised by the router-level
    dependency before any route body ran, which is what blocked Stage 3 while
    the database itself was perfectly consistent. Refusing the login was never
    the guarantee that mattered: RLS on ``public.m2_*`` is evaluated against
    ``current_user``, so the guarantee is that the *effective* principal is
    unprivileged. That is what is now proven, by actually establishing it.
    """
    current = session.execute(text('SELECT current_user')).scalar()
    if current != RESTRICTED_PRINCIPAL:
        try:
            session.execute(text(f'SET LOCAL ROLE {RESTRICTED_PRINCIPAL}'))
        except SQLAlchemyError:
            # The login may not assume the restricted role: still a refusal, and
            # still the same code, because the deployment is what must change.
            raise WorkflowHeld('SOURCE_PRINCIPAL_REVIEW_REQUIRED') from None
        current = session.execute(text('SELECT current_user')).scalar()
    if current != RESTRICTED_PRINCIPAL:
        raise WorkflowHeld('SOURCE_PRINCIPAL_REVIEW_REQUIRED')
    privileged = session.execute(text(
        'SELECT rolsuper OR rolbypassrls FROM pg_roles '
        'WHERE rolname = current_user')).scalar()
    if privileged is not False:
        raise WorkflowHeld('SOURCE_PRINCIPAL_REVIEW_REQUIRED')
    return current


def verify_workflow_database(session, *, private_only=False):
    name, private_port = configured_target()
    if private_only and private_port is None:
        raise WorkflowHeld('SYNTHETIC_PRIVATE_INSTANCE_UNVERIFIED')
    try:
        configured = make_url(
            settings.m2_database_url.get_secret_value() or settings.database_url
        )
    except (ArgumentError, ValueError, TypeError):
        # A malformed or absent target is a configuration failure, not evidence
        # that the workflow database has been verified.
        raise WorkflowHeld('WORKFLOW_DATABASE_IDENTITY_MISMATCH') from None
    connected = session.get_bind().url
    if (configured.drivername != 'postgresql+psycopg2' or configured.database != name or
            (connected.host, connected.port, connected.database) !=
            (configured.host, configured.port, configured.database) or
            (private_port is not None and (configured.host != '127.0.0.1' or
                                           configured.port != private_port))):
        raise WorkflowHeld('WORKFLOW_DATABASE_IDENTITY_MISMATCH')
    # The database's own answer must agree with the URL we were handed: a DSN
    # that resolves somewhere else is a configuration fault, not a verified
    # target. ``inet_server_port()`` is the server's fact, never a default. A
    # DSN that omits the port is not compared against ``None``: the absence of a
    # stated port is not evidence of a different server, and treating it as one
    # is how a correct target gets refused.
    database, server_port = session.execute(text(
        'SELECT current_database(), inet_server_port()')).one()
    if database != name:
        raise WorkflowHeld('WORKFLOW_DATABASE_IDENTITY_MISMATCH')
    if configured.port is not None and server_port != configured.port:
        raise WorkflowHeld('WORKFLOW_DATABASE_IDENTITY_MISMATCH')
    if private_port is not None and server_port != private_port:
        raise WorkflowHeld('WORKFLOW_DATABASE_IDENTITY_MISMATCH')
    # Only now, on a proven target, is the principal established and checked.
    _establish_restricted_principal(session)
    return True

