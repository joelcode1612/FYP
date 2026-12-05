"""Bounded automatic shortfall recovery: classification, budget and planning.

No provider call and no database write is made here. Every test exercises the
decision layer the generator delegates to, which is where the two properties the
specification insists on actually live:

* a campaign never persists more unique questions than were requested;
* a campaign never dispatches more provider calls than were authorized.

The generator's own orchestration is covered by
``tests/test_cp_qg_recovery_generation.py`` with a mocked adapter.
"""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sitewise.services import qg_recovery as rec
from sitewise.services.qg_recovery import (
    COMPLETE, RECONCILE_FIRST, RECOVERABLE, TERMINAL, Budget, classify, next_round,
    recovery_targets, remaining_by_objective, total,
)


# -- classification (CP-03) -------------------------------------------------

@pytest.mark.parametrize('code', [
    'PROVIDER_RATE_LIMITED', 'PROVIDER_TEMPORARILY_UNAVAILABLE', 'PROVIDER_HTTP_REJECTED'])
def test_transient_provider_failures_are_recoverable(code):
    verdict = classify('PROVIDER_EXECUTION_FAILED', code)
    assert verdict['disposition'] == RECOVERABLE
    assert verdict['category'] == 'TRANSIENT_PROVIDER'
    assert verdict['recoverable'] is True


@pytest.mark.parametrize('code', [
    'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN', 'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN'])
def test_unknown_execution_outcome_must_be_reconciled_first(code):
    verdict = classify('PROVIDER_EXECUTION_FAILED', code)
    assert verdict['disposition'] == RECONCILE_FIRST
    assert verdict['recoverable'] is False


@pytest.mark.parametrize('code', [
    'QG_REFERENCE_PERIOD_REQUIRED', 'QG_RESPONSE_CARDINALITY', 'QG_RANGE_OVERLAP',
    'QG_UNDECLARED_FULFILMENT_MODE', 'QG_FIXED_OPTION_SCHEMA_INVALID',
    'PROVIDER_SCHEMA_MISMATCH'])
def test_correctable_validation_failures_are_recoverable_with_feedback(code):
    verdict = classify('VALIDATION_REJECTED', code)
    assert verdict['disposition'] == RECOVERABLE
    assert verdict['category'] == 'CORRECTABLE_VALIDATION'
    # The next call has to be told what was wrong, not merely asked again.
    assert verdict['feedback']
    assert code not in verdict['feedback']


@pytest.mark.parametrize('code', [
    'MISSING_EXACT_OFFER_TERMS', 'SERVICE_MODEL_CONFLICT', 'PROVIDER_CREDENTIALS_REJECTED',
    'PROVIDER_NOT_CONFIGURED', 'QG_V7_EXECUTION_CONSENT_REQUIRED',
    'QG_CONSENT_ALREADY_CONSUMED', 'QG_OBJECTIVE_NOT_MEASURABLE',
    'QG_POPULATION_NOT_DECLARED'])
def test_terminal_failures_are_not_recovered(code):
    verdict = classify('PROVIDER_EXECUTION_FAILED', code)
    assert verdict['disposition'] == TERMINAL
    assert verdict['recoverable'] is False
    assert verdict['feedback'] is None


def test_duplicate_rejection_is_recoverable_only_as_a_distinct_measurement():
    verdict = classify('DUPLICATE_REJECTED', 'QG_DUPLICATE_EXISTING_QUESTION')
    assert verdict['disposition'] == RECOVERABLE
    assert verdict['category'] == 'DUPLICATE'
    assert 'distinct' in verdict['feedback'].lower()


def test_already_existing_question_is_not_a_recovery_target():
    # It is a duplicate of something already in the pool, so another dispatch
    # cannot produce a new question and must not be paid for.
    verdict = classify('ALREADY_EXISTED', 'QG_DUPLICATE_EXISTING_QUESTION')
    assert verdict['disposition'] == TERMINAL


def test_persistence_failure_is_reconciled_before_any_new_dispatch():
    verdict = classify('PERSISTENCE_FAILED', None)
    assert verdict['disposition'] == RECONCILE_FIRST
    assert verdict['category'] == 'PERSISTENCE'


