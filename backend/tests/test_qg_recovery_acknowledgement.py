"""A terminal unknown outcome must be releasable by the owner, and only by them.

Why this test exists
--------------------
``qg_generation_status.read`` already released its hold when a valid
acknowledgement was present, and the read side was tested. The write side was
not: ``prepare`` refused on ``unresolved`` *before* it looked at any
acknowledgement, and ``grant`` reaches the consent table only through
``prepare``. A campaign that timed out was therefore held forever, because the
only record that could release it was the one the released path would have
written.

These tests pin the three boundaries that make the repair safe rather than
merely permissive:

* no acknowledgement still refuses, so an ordinary preview abandons nothing;
* an acknowledgement never releases a dispatch that is still in flight, because
  that dispatch may yet land and re-dispatching it pays twice;
* the acknowledgement must name exactly the dispatches that are blocking, so it
  cannot be widened into a standing permission.
"""
from types import SimpleNamespace

import pytest

from sitewise.project1.contracts import WorkflowHeld
from sitewise.services import qg_generation_status
from sitewise.services import qg_v7_execution
from sitewise.services import qg_v7_generation
from sitewise.project1 import qg_v7_input
from sitewise.services import legacy_qg_generation

OWNER = '11111111-1111-4111-8111-111111111111'
ASSESSMENT = '22222222-2222-4222-8222-222222222222'
CONFIRMATION = '33333333-3333-4333-8333-333333333333'
CONTEXT = '44444444-4444-4444-8444-444444444444'
UNKNOWN = ['aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
           'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb']


class _Result:
    def scalar_one(self):
        return 0

    def scalar(self):
        return 0

    def mappings(self):
        return SimpleNamespace(all=lambda: [])


class _Conn:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a, **k):
        return _Result()


class _Engine:
    def connect(self):
        return _Conn()

    def begin(self):
        return _Conn()


def _source():
    binding = SimpleNamespace(assessment_id=ASSESSMENT, confirmation_id=CONFIRMATION,
                              revision=1, bcb_fingerprint='f' * 64)
    objective = SimpleNamespace(objective_id='O01', eligible=lambda: True,
                                approved_measurement={'measurement_id': 'm',
                                                      'measurement_version': 1},
                                measurement_basis='DECLARED')
    return SimpleNamespace(binding=binding, objectives=[objective],
                           payload={'individual_request': {'measurement_intent_id': 'I1'}},
                           policy=SimpleNamespace(selected_objective_ids=['O01']))


def _install(monkeypatch, *, unresolved, blocking, in_flight, reserved=16, requests=1,
             active_ack=None):
    source = _source()
    monkeypatch.setattr(qg_v7_input, 'build_input',
                        lambda *a, **k: (source, {'confirmation_id': CONFIRMATION,
                                                  'context_id': CONTEXT, 'revision': 1}))
    monkeypatch.setattr(qg_generation_status, 'read', lambda *a, **k: {
        'unresolved': unresolved, 'attempts': [], 'generation_scope': None,
        'active_recovery_acknowledgement': active_ack,
        'blocking_unknown_authorization_ids': list(blocking),
        'pending_authorization_ids': list(in_flight),
        'dispatch_accounting': {'reserved_dispatches': reserved}})

    def fake_requests(engine, *, actor_id, assessment_id, objective_ids, quantity,
                      question_counts=None, request_purposes=None, feedback=None):
        out = []
        for number in range(requests):
            out.append((source,
                        {'confirmation_id': CONFIRMATION, 'context_id': CONTEXT,
                         'revision': 1, 'bcb_fingerprint': 'f' * 64,
                         'restored_decisions': {}},
                        {'request_number': number + 1, 'objective_id': 'O01',
                         'purpose': 'VALIDATION', 'measurement_intent_id': 'I1'}))
        return out, []

    monkeypatch.setattr(legacy_qg_generation, 'prepare_requests', fake_requests)
    monkeypatch.setattr(qg_v7_generation, '_bind', lambda *a, **k: None)
    monkeypatch.setattr(qg_v7_generation, '_authority', lambda *a, **k: {
        'registry_authority_id': 'r', 'decision_id': 'd', 'source_fingerprint': 's'})
    monkeypatch.setattr(qg_v7_execution, 'adopted', lambda conn: True)
    monkeypatch.setattr(qg_v7_execution, 'objective_execution_blockers',
                        lambda conn, oid: [])


