"""CP08-V3 -- publication authorises distribution, with no prerequisites.

Pure unit tests. No database is opened, no network is touched and no file under
``backend/var`` is written: the store, the engine and the append-only ledger are
fakes, so the *decision* logic can be exercised without committing anything.

What these tests are able to prove, and what they are not
--------------------------------------------------------
Proven here:

* a campaign with **no** prior campaign, **no** prior FIELDING decision and
  **no** privacy draft distributes successfully -- the two removed requirements
  cannot be re-entered through any branch;
* publication writes exactly one release-bound FIELDING ``AUTHORIZE`` event and
  then assigns respondents;
* a retry writes no second event and inserts no duplicate participant;
* an explicit ``REVOKE`` is reported as revoked and never re-authorised;
* a distribution failure is reported, not raised, so a committed release stands;
* neither ``CQ_FIELDING_AUTHORIZATION_REQUIRED`` nor
  ``CQ_PRIVACY_POLICY_NOT_CONFIGURED`` is produced by any path.

Not proven here (verified only against a live database): that the rows actually
land, that RLS admits them, and that ``cq_participants`` has the unique
constraint the idempotency argument relies on. Those are integration facts, and
faking them would prove nothing about them.
"""
from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from sitewise.domain.cq_runtime import CqRefused
from sitewise.services import cq_distribution as dist
from sitewise.services import cq_privacy_policy as privacy

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')
CAMPAIGN = uuid4()
RELEASE = uuid4()

REMOVED_CODES = ('CQ_FIELDING_AUTHORIZATION_REQUIRED',
                 'CQ_PRIVACY_POLICY_NOT_CONFIGURED')


# -- fakes -------------------------------------------------------------------

class _Result:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def scalars(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)

    def scalar(self):
        return self._rows[0] if self._rows else None


class FakeConn:
    """Answers only the four queries ``cq_distribution`` actually issues."""

    def __init__(self, state):
        self.state = state

    def execute(self, statement, params=None):
        sql = str(statement)
        if 'AS published' in sql:
            return _Result([{'published': 1,
                             'distributed': len(self.state['participants']),
                             'respondents': 0, 'consented': 0, 'target': 100}])
        if 'cq_release_authority_events' in sql:
            event = self.state['fielding']
            return _Result([event] if event else [])
        if 'public.users' in sql:
            return _Result(list(self.state['eligible']))
        if 'cq_participants' in sql:
            return _Result([len(self.state['participants'])])
        raise AssertionError(f'unexpected query: {sql[:80]}')


class _Ctx:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self.value

    def __exit__(self, *exc):
        return False


class FakeEngine:
    def __init__(self, state):
        self.state = state

    def connect(self):
        return _Ctx(FakeConn(self.state))


class FakeUnit:
    def __init__(self, state):
        self.state = state
        self.session = object()

    def campaign(self, campaign_id):
        return {'id': campaign_id, 'release_id': RELEASE,
                'assessment_id': ASSESSMENT, 'owner_user_id': OWNER}

    def release(self, release_id):
        return {'id': release_id, 'manifest_hash': 'a' * 64,
                'source_class': 'ADOPTED'}

    def add_participants(self, campaign_id, ids):
        if self.state.get('distribution_error'):
            raise CqRefused(self.state['distribution_error'], 503)
        added = [i for i in ids if i not in self.state['participants']]
        self.state['participants'].update(added)
        return len(added)

    def commit(self):
        self.state['commits'] += 1


class FakeStore:
    def __init__(self, state):
        self.state = state

    def open(self, actor, role=None):
        return _Ctx(FakeUnit(self.state))


@pytest.fixture
def state(monkeypatch):
    """A brand-new assessment: nothing inherited, nothing configured."""
    state = {
        'fielding': None,
        'participants': set(),
        'eligible': [uuid4() for _ in range(3)],
        'events': [],
        'commits': 0,
        'distribution_error': None,
    }

    def fake_owner_notice(campaign_id):
        return {'contract_version': 'consent-notice/1', 'scope': 'PRODUCTION',
                'approval_state': 'APPROVED', 'approved_for_scope': True,
                'notice_hash': 'b' * 64, 'terms': privacy.application_terms()}

    def fake_record(conn, *, actor_id, assessment_id, campaign_id, scope, action,
                    receipt, expected_manifest_hash, expected_notice_hash=None,
                    report_mappings=None):
        event = {'event_id': str(uuid4()), 'scope': scope, 'action': action,
                 'campaign_id': str(campaign_id), 'receipt': receipt,
                 'manifest_hash': expected_manifest_hash,
                 'notice_hash': expected_notice_hash}
        state['events'].append(event)
        # A real append-only insert is immediately visible to the next read, so
        # the fake ledger has to be visible too -- otherwise a retry would look
        # like a first publication and this test would pass for the wrong reason.
        state['fielding'] = {'event_id': event['event_id'], 'action': action}
        return event

    from sitewise.services import cq_production_authority
    monkeypatch.setattr(cq_production_authority, 'owner_notice', fake_owner_notice)
    monkeypatch.setattr(cq_production_authority, 'record', fake_record)
    return state


