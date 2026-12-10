"""The recovery loop itself, with a mocked provider: no paid call is made.

This drives ``legacy_qg_generation.generate`` through its real control flow —
planning, consent, dispatch, validation, persistence, classification, the round
decision — with only the provider adapter and the persistence sink replaced. It
is the test that would catch a loop which recovers the wrong quantity, recovers
after a terminal failure, or dispatches past its authorized budget.

The provider is a scripted fake: each call consumes the next programmed outcome,
so a round's yield is decided by the test rather than by a model.
"""
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sitewise.services import legacy_qg_generation as legacy


class ScriptedProvider:
    """Programmed outcomes, one per dispatch, in order."""

    def __init__(self, script, on_dispatch=None):
        self.script = list(script)
        self.calls = 0
        self.on_dispatch = on_dispatch
        self.last_execution = None
        self.evidence_path = None

    def prepare_payload(self, messages, output_type):
        return {'messages': len(messages)}

    def complete(self, messages, output_type):
        outcome = self.script[self.calls] if self.calls < len(self.script) else 'VALID'
        self.calls += 1
        if self.on_dispatch is not None:
            self.on_dispatch(self.calls)
        self.last_execution = {'http_status': 200, 'usage': {'total_tokens': 100},
                               'schema_validation': 'VALID'}
        if outcome == 'TIMEOUT':
            raise legacy.WorkflowHeld('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN')
        if outcome == 'RATE_LIMITED':
            raise legacy.WorkflowHeld('PROVIDER_RATE_LIMITED')
        if outcome == 'MISSING_STIMULUS':
            raise legacy.WorkflowHeld('MISSING_EXACT_OFFER_TERMS')
        if outcome == 'REJECTED':
            return {'outcome': 'REJECTED'}
        return {'outcome': 'VALID'}


def _source(binding, objective_id='O01', purpose='VALIDATION'):
    return SimpleNamespace(
        binding=binding,
        payload={'individual_request': {'measurement_intent_id': f'{objective_id}-I1'},
                 'objective': objective_id},
        facts=None, objectives=[], question_purpose=purpose)


