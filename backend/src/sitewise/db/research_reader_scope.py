"""Establish an existing restricted research role without admin fallbacks."""
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from sitewise.domain.cq_runtime import CqRefused

READER_ROLES = frozenset({'p1_ee01_runtime', 'p1ai_runtime'})


def bind_research_reader(connection, role):
    """Support NOLOGIN privilege roles through an explicitly configured member.

    PostgreSQL itself must authorize SET LOCAL ROLE. No role, membership or
    grant is created. Both the login and the effective principal must be
    NOSUPERUSER/NOBYPASSRLS before owner-bound evidence queries may run.
    """
    if role not in READER_ROLES:
        raise ValueError('unsupported research reader role')
    login = connection.execute(text(
        'SELECT session_user,rolsuper,rolbypassrls FROM pg_roles '
        'WHERE rolname=session_user')).one()
    if login[1] or login[2]:
        raise CqRefused('RESEARCH_READER_PRIVILEGED_LOGIN_REFUSED', 503)
    try:
        connection.execute(text(f'SET LOCAL ROLE {role}'))
    except SQLAlchemyError as exc:
        sqlstate = getattr(getattr(exc, 'orig', None), 'pgcode', None)
        if sqlstate == '42501':
            raise CqRefused('RESEARCH_READER_ROLE_MEMBERSHIP_REQUIRED', 503) from None
        if sqlstate == '42704':
            raise CqRefused('RESEARCH_READER_ROLE_MISSING', 503) from None
        raise
    effective = connection.execute(text(
        'SELECT current_user,rolsuper,rolbypassrls FROM pg_roles '
        'WHERE rolname=current_user')).one()
    if tuple(effective) != (role, False, False):
        raise CqRefused('RESEARCH_READER_RESTRICTED_ROLE_REQUIRED', 503)