def _prepare(ack=None, *, quantity=1, model='deepseek-v4.1-flash:free'):
    return qg_v7_execution.prepare(_Engine(), actor_id=OWNER, assessment_id=ASSESSMENT,
                                   objective_ids=['O01'], quantity=quantity, model=model,
                                   recovery_acknowledgement=ack)


def test_unresolved_without_acknowledgement_still_holds(monkeypatch):
    """The default stays closed: an ordinary preview abandons nothing."""
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[])
    with pytest.raises(WorkflowHeld) as held:
        _prepare()
    assert str(held.value) == 'QG_EXECUTION_UNRESOLVED_CHECK_STATUS'


def test_acknowledgement_never_releases_an_in_flight_dispatch(monkeypatch):
    """A dispatch still running may land; abandoning it would pay twice."""
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[UNKNOWN[0]])
    ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
           'authorization_ids': list(UNKNOWN)}
    with pytest.raises(WorkflowHeld) as held:
        _prepare(ack)
    assert str(held.value) == 'QG_EXECUTION_UNRESOLVED_CHECK_STATUS'


def test_acknowledgement_must_name_exactly_the_blocking_dispatches(monkeypatch):
    """A narrower or wider claim is refused, so the ack cannot be a blank cheque."""
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[])
    partial = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
               'authorization_ids': [UNKNOWN[0]]}
    with pytest.raises(WorkflowHeld) as held:
        _prepare(partial)
    assert str(held.value) == 'QG_RECOVERY_ACK_SCOPE_MISMATCH'
    # The refusal must say what was wrong, not merely that something was: the
    # owner otherwise cannot tell a stale id list from a wrong workflow.
    assert held.value.detail['expected_count'] == 2
    assert held.value.detail['supplied_count'] == 1
    assert held.value.detail['missing'] == [UNKNOWN[1]]
    assert held.value.detail['unexpected'] == []

    wider = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
             'authorization_ids': UNKNOWN + ['cccccccc-cccc-4ccc-8ccc-cccccccccccc']}
    with pytest.raises(WorkflowHeld) as held:
        _prepare(wider)
    assert str(held.value) == 'QG_RECOVERY_ACK_SCOPE_MISMATCH'
    assert held.value.detail['unexpected'] == ['cccccccc-cccc-4ccc-8ccc-cccccccccccc']


def test_acknowledgement_is_refused_when_nothing_is_outstanding(monkeypatch):
    """The decision describes a real condition; it is not a reusable token."""
    _install(monkeypatch, unresolved=False, blocking=[], in_flight=[])
    ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
           'authorization_ids': list(UNKNOWN)}
    with pytest.raises(WorkflowHeld) as held:
        _prepare(ack)
    assert str(held.value) == 'QG_RECOVERY_ACKNOWLEDGEMENT_NOT_APPLICABLE'


def test_binding_named_by_the_caller_must_match_the_workflow(monkeypatch):
    """An ack cannot be re-pointed at another assessment."""
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[])
    ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
           'authorization_ids': list(UNKNOWN),
           'assessment_id': '99999999-9999-4999-8999-999999999999'}
    with pytest.raises(WorkflowHeld) as held:
        _prepare(ack)
    assert str(held.value) == 'QG_RECOVERY_ACK_BINDING_MISMATCH'
    # Which field disagreed, so a mis-pointed decision is not confused with a
    # stale set of dispatches.
    assert held.value.detail['field'] == 'assessment_id'