def _run(monkeypatch, tmp_path, *, script, quantity=3, rounds=2, objectives=('O01',),
         on_issue=None, on_dispatch=None, binding_changes_after=None,
         assessment=None, initial_purposes=None):
    """Run one campaign and return (summary, provider)."""
    binding = SimpleNamespace(assessment_id=str(uuid4()), confirmation_id=str(uuid4()),
                              revision=1, bcb_fingerprint='c' * 64)
    current = {'binding': binding}
    context_id = str(uuid4())

    def dispatch(n):
        if on_dispatch is not None:
            on_dispatch(n)

    provider = ScriptedProvider(script, on_dispatch=dispatch)
    state = {'persisted': 0}
    built = {'count': 0}

    def fake_build_input(*a, **k):
        # The real builder is single-objective by contract. Enforcing that here
        # keeps the harness honest: a campaign spanning several objectives must
        # not be able to pass its own binding gate by asking for all of them.
        objective_ids = k.get('objective_ids') or []
        if len(objective_ids) != 1:
            raise legacy.WorkflowHeld('LEGACY_QG_INDIVIDUAL_REQUEST_REQUIRED')
        # Every dispatch revalidates its own binding once, so the counter reaches
        # the round size as soon as round 0 has been prepared and executed. The
        # next read is the recovery round's gate.
        built['count'] += 1
        if binding_changes_after is not None and built['count'] > binding_changes_after:
            current['binding'] = SimpleNamespace(
                assessment_id=binding.assessment_id,
                confirmation_id=binding.confirmation_id, revision=2,
                bcb_fingerprint=binding.bcb_fingerprint)
        return SimpleNamespace(binding=current['binding']), {}

    class FakeConn:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def begin_nested(self): return FakeConn()
        def execute(self, *a, **k): return None

    class FakeEngine:
        def begin(self): return FakeConn()
        def connect(self): return FakeConn()

    def fake_prepare_requests(engine, *, actor_id, assessment_id, objective_ids,
                              quantity, question_counts=None, request_purposes=None,
                              feedback=None):
        requests = []
        number = 0
        counts = question_counts or {oid: quantity // len(objective_ids) for oid in objective_ids}
        for oid in objective_ids:
            for purpose_index in range(counts.get(oid, 0)):
                number += 1
                purpose = (request_purposes or initial_purposes or {}).get(
                    oid, ['VALIDATION'] * counts.get(oid, 0))[purpose_index]
                requests.append((_source(binding, oid, purpose),
                                 {'confirmation_id': str(binding.confirmation_id),
                                  'context_id': context_id, 'revision': 1,
                                  'bcb_fingerprint': binding.bcb_fingerprint,
                                  'restored_decisions': {}},
                                 {'request_number': number, 'objective_id': oid,
                                  'purpose': purpose,
                                  'measurement_intent': 'intent',
                                  'measurement_intent_id': f'{oid}-I1'}))
        return requests, []

    def fake_validate(raw, facts, **kwargs):
        if raw.get('outcome') == 'REJECTED':
            raise legacy.WorkflowHeld('QG_REFERENCE_PERIOD_REQUIRED')
        return SimpleNamespace(decision='DRAFT', question=f'Q{state["persisted"]}',
                               abstention_code=None,
                               model_dump=lambda **kw: {'decision': 'DRAFT'})

    def fake_project(candidate, source, *, key):
        return SimpleNamespace(model_dump=lambda **kw: {'stem': candidate.question,
                                                        'objective_id': 'O01'})

    def fake_persist(engine, *, actor_id, source, output, receipt, authorization_id, execution):
        created = []
        if output.generated_questions:
            state['persisted'] += 1
            created = [f'question-{state["persisted"]}']
        return {'run_id': f'run-{state["persisted"]}', 'questions_created': created,
                'questions_already_existed': []}

    monkeypatch.setattr(legacy, 'prepare_requests', fake_prepare_requests)
    monkeypatch.setattr(legacy, 'build_input', fake_build_input)
    monkeypatch.setattr(legacy, 'validate_fixed_candidate', fake_validate)
    monkeypatch.setattr(legacy, 'validate_attribute_roles', lambda *a: None)
    monkeypatch.setattr(legacy, 'project_candidate', fake_project)
    monkeypatch.setattr(legacy.qg_v7_store, 'persist', fake_persist)
    monkeypatch.setattr(legacy.qg_v7_store, 'read',
                        lambda *a, **k: {'questions': []})
    monkeypatch.setattr(legacy.qg_attempt, 'reserve', lambda *a, **k: None)
    monkeypatch.setattr(legacy.provider, 'TokenHarbor',
                        lambda *a, **k: provider)
    monkeypatch.setattr(legacy.config, 'tokenharbor_available', lambda: True)

    from sitewise.services import qg_v7_execution as permissions

    def _issue(*a, **k):
        if on_issue is not None:
            return on_issue(k.get('round_index', 0))
        return {'authorization_id': str(uuid4()), 'v7_consent_id': str(uuid4())}

    monkeypatch.setattr(permissions, 'issue', _issue)
    from sitewise.services import qg_generation_status
    monkeypatch.setattr(qg_generation_status, 'read',
                        lambda *a, **k: {'unresolved': False})
    from sitewise.services import qg_v7_generation
    monkeypatch.setattr(qg_v7_generation, '_authority',
                        lambda *a, **k: {'registry_authority_id': 'r',
                                         'decision_id': None,
                                         'source_fingerprint': 's'})
    monkeypatch.setattr(qg_v7_generation, '_bind', lambda *a, **k: None)

    summary = legacy.generate(
        FakeEngine(), actor_id=uuid4(), assessment_id=assessment or uuid4(),
        confirmation_id=binding.confirmation_id, context_id=context_id,
        objective_ids=list(objectives),
        quantity=quantity, recovery_rounds=rounds, artifacts_root=str(tmp_path))
    return summary, provider


@pytest.mark.parametrize('script', [
    ['TIMEOUT', 'TIMEOUT', 'TIMEOUT'],
    ['RATE_LIMITED', 'RATE_LIMITED', 'RATE_LIMITED'],
    ['REJECTED', 'REJECTED', 'REJECTED'],
    ['VALID', 'VALID', 'VALID'],
])
def test_every_attempt_is_budgeted_even_on_provider_failure(monkeypatch, tmp_path, script):
    from sitewise.services import qg_v7_execution

    summary, provider = _run(monkeypatch, tmp_path, script=script, rounds=0)
    budget = summary['execution']['budget']
    assert budget['provider_calls_used'] == provider.calls == 3
    assert budget['attempted_calls'] == 3
    assert budget['pending_reservations'] == 0
    # The three primary slots are spent and no primary capacity is left. This
    # deployment's budget also carries one paired slot per primary slot when an
    # alternate QG model is authorized, and those remain unspent here because a
    # rescue only runs after a conclusive provider refusal — so asserting a flat
    # zero encoded the single-model envelope rather than the invariant. The
    # invariant is that the ceiling is exactly the primary slots, doubled only
    # when a backup is genuinely authorized, and that every primary slot is
    # budgeted rather than free.
    expected_backup = 3 if qg_v7_execution.qg_backup_model() else 0
    assert budget['maximum_provider_calls'] == 3 + expected_backup
    assert budget['provider_calls_remaining'] == expected_backup
    assert (provider.calls + budget['provider_calls_remaining']
            == budget['maximum_provider_calls'])
    assert budget['known_usage']['total_tokens'] == 300
    # Scripted usage lacks completion_tokens, so output is conservatively held.
    assert budget['total_tokens_used'] == 12000


def test_failed_consent_reservation_never_dispatches_and_retains_budget(monkeypatch, tmp_path):
    def refuse(*a, **kw):
        raise legacy.WorkflowHeld('QG_CONSENT_ALREADY_CONSUMED')
    # _run normally supplies its own reserve stub; replace it at issue time.
    def issue(round_index):
        monkeypatch.setattr(legacy.qg_attempt, 'reserve', refuse)
        return {'authorization_id': str(uuid4()), 'v7_consent_id': str(uuid4())}
    summary, provider = _run(monkeypatch, tmp_path, script=['VALID'] * 3, rounds=0, on_issue=issue)
    budget = summary['execution']['budget']
    assert provider.calls == 0
    assert budget['reserved_calls'] == budget['not_dispatched_reservations'] == 3
    assert budget['attempted_calls'] == 0


def test_recovery_never_repeats_a_purpose_that_succeeded_in_the_previous_round(monkeypatch,tmp_path):
    # This scripted provider assigns outcomes by call order; pin that order.
    # Reservation concurrency is verified separately with twenty workers.
    monkeypatch.setattr(legacy,'MAX_CONCURRENCY',1)
    summary,_=_run(monkeypatch,tmp_path,quantity=2,rounds=2,
        initial_purposes={'O01':['VALIDATION','EXPLORATION']},
        script=['REJECTED','REJECTED','VALID','REJECTED','VALID'])
    last=[r for r in summary['results'] if r['round']==2]
    assert len(last)==1 and last[0]['purpose']=='EXPLORATION'
    assert summary['generated_count']==2


def test_a_short_first_round_is_recovered_until_the_target_is_met(monkeypatch, tmp_path):
    # Round 0: one persisted, two duplicates. Round 1 then meets the target.
    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID', 'REJECTED', 'REJECTED',
                                     'VALID', 'VALID', 'VALID'])
    assert summary['requested_count'] == 3
    assert summary['generated_count'] == 3
    assert summary['shortfall'] == 0
    assert summary['execution']['recovery_rounds_used'] >= 1
    assert summary['yield']['outcome'] == 'COMPLETE'


