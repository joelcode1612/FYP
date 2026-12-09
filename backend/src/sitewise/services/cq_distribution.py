"""CP08 -- automatic questionnaire distribution after publication.

The entrepreneur's explicit **Publish Questionnaire** action is the authority to
distribute *that* questionnaire (CP08-V3 CP03). Publication and distribution are
therefore one workflow with one decision, not two:

1. publication writes the frozen release and resolves the campaign;
2. distribution records a FIELDING ``AUTHORIZE`` event bound to *that* release
   and *that* disclosure, then assigns every eligible respondent to it.

What is deliberately absent
---------------------------
Nothing here is inherited. There is no lookup of a prior campaign, no reuse of a
prior FIELDING decision and no per-campaign privacy draft to read first, so a
first-ever assessment distributes exactly like a tenth one. Those two
requirements -- ``CQ_FIELDING_AUTHORIZATION_REQUIRED`` and
``CQ_PRIVACY_POLICY_NOT_CONFIGURED`` -- were the reason a brand-new assessment
could be published but never fielded, and they are gone rather than bypassed.

What is deliberately preserved
------------------------------
* **Consent.** The release carries the disclosure it was published with
  (``consent_text`` / ``consent_notice_hash``), and the FIELDING event binds the
  notice hash, so the instrument a respondent answers is the instrument the
  owner authorised. Respondent consent is still recorded per session.
* **Access control.** Assignment writes ``cq_participants`` through
  ``PostgresCqStore`` as the owner, so the same RLS predicates and roles that
  govern ``invite`` govern distribution. Reading a questionnaire still requires
  a participant row.
* **Revocation.** An explicit FIELDING ``REVOKE`` outranks a later retry: the
  retry reports ``REVOKED`` and distributes nothing. Retrying must never undo a
  decision the owner deliberately reversed.
* **History.** Events are append-only. Nothing here updates or deletes a prior
  release, campaign, event or participant row.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import text

from sitewise.domain.cq_runtime import CqRefused

# Eligible respondents: active accounts that are app users, excluding the
# assessment owner and the staff roles. ``lower(role)`` folds the legacy
# 'ENTREPRENEUR' spelling. There are no active role='customer' accounts in this
# deployment, so the predicate admits active entrepreneurs as well; widening or
# narrowing it is a policy decision, not a code change, and is documented in the
# implementation report as a known limitation.
ELIGIBLE_ROLES = ('entrepreneur', 'customer')

#: Receipt recorded on the FIELDING event written by publication. It names the
#: authority actually exercised, so the ledger never reads as an institutional
#: approval the entrepreneur did not give.
PUBLISH_RECEIPT = (
    'CP08-V3 release-bound distribution: the entrepreneur published this '
    'questionnaire, which authorises distribution of this release only.')


def eligible_respondent_ids(conn, *, owner_user_id):
    """Active app users who may be assigned the questionnaire, excluding the owner."""
    return list(conn.execute(text(
        'SELECT user_id FROM public.users WHERE account_status = :active '
        'AND lower(role) = ANY(:roles) AND user_id <> :o ORDER BY user_id'),
        {'active': 'active', 'roles': list(ELIGIBLE_ROLES), 'o': str(owner_user_id)}).scalars().all())


def participant_count(conn, campaign_id):
    return int(conn.execute(text('SELECT count(*) FROM cq_participants WHERE campaign_id = :c'),
                            {'c': str(campaign_id)}).scalar() or 0)


def distribution_counts(conn, campaign_id):
    """Publication, distribution and respondent counts from committed records."""
    row = conn.execute(text(
        'SELECT '
        " (SELECT count(*) FROM cq_manifest_releases r JOIN cq_campaigns c2 ON c2.release_id = r.id WHERE c2.id = :c) AS published,"
        ' (SELECT count(*) FROM cq_participants WHERE campaign_id = :c) AS distributed,'
        ' (SELECT count(DISTINCT respondent_user_id) FROM cq_sessions WHERE campaign_id = :c) AS respondents,'
        ' (SELECT count(*) FROM cq_sessions WHERE campaign_id = :c AND consented) AS consented,'
        ' (SELECT respondent_target FROM cq_publication_targets t JOIN cq_campaigns c3 ON c3.assessment_id = t.assessment_id WHERE c3.id = :c) AS target'),
        {'c': str(campaign_id)}).mappings().first()
    return {k: (int(v) if isinstance(v, int) else v) for k, v in dict(row).items()}


def _store(store=None):
    if store is not None:
        return store
    from sitewise.repositories.cq_repository import PostgresCqStore, get_cq_engine
    return PostgresCqStore(get_cq_engine())


def _authorise_fielding(store, owner, assessment_id, campaign_id, receipt):
    """Record this publication as authority to distribute this release.

    One append-only FIELDING ``AUTHORIZE`` row, bound to the release's manifest
    hash and to the notice hash of the disclosure the release carries. The
    binding is what makes the authority release-scoped: it cannot authorise a
    different questionnaire, and a republished release gets its own event rather
    than reusing this one.
    """
    from sitewise.services.cq_production_authority import owner_notice, record
    notice = owner_notice(campaign_id)
    with store.open(owner) as unit:
        campaign = unit.campaign(campaign_id)
        if campaign is None:
            raise CqRefused('CQ_CAMPAIGN_NOT_FOUND', 404)
        release = unit.release(campaign['release_id'])
        event = record(unit.session, actor_id=owner, assessment_id=assessment_id,
                       campaign_id=campaign_id, scope='FIELDING', action='AUTHORIZE',
                       receipt=receipt, expected_manifest_hash=release['manifest_hash'],
                       expected_notice_hash=notice['notice_hash'])
        unit.commit()
    return event


def _distribute(engine, store, owner, campaign_id):
    """Assign every eligible respondent, idempotently.

    ``add_participants`` is ``ON CONFLICT DO NOTHING``, so a repeated call adds
    nothing. ``inserted`` is measured before/after rather than inferred, because
    a retry that reports the total as if it were new work reads as duplication.
    """
    with engine.connect() as conn:
        ids = eligible_respondent_ids(conn, owner_user_id=owner)
        before = participant_count(conn, campaign_id)
    with store.open(owner) as unit:
        offered = unit.add_participants(campaign_id, ids)
        unit.commit()
    with engine.connect() as conn:
        after = participant_count(conn, campaign_id)
    return {'status': 'DISTRIBUTED', 'eligible': len(ids), 'offered': offered,
            'inserted': after - before, 'distributed': after}


def current_fielding(conn, campaign_id):
    """The latest FIELDING decision for this campaign, whatever it is.

    Deliberately not filtered to ``AUTHORIZE``: the caller has to distinguish
    "never decided" from "authorised" from "revoked", and a query that only ever
    returns authorisations cannot express the third case.
    """
    return conn.execute(text(
        "SELECT event_id, action FROM cq_release_authority_events "
        "WHERE campaign_id = :c AND scope = 'FIELDING' "
        "ORDER BY created_at DESC, event_no DESC LIMIT 1"),
        {'c': str(campaign_id)}).mappings().first()


def run_post_publication(*, assessment_id, campaign, owner_user_id, receipt=None,
                         store=None, engine=None):
    """Authorise distribution for this release, then assign eligible respondents.

    Called from the publish path after the release and campaign are committed,
    and from the owner's Retry Distribution action. Safe to call repeatedly:
    an existing ``AUTHORIZE`` is reused instead of duplicated, an explicit
    ``REVOKE`` is never overridden, and participant assignment is
    ``ON CONFLICT DO NOTHING``.
    """
    from sitewise.services.cq_privacy_policy import application_version
    owner = UUID(str(owner_user_id))
    aid = UUID(str(assessment_id))
    campaign_id = campaign['id']
    if engine is None:
        from sitewise.db.m2_session import get_m2_engine
        engine = get_m2_engine()
    store = _store(store)
    result = {'campaign_id': str(campaign_id), 'assessment_id': str(aid)}

    # The policy is bound from the application configuration, not inherited from
    # another campaign. Reported so the panel can name the version respondents
    # are answering under.
    result['privacy_policy'] = {'status': 'RELEASE_BOUND',
                                'source': 'APPLICATION',
                                'version': application_version()}

    with engine.connect() as conn:
        current = current_fielding(conn, campaign_id)

    if current is not None and current['action'] == 'REVOKE':
        # A revoked campaign stays revoked. Retrying distribution is a repair
        # action, not an appeal.
        result['fielding'] = {'status': 'REVOKED', 'event_id': str(current['event_id'])}
        result['distribution'] = {'status': 'REVOKED', 'code': 'CQ_FIELDING_REVOKED'}
    else:
        authorised = current is not None
        if authorised:
            result['fielding'] = {'status': 'ALREADY_AUTHORISED',
                                  'event_id': str(current['event_id'])}
        else:
            try:
                event = _authorise_fielding(store, owner, aid, campaign_id,
                                            receipt or PUBLISH_RECEIPT)
                authorised = True
                result['fielding'] = {'status': 'AUTHORISED', 'event_id': str(event['event_id'])}
            except CqRefused as exc:
                result['fielding'] = {'status': 'REFUSED', 'code': exc.code}

        if authorised:
            try:
                result['distribution'] = _distribute(engine, store, owner, campaign_id)
            except CqRefused as exc:
                result['distribution'] = {'status': 'FAILED', 'code': exc.code}
        else:
            # Only a structural refusal reaches here (a release that is not
            # ADOPTED cannot carry fielding authority). Neither of the removed
            # prerequisites can produce this branch.
            result['distribution'] = {'status': 'HELD',
                                      'code': result['fielding'].get('code')}

    with engine.connect() as conn:
        result['counts'] = distribution_counts(conn, campaign_id)
    return result


def read_distribution(*, assessment_id, campaign_id, owner_user_id, engine=None):
    """Read-only status for the owner's distribution panel."""
    from sitewise.services.cq_privacy_policy import application_version
    aid = UUID(str(assessment_id))
    if engine is None:
        from sitewise.db.m2_session import get_m2_engine
        engine = get_m2_engine()
    with engine.connect() as conn:
        current = current_fielding(conn, campaign_id)
        counts = distribution_counts(conn, campaign_id)
    return {
        'campaign_id': str(campaign_id),
        'assessment_id': str(aid),
        'privacy_policy': 'RELEASE_BOUND',
        'privacy_policy_version': application_version(),
        'fielding': (current['action'] if current else 'NONE'),
        'counts': counts,
    }