def _run(state, **kwargs):
    return dist.run_post_publication(
        assessment_id=ASSESSMENT, campaign={'id': CAMPAIGN},
        owner_user_id=OWNER, store=FakeStore(state),
        engine=FakeEngine(state), **kwargs)


# -- CP01: the removed requirements ------------------------------------------

def test_inheritance_helpers_are_gone():
    """CP01/CP04: the historical dependency is removed, not disabled by a flag."""
    assert not hasattr(dist, 'inherit_privacy_policy')
    assert not hasattr(dist, 'owner_fielding_evidence')


def test_new_assessment_distributes_without_prior_campaign(state):
    """The core regression: a first-ever assessment distributes."""
    result = _run(state)
    assert result['fielding']['status'] == 'AUTHORISED'
    assert result['distribution']['status'] == 'DISTRIBUTED'
    assert result['distribution']['inserted'] == 3
    assert len(state['participants']) == 3
    assert len(state['events']) == 1


def test_no_removed_code_is_ever_emitted(state):
    """Neither removed requirement survives as a reachable outcome."""
    results = [_run(state)]

    state['fielding'] = {'event_id': str(uuid4()), 'action': 'REVOKE'}
    results.append(_run(state))

    state['fielding'] = None
    state['distribution_error'] = 'CQ_PARTICIPANT_WRITE_FAILED'
    results.append(_run(state))

    rendered = repr(results)
    for code in REMOVED_CODES:
        assert code not in rendered


def test_policy_is_bound_from_application_configuration(state):
    """CP02: one application policy, not a per-campaign draft."""
    result = _run(state)
    assert result['privacy_policy']['status'] == 'RELEASE_BOUND'
    assert result['privacy_policy']['source'] == 'APPLICATION'
    assert result['privacy_policy']['version'] == privacy.application_version()


def test_application_terms_keep_the_configured_retention():
    terms = privacy.application_terms()
    assert terms['retention_period'] == 24
    assert terms['retention_unit'] == 'MONTHS'
    # The retained 24-month terms must still satisfy the validator the runtime
    # uses, or the fallback would fail on the path it exists to unblock.
    privacy.validate(terms)


# -- CP03: release-bound authorisation ---------------------------------------

def test_authorisation_is_bound_to_the_release_and_notice(state):
    _run(state)
    event = state['events'][0]
    assert event['scope'] == 'FIELDING'
    assert event['action'] == 'AUTHORIZE'
    assert event['manifest_hash'] == 'a' * 64
    assert event['notice_hash'] == 'b' * 64
    assert str(CAMPAIGN) == event['campaign_id']
    assert 'published' in event['receipt']


def test_retry_writes_no_second_event_and_no_duplicate(state):
    first = _run(state)
    second = _run(state)
    assert first['distribution']['inserted'] == 3
    assert second['fielding']['status'] == 'ALREADY_AUTHORISED'
    assert second['distribution']['inserted'] == 0
    assert second['distribution']['distributed'] == 3
    assert len(state['events']) == 1
    assert len(state['participants']) == 3


def test_revoke_is_not_overridden_by_a_retry(state):
    """CP04: retrying distribution must not undo an explicit revoke."""
    state['fielding'] = {'event_id': str(uuid4()), 'action': 'REVOKE'}
    result = _run(state)
    assert result['fielding']['status'] == 'REVOKED'
    assert result['distribution']['status'] == 'REVOKED'
    assert state['events'] == []
    assert state['participants'] == set()


def test_distribution_failure_is_reported_not_raised(state):
    """Publication already committed; a failed distribution must not undo it."""
    state['distribution_error'] = 'CQ_PARTICIPANT_WRITE_FAILED'
    result = _run(state)
    assert result['fielding']['status'] == 'AUTHORISED'
    assert result['distribution'] == {'status': 'FAILED',
                                      'code': 'CQ_PARTICIPANT_WRITE_FAILED'}


def test_structural_refusal_still_holds_distribution(state, monkeypatch):
    """A release that cannot carry fielding authority is still refused.

    This is the one refusal that survives: it is about the release's class, not
    about privacy configuration or a historical decision.
    """
    from sitewise.services import cq_production_authority

    def refuse(*args, **kwargs):
        raise CqRefused('CQ_RELEASE_AUTHORITY_BINDING_INVALID', 409)

    monkeypatch.setattr(cq_production_authority, 'record', refuse)
    result = _run(state)
    assert result['fielding']['status'] == 'REFUSED'
    assert result['distribution']['status'] == 'HELD'
    assert result['distribution']['code'] == 'CQ_RELEASE_AUTHORITY_BINDING_INVALID'


# -- consent and access are preserved ----------------------------------------

def test_distribution_targets_only_eligible_respondents(state):
    """Access control is unchanged: the eligible set is what gets assigned."""
    _run(state)
    assert state['participants'] == set(state['eligible'])


def test_owner_notice_available_without_a_configured_draft():
    """A campaign with no draft file still yields a complete, hash-bound notice."""
    from sitewise.services.cq_production_authority import owner_notice
    notice = owner_notice(uuid4())
    assert notice['approval_state'] == 'APPROVED'
    assert notice['approved_for_scope'] is True
    assert notice['terms']['retention_period'] == 24
    assert len(notice['disclosures']) == len(privacy.REQUIRED)
    assert len(notice['notice_hash']) == 64