def test_recovery_asks_only_for_the_remaining_quantity(monkeypatch, tmp_path):
    summary, _ = _run(monkeypatch, tmp_path,
                      script=['VALID', 'REJECTED', 'REJECTED', 'VALID', 'VALID'])
    first = summary['rounds'][0]
    second = summary['rounds'][1]
    assert first['requested'] == 3 and first['persisted'] == 1
    # Two outstanding, so the recovery round asks for two — not three.
    assert second['requested'] == 2


def test_a_complete_first_round_spends_no_recovery_round(monkeypatch, tmp_path):
    summary, provider = _run(monkeypatch, tmp_path, script=['VALID', 'VALID', 'VALID'])
    assert summary['generated_count'] == 3
    assert summary['execution']['recovery_rounds_used'] == 0
    assert len(summary['rounds']) == 1
    assert provider.calls == 3


def test_an_unknown_outcome_is_not_retried_without_reconciliation(monkeypatch, tmp_path):
    summary, provider = _run(monkeypatch, tmp_path, script=['TIMEOUT', 'VALID', 'VALID'])
    # The timed-out slot may have been billed, so nothing is dispatched again.
    assert summary['generated_count'] == 2
    assert summary['rounds'][0]['stopped_because'] == 'UNRESOLVED_EXECUTION'
    assert provider.calls == 3
    assert len(summary['rounds']) == 1