def test_valid_acknowledgement_releases_the_hold_and_discloses_the_ceiling(monkeypatch):
    """The recovery campaign gets a full envelope on top of spent dispatches.

    Prior dispatches keep their consumed authority, so the cumulative ceiling is
    ``reserved + this plan``. The granted slot count is still exactly the slots
    that will be inserted, which is why this widens bookkeeping and not
    authority.
    """
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[], reserved=16)
    ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
           'authorization_ids': list(UNKNOWN)}
    result = _prepare(ack)
    manifest = result['manifest']
    # One request, one slot per authorized round: initial + MAX_RECOVERY_ROUNDS.
    assert len(manifest['calls']) == 1 * (1 + qg_v7_execution.MAX_RECOVERY_ROUNDS)
    assert manifest['cumulative_dispatch_ceiling'] == 16 + len(manifest['calls'])
    assert manifest['prior_reserved_dispatches'] == 16
    # The disclosed call ceiling covers every consented slot, not just the primary
    # ones: when this deployment has authorized an alternate QG model, the paired
    # backup slots are consented slots too and a rescue spends real allowance, so
    # a ceiling that ignored them would be exceeded by the first rescued slot.
    # Reading the backup list rather than assuming it is empty keeps this true in
    # both configurations instead of pinning the single-model case.
    disclosed_backups = len(manifest.get('backup_calls') or [])
    assert manifest['execution_limits']['maximum_provider_calls'] == \
        len(manifest['calls']) + disclosed_backups
    assert manifest['execution_limits'].get('maximum_backup_calls') == disclosed_backups
    assert result['ready_for_consent'] is True
    # The acknowledgement is normalised to the server's binding, not the
    # caller's, and carried into the manifest the owner then grants.
    stored = manifest['recovery_acknowledgement']
    assert stored['owner_user_id'] == OWNER
    assert stored['assessment_id'] == ASSESSMENT
    assert stored['confirmation_id'] == CONFIRMATION
    assert stored['context_id'] == CONTEXT
    assert stored['authorization_ids'] == sorted(UNKNOWN)


def test_a_recovery_may_ask_for_more_questions_than_it_has_requests(monkeypatch):
    """``quantity`` counts questions; ``requests`` counts dispatch envelopes.

    The two were compared directly, so any recovery whose question count
    exceeded its request count was refused with BINDING_MISMATCH. That is the
    ordinary shape of a plan — several questions per objective — so the refusal
    was reachable by every real campaign, and it named the acknowledgement as
    the fault. The owner then had no way to tell a wrong acknowledgement from a
    wrong comparison, because both produced the same code.
    """
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[], reserved=16,
             requests=1)
    ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
           'authorization_ids': list(UNKNOWN)}
    result = _prepare(ack, quantity=5)
    manifest = result['manifest']
    assert manifest['requested_question_count'] == 5
    assert len(manifest['requests']) == 1
    assert result['ready_for_consent'] is True


def test_acknowledgement_survives_into_the_consent_block(monkeypatch):
    """``grant`` must persist the same acknowledgement ``prepare`` disclosed."""
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[], reserved=16)
    ack = {'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
           'authorization_ids': list(UNKNOWN)}
    preview = _prepare(ack)
    captured = []

    class Recording(_Conn):
        def execute(self, statement, params=None):
            if params and 'block' in params:
                captured.append(params['block'])
            return _Result()

    class RecordingEngine(_Engine):
        def begin(self):
            return Recording()

    qg_v7_execution.grant(RecordingEngine(), actor_id=OWNER, assessment_id=ASSESSMENT,
                          objective_ids=['O01'], quantity=1,
                          model='deepseek-v4.1-flash:free',
                          manifest_sha256=preview['manifest_sha256'], granted=True,
                          request_id='55555555-5555-4555-8555-555555555555',
                          recovery_acknowledgement=ack)
    import json
    blocks = [json.loads(block) for block in captured]
    assert blocks, 'grant wrote no consent rows'
    for block in blocks:
        assert block['recovery_acknowledgement']['authorization_ids'] == sorted(UNKNOWN)
        assert (block['recovery_acknowledgement']['cumulative_dispatch_ceiling']
                == preview['manifest']['cumulative_dispatch_ceiling'])


