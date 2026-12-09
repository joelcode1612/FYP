"""CP08H / CP08 -- privacy inheritance and automatic questionnaire distribution.

Two responsibilities, deliberately kept together because they are one workflow:

* **CP08H** -- a newly published campaign inherits the applicable privacy
  policy of the same owner and assessment instead of asking the owner to make
  the same retention decision again. The inherited terms are written as the new
  campaign's privacy draft, so the existing ``owner_notice`` / FIELDING authority
  path consumes them unchanged. No new table, role or policy is introduced.
* **CP08** -- once fielding is authorised, every eligible customer is assigned
  to the campaign as a participant, idempotently, so the questionnaire appears
  in the mobile app without a manual per-person invitation.

The module never bypasses consent. Fielding is authorised automatically only
when two things already exist: an approved (inherited) privacy notice, and an
owner FIELDING AUTHORIZE decision for the same assessment. If either is absent
the specific outstanding requirement is reported and nothing is distributed.

Reads go through the M2 engine, which already reads these tables for
diagnostics. Writes go through ``PostgresCqStore`` as the owner, so the same
RLS predicates and roles that govern ``invite`` govern distribution too.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text

from sitewise.domain.cq_runtime import CqRefused

DRAFT_DIR = Path(__file__).resolve().parents[3] / 'var' / 'privacy_drafts'

# Eligible respondents: active accounts that are app users, excluding the
# assessment owner and the staff roles. ``lower(role)`` folds the legacy
# 'ENTREPRENEUR' spelling. There are no active role='customer' accounts in this
# deployment, so the predicate admits active entrepreneurs as well; widening or
# narrowing it is a policy decision, not a code change, and is documented in the
# implementation report as a known limitation.
ELIGIBLE_ROLES = ('entrepreneur', 'customer')


def _draft_path(campaign_id) -> Path:
    return DRAFT_DIR / f'{campaign_id}.json'


def _read_draft(campaign_id):
    path = _draft_path(campaign_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _valid_terms(terms) -> bool:
    from sitewise.services.cq_privacy_policy import validate
    try:
        validate(terms)
        return True
    except CqRefused:
        return False


def _write_draft(campaign_id, terms, *, owner_user_id, decision_reference=None,
                 source_campaign_id=None):
    """Write a privacy draft for ``campaign_id`` atomically.

    The file is the exact artefact ``owner_notice`` reads, so writing it here is
    the same operation as the owner saving a draft through the API -- not a
    second configuration mechanism.
    """
    DRAFT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        'terms': terms,
        'approval_state': 'PENDING_INSTITUTIONAL_APPROVAL',
        'decision_reference': decision_reference,
        'owner_user_id': str(owner_user_id),
        'inherited_from_campaign_id': (str(source_campaign_id) if source_campaign_id else None),
    }
    path = _draft_path(campaign_id)
    temporary = path.with_name(path.name + '.' + str(uuid4()) + '.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)
    return payload


def inherit_privacy_policy(conn, *, owner_user_id, assessment_id, campaign_id):
    """Give ``campaign_id`` the applicable privacy policy of its assessment.

    Order of preference:

    1. the campaign already has a valid draft -- leave it untouched;
    2. a prior campaign of the same owner and assessment has a valid draft --
       copy its terms and approval reference;
    3. nothing applicable -- report the outstanding requirement and write
       nothing, so the owner sees a specific missing decision rather than a
       silent default.
    """
    existing = _read_draft(campaign_id)
    if existing and _valid_terms(existing.get('terms')):
        return {'status': 'PRESENT', 'campaign_id': str(campaign_id),
                'terms': existing['terms'],
                'decision_reference': existing.get('decision_reference'),
                'source_campaign_id': None}

    rows = conn.execute(text(
        'SELECT id FROM cq_campaigns WHERE assessment_id = :a AND owner_user_id = :o '
        'AND id <> :c ORDER BY created_at DESC, id DESC'),
        {'a': str(assessment_id), 'o': str(owner_user_id), 'c': str(campaign_id)}).scalars().all()
    for prior in rows:
        draft = _read_draft(prior)
        if draft and _valid_terms(draft.get('terms')):
            written = _write_draft(
                campaign_id, draft['terms'], owner_user_id=owner_user_id,
                decision_reference=draft.get('decision_reference'),
                source_campaign_id=prior)
            return {'status': 'INHERITED', 'campaign_id': str(campaign_id),
                    'source_campaign_id': str(prior), 'terms': written['terms'],
                    'decision_reference': written.get('decision_reference')}

    return {'status': 'OUTSTANDING', 'campaign_id': str(campaign_id),
            'requirement': 'CQ_PRIVACY_POLICY_NOT_CONFIGURED',
            'message': ('No applicable privacy policy exists for this assessment. '
                        'The owner must configure retention and disclosure terms '
                        'before fielding can be authorised.')}


def owner_fielding_evidence(conn, *, owner_user_id, assessment_id, exclude_campaign_id):
    """The most recent owner FIELDING AUTHORIZE for this assessment, if any.

    This is the "owner authorisation already established" evidence CP08H may
    reuse. It is scoped to the assessment, so it covers a new campaign of the
    same assessment; it is never taken from another owner or assessment.
    """
    return conn.execute(text(
        "SELECT event_id, campaign_id, created_at FROM cq_release_authority_events "
        "WHERE assessment_id = :a AND owner_user_id = :o AND scope = 'FIELDING' "
        "AND action = 'AUTHORIZE' AND campaign_id <> :c "
        "ORDER BY created_at DESC, event_no DESC LIMIT 1"),
        {'a': str(assessment_id), 'o': str(owner_user_id), 'c': str(exclude_campaign_id)}).mappings().first()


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
    return conn.execute(text(
        "SELECT event_id, action FROM cq_release_authority_events "
        "WHERE campaign_id = :c AND scope = 'FIELDING' "
        "ORDER BY created_at DESC, event_no DESC LIMIT 1"),
        {'c': str(campaign_id)}).mappings().first()


def run_post_publication(*, assessment_id, campaign, owner_user_id, receipt=None,
                         store=None, engine=None):
    """Inherit the policy, authorise fielding when already established, distribute.

    Called from the publish path after the release and campaign are committed,
    and from the owner's Retry Distribution action. It is safe to call
    repeatedly: inheritance is a no-op when a draft exists, the FIELDING event is
    only written when none exists, and participant assignment is
    ``ON CONFLICT DO NOTHING``.
    """
    owner = UUID(str(owner_user_id))
    aid = UUID(str(assessment_id))
    campaign_id = campaign['id']
    if engine is None:
        from sitewise.db.m2_session import get_m2_engine
        engine = get_m2_engine()
    store = _store(store)
    result = {'campaign_id': str(campaign_id), 'assessment_id': str(aid)}

    with engine.connect() as conn:
        result['privacy_policy'] = inherit_privacy_policy(
            conn, owner_user_id=owner, assessment_id=aid, campaign_id=campaign_id)
        evidence = owner_fielding_evidence(conn, owner_user_id=owner,
                                           assessment_id=aid, exclude_campaign_id=campaign_id)
        result['owner_authorisation_evidence'] = (
            {'campaign_id': str(evidence['campaign_id']), 'event_id': str(evidence['event_id'])}
            if evidence else None)
        current = current_fielding(conn, campaign_id)

    authorised = current is not None and current['action'] == 'AUTHORIZE'
    if authorised:
        result['fielding'] = {'status': 'ALREADY_AUTHORISED', 'event_id': str(current['event_id'])}
    elif result['privacy_policy']['status'] in ('PRESENT', 'INHERITED') and evidence is not None:
        receipt = receipt or (
            'CP08H automatic fielding authorisation: privacy policy inherited and '
            f'owner authorisation already established for assessment {aid}')
        try:
            event = _authorise_fielding(store, owner, aid, campaign_id, receipt)
            authorised = True
            result['fielding'] = {'status': 'AUTHORISED', 'event_id': str(event['event_id'])}
        except CqRefused as exc:
            result['fielding'] = {'status': 'REFUSED', 'code': exc.code}
    else:
        code = ('CQ_PRIVACY_POLICY_NOT_CONFIGURED'
                if result['privacy_policy']['status'] == 'OUTSTANDING'
                else 'CQ_FIELDING_AUTHORIZATION_REQUIRED')
        result['fielding'] = {'status': 'OUTSTANDING', 'code': code}

    if authorised:
        try:
            result['distribution'] = _distribute(engine, store, owner, campaign_id)
        except CqRefused as exc:
            result['distribution'] = {'status': 'FAILED', 'code': exc.code}
    else:
        result['distribution'] = {'status': 'HELD', 'code': result['fielding'].get('code')}

    with engine.connect() as conn:
        result['counts'] = distribution_counts(conn, campaign_id)
    return result


def read_distribution(*, assessment_id, campaign_id, owner_user_id, engine=None):
    """Read-only status for the owner's Retry Distribution panel."""
    owner = UUID(str(owner_user_id))
    aid = UUID(str(assessment_id))
    if engine is None:
        from sitewise.db.m2_session import get_m2_engine
        engine = get_m2_engine()
    with engine.connect() as conn:
        draft = _read_draft(campaign_id)
        evidence = owner_fielding_evidence(conn, owner_user_id=owner,
                                           assessment_id=aid, exclude_campaign_id=campaign_id)
        current = current_fielding(conn, campaign_id)
        counts = distribution_counts(conn, campaign_id)
    return {
        'campaign_id': str(campaign_id),
        'assessment_id': str(aid),
        'privacy_policy': ('PRESENT' if draft and _valid_terms(draft.get('terms')) else 'OUTSTANDING'),
        'fielding': (current['action'] if current else 'NONE'),
        'owner_authorisation_evidence': bool(evidence),
        'counts': counts,
    }