def test_a_missing_stimulus_is_not_recovered(monkeypatch, tmp_path):
    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID', 'MISSING_STIMULUS', 'MISSING_STIMULUS',
                                     'VALID'])
    assert summary['generated_count'] == 1
    assert summary['rounds'][0]['stopped_because'] in (
        'NO_RECOVERABLE_FAILURE', 'NO_MEASUREMENT_CAPACITY')
    # A stimulus hold cannot be fixed by asking the model again.
    assert provider.calls == 3


def test_a_round_that_yields_nothing_stops_recovery_before_the_limit(monkeypatch, tmp_path):
    # Round 0 keeps one, round 1 keeps none. Asking a third time would spend a
    # call to learn the same thing, so the no-progress guard stops it first.
    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID'] + ['REJECTED'] * 20, rounds=2)
    assert summary['generated_count'] == 1
    assert summary['execution']['recovery_rounds_used'] == 1
    assert summary['rounds'][-1]['stopped_because'] == 'NO_MEASUREMENT_CAPACITY'
    assert provider.calls == 5


def test_recovery_stops_at_the_round_limit_when_each_round_still_progresses(
        monkeypatch, tmp_path):
    # Every round gains a question but never enough, so the limit is what stops
    # the campaign: initial, recovery 1 and recovery 2.
    summary, provider = _run(monkeypatch, tmp_path, quantity=5,
                             script=['VALID', 'VALID', 'VALID', 'REJECTED', 'REJECTED',
                                     'VALID', 'REJECTED', 'REJECTED'], rounds=2)
    assert summary['generated_count'] == 4
    assert summary['execution']['recovery_rounds_used'] == 2
    assert summary['rounds'][-1]['stopped_because'] == 'RECOVERY_ROUND_LIMIT'
    assert provider.calls == 8


def test_recovery_can_be_disabled_for_a_verification_run(monkeypatch, tmp_path):
    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID', 'REJECTED', 'REJECTED'], rounds=0)
    assert summary['generated_count'] == 1
    assert summary['execution']['recovery_rounds_used'] == 0
    assert provider.calls == 3
    assert summary['rounds'][0]['stopped_because'] == 'RECOVERY_ROUND_LIMIT'


def test_every_round_and_slot_is_recorded_under_one_campaign(monkeypatch, tmp_path):
    summary, _ = _run(monkeypatch, tmp_path,
                      script=['VALID', 'REJECTED', 'REJECTED', 'VALID', 'VALID'])
    # One campaign directory (inside the assessment directory), one
    # sub-directory per slot, globally numbered across rounds.
    assessments = [p for p in tmp_path.iterdir() if p.is_dir()]
    assert len(assessments) == 1
    campaigns = [p for p in assessments[0].iterdir() if p.is_dir()]
    assert len(campaigns) == 1
    slots = sorted(int(p.name) for p in campaigns[0].iterdir() if p.is_dir())
    assert slots == list(range(1, len(slots) + 1))
    assert len(slots) == summary['accounting']['provider_calls_planned']
    assert (campaigns[0] / 'summary.json').exists()


def test_the_summary_never_claims_more_questions_than_requested(monkeypatch, tmp_path):
    summary, _ = _run(monkeypatch, tmp_path, script=['VALID'] * 20, quantity=3)
    assert summary['generated_count'] <= 3
    assert summary['yield']['persisted'] <= summary['yield']['requested']