# -- the retry scope must agree that an acknowledged slot is recoverable ----
def _campaign(campaign_id, *, slots):
    """One campaign whose slots are ``(authorization_id, objective, reason)``.

    Slot identity is ``(objective, purpose, ordinal)``, so two failures for the
    same objective collapse to the latest verdict. Distinct objectives are
    therefore how two independently-classified slots are modelled.
    """
    requests, results = [], []
    for auth, objective, reason in slots:
        request = {'authorization_id': auth, 'objective_id': objective,
                   'purpose': 'VALIDATION', 'ordinal': 0, 'round': 0}
        requests.append(request)
        results.append({**request, 'cloud_attempted': True,
                        'validation_result': 'EXECUTION_FAILED', 'reason': reason})
    return {'campaign_id': campaign_id, 'scope_id': 'shared-scope', 'kind': 'INITIAL',
            'plan': {'requests': requests, 'requested_count': len(requests)},
            'summary': {'requested_count': len(requests), 'rounds': []},
            'results': results}


def test_scope_promotes_only_the_acknowledged_slot_to_recoverable():
    """A timeout stops blocking once the owner abandons it; a refusal does not.

    The retry surface reads ``eligible`` from this scope, so a hold that the
    status read has released must also stop suppressing the slot here — or the
    owner is told "nothing to retry" by the panel while the workflow is no
    longer held, which is a dead end with no control that clears it.
    """
    from sitewise.services import qg_generation_scope as scope
    campaigns = [_campaign('c1', slots=[
        ('a-timeout', 'O01', 'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN'),
        ('a-mismatch', 'O04', 'PROVIDER_MODEL_MISMATCH')])]
    before = scope.compute(campaigns)
    assert before['eligible'] == 0
    assert before['unknown'] == 1

    after = scope.compute(campaigns, acknowledged_authorizations={'a-timeout'})
    assert after['unknown'] == 0
    assert after['eligible'] == 1
    assert [s['objective_id'] for s in after['eligible_slots']] == ['O01']
    # The genuine refusal stays terminal: an acknowledgement is not a way to
    # re-dispatch a condition the provider will answer the same way again.
    assert after['terminal'] == 1
    promoted = [s for s in after['outstanding_slots']
                if s['category'] == 'ACKNOWLEDGED_UNAVAILABLE_OUTPUT']
    assert len(promoted) == 1


def test_a_spent_envelope_is_not_inherited_by_a_later_campaign(monkeypatch):
    """An exhausted ceiling must not truncate the next campaign to zero slots.

    Inheritance exists so a continuation of the same campaign keeps one
    cumulative budget. Carried into an unrelated later campaign it would
    truncate that campaign's slot list to nothing and report "no executable
    scope" — the original dead end, reached by a different route.
    """
    _install(monkeypatch, unresolved=False, blocking=[], in_flight=[], reserved=16,
             active_ack={'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
                         'authorization_ids': sorted(UNKNOWN),
                         'cumulative_dispatch_ceiling': 16})
    result = _prepare()
    manifest = result['manifest']
    assert len(manifest['calls']) == 1 * (1 + qg_v7_execution.MAX_RECOVERY_ROUNDS)
    assert 'recovery_acknowledgement' not in manifest
    assert result['ready_for_consent'] is True


def test_a_live_envelope_is_still_inherited(monkeypatch):
    """While capacity remains, the decision keeps governing the campaign."""
    _install(monkeypatch, unresolved=False, blocking=[], in_flight=[], reserved=16,
             active_ack={'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
                         'authorization_ids': sorted(UNKNOWN),
                         'cumulative_dispatch_ceiling': 19})
    manifest = _prepare()['manifest']
    assert manifest['cumulative_dispatch_ceiling'] == 19
    assert len(manifest['calls']) == 3


def test_an_inherited_acknowledgement_cannot_answer_a_new_unknown(monkeypatch):
    """One decision must not become a standing permission.

    The inherited acknowledgement answered an earlier set of dispatches. If it
    could also release a *new* unknown outcome, a single past decision would
    silently authorize abandoning every future failure on the assessment.
    """
    _install(monkeypatch, unresolved=True, blocking=UNKNOWN, in_flight=[],
             reserved=16,
             active_ack={'decision': 'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY',
                         'authorization_ids': ['dddddddd-dddd-4ddd-8ddd-dddddddddddd'],
                         'cumulative_dispatch_ceiling': 40})
    with pytest.raises(WorkflowHeld) as held:
        _prepare()
    assert str(held.value) == 'QG_EXECUTION_UNRESOLVED_CHECK_STATUS'