def test_abstention_is_a_result_not_a_failure_to_retry():
    verdict = classify('ABSTAINED', 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE')
    assert verdict['disposition'] == TERMINAL
    assert verdict['category'] == 'ABSTAINED'


def test_persisted_slot_is_complete():
    verdict = classify('SUCCESSFULLY_PERSISTED', None)
    assert verdict['disposition'] == COMPLETE
    assert verdict['recoverable'] is False


@pytest.mark.parametrize('code,expected', [
    ('MISSING_EXACT_OFFER_TERMS', 'STIMULUS_HELD'),
    ('ADDITIONAL_OBJECTIVE_NOT_AUTHORIZED', 'OBJECTIVE_HELD'),
    ('QG_V7_EXECUTION_CONSENT_REQUIRED', 'AUTHORIZATION'),
])
def test_held_before_dispatch_is_categorised_by_what_the_owner_must_change(code, expected):
    assert classify('HELD_BEFORE_DISPATCH', code)['category'] == expected


def test_every_failure_category_has_a_readable_label():
    for code in ('PROVIDER_RATE_LIMITED', 'QG_REFERENCE_PERIOD_REQUIRED',
                 'MISSING_EXACT_OFFER_TERMS', 'QG_DUPLICATE_EXISTING_QUESTION',
                 'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN'):
        verdict = classify('PROVIDER_EXECUTION_FAILED', code)
        assert verdict['label']
        assert verdict['label'] in rec.CATEGORY_LABELS.values()


# -- remaining quantity (CP-02) ---------------------------------------------

def test_remaining_is_requested_minus_persisted_and_never_negative():
    assert remaining_by_objective({'O01': 5, 'O02': 3}, {'O01': 2, 'O02': 7}) == {
        'O01': 3, 'O02': 0}


def test_remaining_is_independent_per_objective():
    # One objective over-delivering must not cancel another's shortfall.
    remaining = remaining_by_objective({'O01': 2, 'O02': 4}, {'O01': 2, 'O02': 1})
    assert remaining == {'O01': 0, 'O02': 3}
    assert total(remaining) == 3


def test_only_persisted_questions_reduce_the_remaining_quantity():
    # Nothing persisted yet: generated-but-withheld and duplicates are not
    # questions, so they cannot shorten the next round.
    assert remaining_by_objective({'O01': 4}, {}) == {'O01': 4}


# -- budget (CP-04) ---------------------------------------------------------

def test_budget_refuses_the_dispatch_that_would_exceed_the_call_ceiling():
    budget = Budget(maximum_provider_calls=2, maximum_total_tokens=8000)
    assert budget.can_dispatch()[0] is True
    budget.charge({'total_tokens': 100})
    budget.charge({'total_tokens': 100})
    allowed, reason = budget.can_dispatch()
    assert allowed is False
    assert reason == 'EXECUTION_BUDGET_EXHAUSTED'
    assert budget.calls_remaining == 0


def test_budget_refuses_a_dispatch_that_would_exceed_the_token_ceiling():
    budget = Budget(maximum_provider_calls=10, maximum_total_tokens=4000)
    budget.charge({'total_tokens': 3000})
    allowed, reason = budget.can_dispatch(estimated_tokens=2000)
    assert allowed is False
    assert reason == 'TOKEN_BUDGET_EXHAUSTED'


def test_budget_snapshot_reports_what_is_left_not_only_what_was_spent():
    budget = Budget(maximum_provider_calls=3, maximum_total_tokens=12000)
    budget.charge({'total_tokens': 1000}, objective_id='O01')
    snapshot = budget.snapshot()
    assert snapshot['provider_calls_used'] == 1
    assert snapshot['provider_calls_remaining'] == 2
    assert snapshot['total_tokens_remaining'] == 11000
    assert snapshot['calls_by_objective'] == {'O01': 1}


# -- round decision (CP-02) -------------------------------------------------

def _verdict(disposition, objective_id='O01', purpose='VALIDATION', feedback=None):
    return {'disposition': disposition, 'objective_id': objective_id,
            'purpose': purpose, 'feedback': feedback}


def test_a_met_target_stops_before_a_budget_question_is_asked():
    decision = next_round(round_index=0, maximum_rounds=2, remaining={'O01': 0},
                          verdicts=[], budget=Budget(0, 0), unresolved=False, progress=True)
    assert decision['run'] is False
    assert decision['stopped_because'] == 'TARGET_MET'


def test_an_unresolved_execution_blocks_a_paid_recovery():
    decision = next_round(round_index=0, maximum_rounds=2, remaining={'O01': 2},
                          verdicts=[_verdict(RECONCILE_FIRST)],
                          budget=Budget(9, 36000), unresolved=True, progress=True)
    assert decision['run'] is False
    assert decision['stopped_because'] == 'UNRESOLVED_EXECUTION'


def test_the_recovery_round_limit_is_enforced():
    decision = next_round(round_index=2, maximum_rounds=2, remaining={'O01': 2},
                          verdicts=[_verdict(RECOVERABLE)], budget=Budget(9, 36000),
                          unresolved=False, progress=True)
    assert decision['run'] is False
    assert decision['stopped_because'] == 'RECOVERY_ROUND_LIMIT'


def test_no_recoverable_failure_stops_recovery():
    decision = next_round(round_index=0, maximum_rounds=2, remaining={'O01': 2},
                          verdicts=[_verdict(TERMINAL)], budget=Budget(9, 36000),
                          unresolved=False, progress=True)
    assert decision['run'] is False
    assert decision['stopped_because'] == 'NO_RECOVERABLE_FAILURE'


def test_a_round_that_produced_nothing_means_no_measurement_capacity_remains():
    decision = next_round(round_index=1, maximum_rounds=2, remaining={'O01': 2},
                          verdicts=[_verdict(RECOVERABLE)], budget=Budget(9, 36000),
                          unresolved=False, progress=False)
    assert decision['run'] is False
    assert decision['stopped_because'] == 'NO_MEASUREMENT_CAPACITY'


def test_a_spent_call_budget_stops_recovery():
    spent = Budget(1, 4000)
    spent.charge({'total_tokens': 500})
    decision = next_round(round_index=0, maximum_rounds=2, remaining={'O01': 2},
                          verdicts=[_verdict(RECOVERABLE)], budget=spent,
                          unresolved=False, progress=True)
    assert decision['run'] is False
    assert decision['stopped_because'] == 'EXECUTION_BUDGET_EXHAUSTED'


def test_a_recovery_round_is_bounded_by_the_remaining_call_budget():
    decision = next_round(round_index=0, maximum_rounds=2, remaining={'O01': 5},
                          verdicts=[_verdict(RECOVERABLE) for _ in range(5)],
                          budget=Budget(3, 12000), unresolved=False, progress=True)
    assert decision['run'] is True
    assert decision['requested'] == 3


def test_recovery_targets_only_retry_slots_whose_failure_was_recoverable():
    verdicts = [_verdict(RECOVERABLE, 'O01'), _verdict(TERMINAL, 'O02')]
    targets = recovery_targets(remaining={'O01': 2, 'O02': 2},
                               verdicts=verdicts, budget=Budget(10, 40000))
    assert targets == {'O01': 1}
    assert 'O02' not in targets


def test_recovery_targets_cannot_exceed_the_call_budget():
    verdicts = [_verdict(RECOVERABLE, 'O01') for _ in range(4)]
    targets = recovery_targets(remaining={'O01': 4}, verdicts=verdicts,
                               budget=Budget(2, 8000))
    assert targets == {'O01': 2}


# -- the two invariants, simulated end to end -------------------------------

def _simulate(requested, persisted_per_round, budget, max_rounds=2):
    """Replay the generator's decision loop without dispatching anything.

    Mirrors the real order: the initial round runs, then the loop asks whether a
    recovery round should follow. Returns the persisted totals and the number of
    *recovery* rounds used, which is the number the limit applies to.
    """
    persisted = {}
    for objective_id, wanted in requested.items():
        gain = min(wanted, persisted_per_round)
        persisted[objective_id] = gain
        for _ in range(gain):
            budget.charge({'total_tokens': 100}, objective_id=objective_id)
    round_index = 0
    while True:
        remaining = remaining_by_objective(requested, persisted)
        verdicts = [_verdict(RECOVERABLE, oid) for oid, count in remaining.items()
                    for _ in range(count)]
        decision = next_round(round_index=round_index, maximum_rounds=max_rounds,
                              remaining=remaining, verdicts=verdicts, budget=budget,
                              unresolved=False, progress=True)
        if not decision['run']:
            return persisted, round_index
        targets = recovery_targets(remaining=remaining, verdicts=verdicts, budget=budget)
        if not targets:
            return persisted, round_index
        for objective_id, count in targets.items():
            gain = min(count, persisted_per_round)
            persisted[objective_id] = persisted.get(objective_id, 0) + gain
            for _ in range(gain):
                budget.charge({'total_tokens': 100}, objective_id=objective_id)
        round_index += 1
        if round_index > 10:  # pragma: no cover - guards a broken loop, not a case
            raise AssertionError('recovery did not terminate')


def test_recovery_never_persists_more_than_was_requested():
    persisted, _ = _simulate({'O01': 5}, persisted_per_round=4, budget=Budget(30, 120000))
    assert persisted['O01'] <= 5


def test_recovery_never_dispatches_more_calls_than_were_authorized():
    budget = Budget(maximum_provider_calls=4, maximum_total_tokens=16000)
    persisted, recovery_rounds = _simulate({'O01': 9}, persisted_per_round=1, budget=budget)
    assert budget.calls <= 4
    assert recovery_rounds <= 2
    assert persisted['O01'] <= 9


def test_recovery_terminates_at_the_round_limit_when_every_round_is_short():
    persisted, recovery_rounds = _simulate({'O01': 9}, persisted_per_round=1,
                                           budget=Budget(30, 120000))
    # One initial round plus the two authorized recovery rounds, then stop.
    assert recovery_rounds == 2
    assert persisted['O01'] == 3


def test_a_complete_first_round_needs_no_recovery():
    persisted, recovery_rounds = _simulate({'O01': 2}, persisted_per_round=5,
                                           budget=Budget(30, 120000))
    assert recovery_rounds == 0
    assert persisted['O01'] == 2


# -- consent envelope (CP-04) ------------------------------------------------

def test_the_envelope_discloses_one_slot_per_request_per_authorized_round():
    from sitewise.services.qg_v7_execution import envelope_limits
    limits = envelope_limits(initial_calls=4)
    rounds = 1 + rec.MAX_RECOVERY_ROUNDS
    assert limits['maximum_recovery_rounds'] == 2
    assert limits['initial_provider_calls'] == 4
    assert limits['maximum_provider_calls'] == 4 * rounds
    assert limits['maximum_total_tokens'] == 4 * rounds * limits['maximum_output_tokens']
    assert limits['spending_limit_enforced'] is True
    # Twelve authorized calls may never buy more than four questions: recovery
    # re-spends calls on the same shortfall, so the two ceilings differ.
    assert limits['maximum_questions'] == 4
    assert limits['maximum_questions'] < limits['maximum_provider_calls']


def test_slot_descriptors_are_distinct_per_round_and_ordinal():
    from sitewise.services.qg_v7_execution import call_binding
    binding = SimpleNamespace(assessment_id=str(uuid4()), confirmation_id=str(uuid4()),
                              revision=3, bcb_fingerprint='a' * 64)
    source = SimpleNamespace(binding=binding,
                             policy=SimpleNamespace(selected_objective_ids=['O01']),
                             payload={'individual_request': {}})
    provenance = {'context_id': str(uuid4())}
    authority = {'registry_authority_id': 'r', 'decision_id': None}
    digests = {call_binding(source, provenance, authority, 'm', objective_id='O01',
                            round_index=r, purpose='VALIDATION', ordinal=o)['input_sha256']
               for r in range(3) for o in range(2)}
    # Six slots, six distinct consent keys: no slot can consume another's row.
    assert len(digests) == 6


def test_a_slot_descriptor_is_stable_across_repeated_planning():
    from sitewise.services.qg_v7_execution import call_binding
    binding = SimpleNamespace(assessment_id=str(uuid4()), confirmation_id=str(uuid4()),
                              revision=3, bcb_fingerprint='b' * 64)
    source = SimpleNamespace(binding=binding,
                             policy=SimpleNamespace(selected_objective_ids=['O01']),
                             payload={'individual_request': {}})
    provenance = {'context_id': str(uuid4())}
    authority = {'registry_authority_id': 'r', 'decision_id': None}
    first = call_binding(source, provenance, authority, 'm', objective_id='O01',
                         round_index=1, purpose='VALIDATION', ordinal=0)
    again = call_binding(source, provenance, authority, 'm', objective_id='O01',
                         round_index=1, purpose='VALIDATION', ordinal=0)
    # prepare() and grant() each recompute the manifest; a descriptor that moved
    # between them would make the granted row unreachable.
    assert first == again


def test_campaign_totals_keep_the_requested_count_separate_from_dispatches():
    from sitewise.services.legacy_qg_generation import campaign_totals
    rounds = [
        {'round': 0, 'dispatched': 5, 'accounting': {
            'requested_count': 5, 'planned_executable': 5, 'terminal_executable': 5,
            'persisted_count': 3, 'outcome_counts': {},
            'outcomes': [{'request_number': i, 'outcome': 'SUCCESSFULLY_PERSISTED',
                          'objective_id': 'O01', 'purpose': 'VALIDATION', 'reason': None,
                          'question_ids': ['q']} for i in range(1, 4)] +
                        [{'request_number': i, 'outcome': 'DUPLICATE_REJECTED',
                          'objective_id': 'O01', 'purpose': 'VALIDATION',
                          'reason': 'QG_DUPLICATE_EXISTING_QUESTION', 'question_ids': []}
                         for i in (4, 5)]}},
        {'round': 1, 'dispatched': 2, 'accounting': {
            'requested_count': 2, 'planned_executable': 2, 'terminal_executable': 2,
            'persisted_count': 2, 'outcome_counts': {},
            'outcomes': [{'request_number': i, 'outcome': 'SUCCESSFULLY_PERSISTED',
                          'objective_id': 'O01', 'purpose': 'VALIDATION', 'reason': None,
                          'question_ids': ['q']} for i in (1, 2)]}},
    ]
    totals = campaign_totals(5, rounds, [])
    assert totals['requested_count'] == 5
    assert totals['persisted_count'] == 5
    assert totals['shortfall'] == 0
    assert totals['rounds_completed'] == 2
    # Seven dispatches for five questions is the honest number.
    assert totals['provider_calls_planned'] == 7
    assert totals['failure_categories'] == {'DUPLICATE': 2}
    assert totals['yield_percent'] == 100


def test_a_legacy_over_delivery_never_reports_more_than_full_yield():
    """One legacy request could return two questions, so saved rows can exceed
    the requested quantity. Yield is the completion ratio, so it stops at 100%
    and the surplus is reported as ``over_delivered`` instead of as 150%."""
    from sitewise.services.legacy_qg_generation import campaign_accounting, campaign_totals
    results = [{'request_number': 1, 'outcome': 'SUCCESSFULLY_PERSISTED',
                'objective_id': 'O01', 'persisted_question_ids': ['a', 'b']},
               {'request_number': 2, 'outcome': 'SUCCESSFULLY_PERSISTED',
                'objective_id': 'O01', 'persisted_question_ids': ['c', 'd']}]
    round_account = campaign_accounting(4, [], results, results, finished=True)
    assert round_account['persisted_count'] == 4
    totals = campaign_totals(4, [{'round': 0, 'dispatched': 2, 'accounting': round_account}], [])
    assert totals['shortfall'] == 0
    assert totals['yield_percent'] == 100

    # A real surplus: two questions saved for one request.
    surplus = [{'request_number': 1, 'outcome': 'SUCCESSFULLY_PERSISTED',
                'objective_id': 'O01', 'persisted_question_ids': ['a', 'b']}]
    surplus_round = campaign_accounting(1, [], surplus, surplus, finished=True)
    surplus_totals = campaign_totals(1, [{'round': 0, 'dispatched': 1,
                                          'accounting': surplus_round}], [])
    assert surplus_totals['persisted_count'] == 2
    assert surplus_totals['yield_percent'] == 100
    assert surplus_totals['over_delivered'] == 1
    assert surplus_totals['shortfall'] == 0