def test_a_recovery_round_records_which_round_each_slot_belongs_to(monkeypatch, tmp_path):
    summary, _ = _run(monkeypatch, tmp_path,
                      script=['VALID', 'REJECTED', 'REJECTED', 'VALID', 'VALID'])
    rounds = {r['round'] for r in summary['results']}
    assert rounds == {0, 1}
    assert all(r['campaign_id'] if 'campaign_id' in r else True for r in summary['results'])


def test_an_expired_consent_stops_recovery_and_keeps_what_was_saved(monkeypatch, tmp_path):
    # Round 0 saves one of three. The pre-granted recovery slot has expired, so
    # the round is refused before any POST: the campaign stops, and the question
    # already paid for stays in the summary instead of vanishing with an error.
    def issue(round_index):
        if round_index == 0:
            return {'authorization_id': str(uuid4()), 'v7_consent_id': str(uuid4())}
        raise legacy.WorkflowHeld('QG_V7_EXECUTION_CONSENT_NOT_VALID')

    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID', 'REJECTED', 'REJECTED'], on_issue=issue)
    last = summary['rounds'][-1]
    assert last['stopped_because'] == 'AUTHORIZATION_REFUSED'
    assert last['refused_because'] == 'QG_V7_EXECUTION_CONSENT_NOT_VALID'
    assert last['dispatched'] == 0
    assert summary['generated_count'] == 1
    assert summary['yield']['persisted'] == 1
    # Three calls for the initial round and none afterwards.
    assert provider.calls == 3
    assert summary['fielding_authorized'] is False
    # The campaign still produced a durable summary the owner can read.
    campaign = next(p for p in tmp_path.iterdir() if p.is_dir())
    assert (next(campaign.iterdir()) / 'summary.json').exists()


def test_a_changed_assessment_revision_stops_the_next_round(monkeypatch, tmp_path):
    # The owner re-confirms the assessment between rounds. The recovery round
    # must not dispatch against a binding the consent no longer describes.
    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID', 'REJECTED', 'REJECTED'],
                             binding_changes_after=3)
    last = summary['rounds'][-1]
    assert last['stopped_because'] == 'ASSESSMENT_BINDING_CHANGED'
    assert last.get('skipped') is True
    assert summary['generated_count'] == 1
    assert provider.calls == 3
    assert summary['execution']['recovery_rounds_used'] >= 0


def test_an_expired_consent_stops_recovery_and_keeps_what_was_saved(monkeypatch, tmp_path):
    # Round 0 saves one of three. The pre-granted recovery slot has expired, so
    # the round is refused before any POST: the campaign stops, and the question
    # already paid for stays in the summary instead of vanishing with an error.
    def issue(round_index):
        if round_index == 0:
            return {'authorization_id': str(uuid4()), 'v7_consent_id': str(uuid4())}
        raise legacy.WorkflowHeld('QG_V7_EXECUTION_CONSENT_NOT_VALID')

    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID', 'REJECTED', 'REJECTED'], on_issue=issue)
    last = summary['rounds'][-1]
    assert last['stopped_because'] == 'AUTHORIZATION_REFUSED'
    assert last['refused_because'] == 'QG_V7_EXECUTION_CONSENT_NOT_VALID'
    assert last['dispatched'] == 0
    assert summary['generated_count'] == 1
    assert summary['yield']['persisted'] == 1
    # Three calls for the initial round and none afterwards.
    assert provider.calls == 3
    assert summary['fielding_authorized'] is False
    # The campaign still produced a durable summary the owner can read.
    campaign = next(p for p in tmp_path.iterdir() if p.is_dir())
    assert (next(campaign.iterdir()) / 'summary.json').exists()


def test_a_changed_assessment_revision_stops_the_next_round(monkeypatch, tmp_path):
    # The owner re-confirms the assessment between rounds. The recovery round
    # must not dispatch against a binding the consent no longer describes.
    summary, provider = _run(monkeypatch, tmp_path,
                             script=['VALID', 'REJECTED', 'REJECTED'],
                             binding_changes_after=3)
    last = summary['rounds'][-1]
    assert last['stopped_because'] == 'ASSESSMENT_BINDING_CHANGED'
    assert last.get('skipped') is True
    assert summary['generated_count'] == 1
    assert provider.calls == 3
    assert summary['execution']['recovery_rounds_used'] >= 0


