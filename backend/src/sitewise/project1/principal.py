"""Restricted execution-principal scope, shared by the ledger and result writer.

This is the same contract as ``PostgresAttemptLedger._scope`` (ledger.py:14-40),
extracted so the run-provisioning service and the result store cannot drift
into a different role than the ledger.

What the guarantee actually is
------------------------------
RLS on ``project1_ai.*`` is evaluated against ``current_user``. The guarantee
that protects the append-only ledger is therefore *"the effective principal is
``p1ai_runtime`` and holds neither ``rolsuper`` nor ``rolbypassrls``"* — not
*"the login that opened the connection is unprivileged"*.

Those two are not the same, and conflating them broke the whole workflow: the
consolidated deployment opens connections as the application's own login and
assumes a restricted role per transaction — that is how every BCB transaction
and the proposal storage adapter already run — so a test on ``session_user``
refused every ledger read with ``RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED``. The
objective-generation state then reported ``UNAVAILABLE``, Stage 3 could not
offer generation, and no evaluation could ever be recorded even though every
guard below was satisfied.

So the scope is now established and then proven, in that order: switch to
``p1ai_runtime`` if the connection is not already on it, require the switch to
have succeeded, and require the resulting role to be unprivileged. A login that
cannot assume the role, or that lands on a superuser / BYPASSRLS role, still
fails closed with the same code. ``project1.actor_id`` is bound
transaction-locally, so every row written afterwards is visible only to its
owner under RLS.
"""
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from sitewise.project1.contracts import WorkflowHeld

RESTRICTED_ROLE = 'p1ai_runtime'


def restricted_scope(session, actor_id: UUID) -> None:
    current_user = session.execute(text('SELECT current_user')).scalar()
    if current_user != RESTRICTED_ROLE:
        try:
            session.execute(text(f'SET LOCAL ROLE {RESTRICTED_ROLE}'))
        except SQLAlchemyError:
            # The connection may not assume the execution role at all.
            raise WorkflowHeld('RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED') from None
        current_user = session.execute(text('SELECT current_user')).scalar()
    if current_user != RESTRICTED_ROLE:
        raise WorkflowHeld('RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED')
    privileged = session.execute(text(
        'SELECT rolsuper OR rolbypassrls FROM pg_roles '
        'WHERE rolname = current_user')).scalar()
    if privileged is not False:
        raise WorkflowHeld('RESTRICTED_WORKFLOW_PRINCIPAL_REQUIRED')
    from sitewise.db.m2_session import bind_m2_actor
    bind_m2_actor(session, actor_id)

