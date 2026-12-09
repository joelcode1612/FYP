"""The respondent target, configured before a campaign exists (PUB-V2-07).

Why this is separate from ``cq_collection_state_service``
--------------------------------------------------------
That service is the authority on a *campaign*: its target, its progress and its
lifecycle. It cannot be consulted before publication, because the campaign is
created by the publication transaction. PUB-V2-07 has to be verifiable before
that transaction runs -- otherwise publication would depend on a successful
publication, which is exactly the circular dependency the publication
requirements forbid.

So the same number is persisted twice, in two clearly different roles:

* ``cq_publication_targets`` (this module) -- the target the owner configured
  *before* publishing. It is the only source PUB-V2-07 reads.
* ``cq_collection_state`` -- the campaign's own target, written by the existing
  Stage 5 control after publication, which is then authoritative.

``carry_into_campaign`` is the single handover between them: it runs after the
publication transaction commits, with the CQ write principal, and only when the
campaign has no target yet. It never overwrites a target the owner has since
changed, because rewriting a planning figure after respondents exist would
restate the goal in the light of the result.

Nothing here computes progress, reads a response, or grants fielding authority.
"""
from __future__ import annotations

from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import text

from sitewise.domain.cq_runtime import CqRefused

MIN_TARGET = 1
MAX_TARGET = 9999


@contextmanager
def _connection(actor):
    from sitewise.repositories.cq_repository import bind_cq_principal, get_cq_engine
    engine = get_cq_engine()
    with engine.begin() as connection:
        try:
            bind_cq_principal(connection, actor)
        except CqRefused as exc:
            raise CqRefused('CQ_PUBLICATION_TARGET_PRINCIPAL_REQUIRED', 503) from exc
        yield connection


def _valid(quantity) -> bool:
    return (isinstance(quantity, int) and not isinstance(quantity, bool)
            and MIN_TARGET <= quantity <= MAX_TARGET)


def read_target(actor, assessment_id) -> dict:
    """Where the respondent target stands for this assessment, right now.

    Reads the campaign's own state first (authoritative once it exists) and falls
    back to the pre-publication configuration. ``source`` says which one answered,
    so a reader never has to guess where the number came from.

    The campaign is the *newest* one for the assessment. An assessment can hold
    several campaigns — one per publication — and an unordered read returned
    whichever row the planner happened to emit first. That reported a superseded
    campaign's target as the current one, which turned PUB-V2-07 into a pass for
    a campaign that had no target at all.
    """
    actor = UUID(str(actor))
    assessment = UUID(str(assessment_id))
    with _connection(actor) as connection:
        campaign = connection.execute(text(
            'SELECT id FROM cq_campaigns WHERE assessment_id = :a '
            'ORDER BY created_at DESC, id DESC LIMIT 1'),
            {'a': str(assessment)}).mappings().first()
        if campaign is not None:
            state = connection.execute(text(
                'SELECT respondent_target FROM cq_collection_state '
                'WHERE campaign_id = :c'), {'c': str(campaign['id'])}).mappings().first()
            if state is not None and state['respondent_target'] is not None:
                quantity = state['respondent_target']
                return {'configured': True, 'quantity': quantity,
                        'valid': _valid(quantity), 'source': 'CAMPAIGN',
                        'campaign_id': str(campaign['id'])}
        configured = connection.execute(text(
            'SELECT respondent_target FROM cq_publication_targets '
            'WHERE assessment_id = :a'), {'a': str(assessment)}).mappings().first()
    if configured is None:
        return {'configured': False, 'quantity': None, 'valid': False,
                'source': None,
                'campaign_id': str(campaign['id']) if campaign is not None else None}
    quantity = configured['respondent_target']
    return {'configured': True, 'quantity': quantity, 'valid': _valid(quantity),
            'source': 'ASSESSMENT',
            'campaign_id': str(campaign['id']) if campaign is not None else None}


def set_target(actor, assessment_id, quantity, request_id) -> dict:
    """Persist the pre-publication respondent target. Idempotent by request id."""
    if not _valid(quantity):
        raise CqRefused('CQ_COLLECTION_TARGET_INVALID', 422)
    actor = UUID(str(actor))
    assessment = UUID(str(assessment_id))
    request = UUID(str(request_id))
    with _connection(actor) as connection:
        owned = connection.execute(text(
            'SELECT 1 FROM public.m2_assessments WHERE id = :a AND owner_user_id = :u'),
            {'a': str(assessment), 'u': str(actor)}).scalar()
        if not owned:
            raise CqRefused('CQ_PUBLICATION_ASSESSMENT_NOT_FOUND', 404)
        existing = connection.execute(text(
            'SELECT respondent_target, last_request_id FROM cq_publication_targets '
            'WHERE assessment_id = :a'), {'a': str(assessment)}).mappings().first()
        if existing is not None and existing['last_request_id'] == request:
            return {'configured': True, 'quantity': existing['respondent_target'],
                    'valid': True, 'source': 'ASSESSMENT', 'replayed': True}
        connection.execute(text("""
            INSERT INTO cq_publication_targets
                   (assessment_id, owner_user_id, respondent_target, last_request_id)
            VALUES (:a, :u, :t, :r)
            ON CONFLICT (assessment_id) DO UPDATE
               SET respondent_target = EXCLUDED.respondent_target,
                   last_request_id   = EXCLUDED.last_request_id,
                   updated_at        = now()
            """), {'a': str(assessment), 'u': str(actor), 't': int(quantity),
                   'r': str(request)})
    return {'configured': True, 'quantity': int(quantity), 'valid': True,
            'source': 'ASSESSMENT', 'replayed': False}


def carry_into_campaign(actor, assessment_id, campaign_id) -> dict:
    """Give a freshly published campaign the target the owner already configured.

    Called after the publication transaction commits. Never overwrites: if the
    campaign already has a target -- because this ran before, or because the owner
    set one -- nothing changes. Returns what happened rather than a bare bool, so
    the publish response can state whether the handover occurred.
    """
    actor = UUID(str(actor))
    assessment = UUID(str(assessment_id))
    campaign = UUID(str(campaign_id))
    with _connection(actor) as connection:
        configured = connection.execute(text(
            'SELECT respondent_target FROM cq_publication_targets '
            'WHERE assessment_id = :a'), {'a': str(assessment)}).mappings().first()
        if configured is None:
            return {'carried': False, 'reason': 'NO_PUBLICATION_TARGET'}
        existing = connection.execute(text(
            'SELECT respondent_target FROM cq_collection_state WHERE campaign_id = :c'),
            {'c': str(campaign)}).mappings().first()
        if existing is not None and existing['respondent_target'] is not None:
            return {'carried': False, 'reason': 'CAMPAIGN_TARGET_ALREADY_SET',
                    'quantity': existing['respondent_target']}
        connection.execute(text("""
            INSERT INTO cq_collection_state
                   (campaign_id, respondent_target, lifecycle_state, state_revision)
            VALUES (:c, :t, 'OPEN', 1)
            ON CONFLICT (campaign_id) DO UPDATE
               SET respondent_target = EXCLUDED.respondent_target,
                   updated_at        = now()
             WHERE cq_collection_state.respondent_target IS NULL
            """), {'c': str(campaign), 't': int(configured['respondent_target'])})
    return {'carried': True, 'quantity': int(configured['respondent_target'])}


__all__ = ['MAX_TARGET', 'MIN_TARGET', 'carry_into_campaign', 'read_target',
           'set_target']