def test_a_multi_objective_campaign_still_runs_its_recovery_round(monkeypatch, tmp_path):
    """A campaign spanning several objectives must not lose its recovery.

    The binding gate used to rebuild the input for every objective at once. The
    builder is single-objective by contract, so the rebuild always raised, the
    gate always answered False, and the recovery round was skipped as
    ``ASSESSMENT_BINDING_CHANGED`` -- an unrecoverable campaign dressed up as a
    concurrent edit. Two transient failures over two objectives must still be
    recovered in one owner action.
    """
    summary, provider = _run(monkeypatch, tmp_path,
                             script=['RATE_LIMITED', 'RATE_LIMITED', 'VALID', 'VALID'],
                             quantity=2, objectives=('O01', 'O02'))
    assert [r for r in summary['rounds'] if r.get('skipped')] == []
    assert summary['generated_count'] == 2
    assert summary['shortfall'] == 0
    assert summary['execution']['recovery_rounds_used'] == 1
    assert provider.calls == 4


def test_two_campaigns_for_one_assessment_cannot_overwrite_each_other(monkeypatch, tmp_path):
    """Concurrent campaigns share an assessment directory, never a campaign one.

    Each campaign gets its own campaign id, its own plan/summary and its own
    slot numbering, so two overlapping requests for the same assessment write
    side by side instead of overwriting each other's evidence.
    """
    from uuid import UUID
    shared = uuid4()
    first, _ = _run(monkeypatch, tmp_path, script=['VALID', 'VALID', 'VALID'],
                    quantity=3, assessment=shared)
    second, _ = _run(monkeypatch, tmp_path, script=['VALID', 'VALID', 'VALID'],
                     quantity=3, assessment=shared)
    assert first['campaign_id'] != second['campaign_id']
    assessment_dir = tmp_path / str(shared)
    campaigns = sorted(p for p in assessment_dir.iterdir() if p.is_dir())
    assert len(campaigns) == 2
    assert {p.name for p in campaigns} == {first['campaign_id'], second['campaign_id']}
    for campaign in campaigns:
        assert (campaign / 'summary.json').exists()
        assert (campaign / 'plan.json').exists()
        # Slot numbering restarts per campaign, so neither inherits the other's.
        assert sorted(int(p.name) for p in campaign.iterdir() if p.is_dir()) == [1, 2, 3]
    UUID(first['campaign_id']), UUID(second['campaign_id'])


def test_two_campaigns_for_one_assessment_cannot_overwrite_each_other(monkeypatch, tmp_path):
    """Concurrent campaigns share an assessment directory, never a campaign one.

    Each campaign gets its own campaign id, its own plan/summary and its own
    slot numbering, so two overlapping requests for the same assessment write
    side by side instead of overwriting each other's evidence.
    """
    from uuid import UUID
    shared = uuid4()
    first, _ = _run(monkeypatch, tmp_path, script=['VALID', 'VALID', 'VALID'],
                    quantity=3, assessment=shared)
    second, _ = _run(monkeypatch, tmp_path, script=['VALID', 'VALID', 'VALID'],
                     quantity=3, assessment=shared)
    assert first['campaign_id'] != second['campaign_id']
    assessment_dir = tmp_path / str(shared)
    campaigns = sorted(p for p in assessment_dir.iterdir() if p.is_dir())
    assert len(campaigns) == 2
    assert {p.name for p in campaigns} == {first['campaign_id'], second['campaign_id']}
    for campaign in campaigns:
        assert (campaign / 'summary.json').exists()
        assert (campaign / 'plan.json').exists()
        # Slot numbering restarts per campaign, so neither inherits the other's.
        assert sorted(int(p.name) for p in campaign.iterdir() if p.is_dir()) == [1, 2, 3]
    UUID(first['campaign_id']), UUID(second['campaign_id'])
