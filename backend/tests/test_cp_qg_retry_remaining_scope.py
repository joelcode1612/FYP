"""Mandate O — a retry generates only the remaining eligible missing questions.

Every claim the owner asked to have verified is quantitative, so each test here
replays the generator's own decision functions against synthetic campaign
artifacts. Nothing in this module dispatches a provider call, spends a consent
slot or writes a question row: the campaign shape is the one
``qg_generation_status.read`` derives, and ``qg_generation_scope.compute`` is
pure over it by construction.

The scenarios are the five the owner named, in the order named:

    10 requested, 9 saved   -> a retry may ask for at most 1
    10 requested, 7 saved   -> a retry may ask for at most 3
    10 requested, 10 saved  -> no retry is required
    retry fails             -> the previously saved questions are unchanged
    retry succeeds          -> the cumulative saved count increases by exactly
                               the number the retry persisted
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from sitewise.project1.contracts import WorkflowHeld
from sitewise.services import legacy_qg_generation as legacy
from sitewise.services.qg_generation_scope import (
    INITIAL,
    MANUAL_RECOVERY,
    assert_plan_matches_scope,
    bind_recovery_slots,
    compute,
    rebind_requests,
    slot_ordinals_from_scope,
)
from sitewise.services.qg_recovery import (
    RECONCILE_FIRST,
    RECOVERABLE,
    Budget,
    next_round,
    recovery_targets,
    remaining_by_objective,
    total,
)

TRANSIENT = 'PROVIDER_RATE_LIMITED'
UNKNOWN = 'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN'
SCHEMA = 'QG_FIXED_OPTION_SCHEMA_INVALID'

SAVED = 'SAVED'
FAILED = 'FAILED'
UNKNOWN_KIND = 'UNKNOWN'
SCHEMA_KIND = 'SCHEMA'

DISPOSITION = {
    TRANSIENT: RECOVERABLE,
    SCHEMA: RECOVERABLE,
    UNKNOWN: RECONCILE_FIRST,
}
KIND_REASON = {FAILED: TRANSIENT, SCHEMA_KIND: SCHEMA, UNKNOWN_KIND: UNKNOWN}


def campaign(campaign_id, kinds, *, scope_id='scope-1', recovery_of=None,
             objective='O01', purpose='VALIDATION', first_ordinal=0):
    """One campaign artifact in the shape the scope reader consumes.

    ``kinds`` is one entry per planned measurement slot, so a ten-question
    request is ten slots whether nine of them saved or none did. ``first_ordinal``
    lets a retry campaign address the parent's slot numbers, which is what the
    server does; passing zero models the old behaviour and is used only to prove
    that addressing matters.
    """
    requests, results, saved = [], [], {}
    for index, kind in enumerate(kinds):
        authorization = f'{campaign_id}-{index}'
        requests.append({'authorization_id': authorization,
                         'objective_id': objective, 'purpose': purpose,
                         'ordinal': first_ordinal + index, 'round': 0})
        if kind == SAVED:
            question = f'q-{campaign_id}-{index}'
            saved[authorization] = {question}
            results.append({'authorization_id': authorization,
                            'validation_result': 'VALID',
                            'persisted_question_ids': [question],
                            'cloud_attempted': True})
        else:
            results.append({'authorization_id': authorization,
                            'validation_result': 'EXECUTION_FAILED',
                            'reason': KIND_REASON[kind], 'cloud_attempted': True})
    artifact = {
        'campaign_id': campaign_id,
        'summary': {'requested_count': len(kinds), 'scope_id': scope_id,
                    'recovery_of_campaign_id': recovery_of,
                    'maximum_recovery_rounds': 2, 'rounds': [{'round': 0}]},
        'plan': {'requested_count': len(kinds), 'scope_id': scope_id,
                 'recovery_of_campaign_id': recovery_of, 'requests': requests},
        'results': results,
        'ids': {r['authorization_id'] for r in requests},
        'kind': MANUAL_RECOVERY if recovery_of else INITIAL,
        'scope_id': scope_id,
        'created_at': 0,
        'issued_at': 0,
    }
    return artifact, saved


def _verdicts(artifact):
    """This round's per-slot verdicts, as the generator builds them."""
    out = []
    for result in artifact['results']:
        if result.get('persisted_question_ids'):
            continue
        out.append({'disposition': DISPOSITION[result['reason']],
                    'objective_id': 'O01', 'purpose': 'VALIDATION',
                    'feedback': None})
    return out


def _next_round(scope, artifact, requested, *, round_index=0, budget=None,
                progress=True):
    """Ask the generator's own recovery decision for the next round."""
    remaining = remaining_by_objective({'O01': requested},
                                       {'O01': scope['persisted_unique']})
    verdicts = _verdicts(artifact)
    unresolved = any(v['disposition'] == RECONCILE_FIRST for v in verdicts)
    budget = budget or Budget(30, 120_000)
    decision = next_round(round_index=round_index, maximum_rounds=2,
                          remaining=remaining, verdicts=verdicts,
                          budget=budget, unresolved=unresolved, progress=progress)
    targets = (recovery_targets(remaining=remaining, verdicts=verdicts,
                                budget=budget)
               if decision['run'] else {})
    return remaining, decision, targets


# -- the five scenarios the owner named -------------------------------------

def test_requested_ten_saved_nine_retries_at_most_one():
    initial, saved = campaign('initial', [SAVED] * 9 + [FAILED])
    scope = compute([initial], persisted_by_authorization=saved)

    assert (scope['original_requested'], scope['persisted_unique']) == (10, 9)
    assert scope['outstanding'] == 1
    assert scope['eligible'] == 1

    remaining, decision, targets = _next_round(scope, initial, 10)

    assert remaining == {'O01': 1}
    assert decision['run'] is True and decision['requested'] == 1
    assert targets == {'O01': 1}
    assert total(targets) <= scope['eligible']


def test_requested_ten_saved_seven_retries_at_most_three():
    initial, saved = campaign('initial', [SAVED] * 7 + [FAILED] * 3)
    scope = compute([initial], persisted_by_authorization=saved)

    assert (scope['original_requested'], scope['persisted_unique']) == (10, 7)
    assert scope['outstanding'] == 3
    assert scope['eligible'] == 3

    remaining, decision, targets = _next_round(scope, initial, 10)

    assert remaining == {'O01': 3}
    assert decision['requested'] == 3
    assert targets == {'O01': 3}
    assert total(targets) <= scope['eligible']


def test_requested_ten_saved_ten_needs_no_retry():
    initial, saved = campaign('initial', [SAVED] * 10)
    scope = compute([initial], persisted_by_authorization=saved)

    assert (scope['persisted_unique'], scope['outstanding']) == (10, 0)
    assert scope['eligible'] == 0
    assert scope['percent'] == 100
    assert scope['outcome'] == 'COMPLETE'

    _, decision, targets = _next_round(scope, initial, 10)

    assert decision['run'] is False
    assert decision['stopped_because'] == 'TARGET_MET'
    assert targets == {}


def test_a_failed_retry_leaves_the_saved_questions_unchanged():
    initial, saved = campaign('initial', [SAVED] * 9 + [FAILED])
    retry, retry_saved = campaign('retry', [FAILED], recovery_of='initial',
                                  first_ordinal=9)
    before = compute([initial], persisted_by_authorization=saved)
    after = compute([initial, retry],
                    persisted_by_authorization={**saved, **retry_saved})

    # The nine rows the first campaign persisted are still the same nine rows:
    # a retry adds attempts, it never rewrites or withdraws a saved question.
    assert set(before['persisted_question_ids']) <= set(
        after['persisted_question_ids'])
    assert after['persisted_unique'] == 9
    assert after['outstanding'] == 1
    assert after['percent'] == 90
    assert after['outcome'] == 'PARTIAL'

    # The failed retry round made no progress, so the generator stops rather
    # than spending a further call on the same slot.
    _, decision, _ = _next_round(after, retry, 10, round_index=1, progress=False)
    assert decision['stopped_because'] == 'NO_MEASUREMENT_CAPACITY'


def test_a_successful_retry_increases_the_cumulative_saved_count():
    initial, saved = campaign('initial', [SAVED] * 9 + [FAILED])
    retry, retry_saved = campaign('retry', [SAVED], recovery_of='initial',
                                  first_ordinal=9)
    before = compute([initial], persisted_by_authorization=saved)
    after = compute([initial, retry],
                    persisted_by_authorization={**saved, **retry_saved})

    assert after['persisted_unique'] - before['persisted_unique'] == 1
    assert after['persisted_unique'] == 10
    assert after['outstanding'] == 0
    assert after['percent'] == 100
    assert after['outcome'] == 'COMPLETE'
    assert after['manual_recovery_campaigns'] == 1
    # The retry joined the parent's generation rather than opening its own, so
    # the questions it did not ask for are still current.
    assert after['scope_id'] == before['scope_id']
    assert set(before['persisted_question_ids']) <= set(
        after['persisted_question_ids'])


# -- the ten properties -----------------------------------------------------

def test_persisted_questions_survive_a_second_failed_retry():
    """Property 1 and 8, across more than one attempt."""
    initial, saved = campaign('initial', [SAVED] * 7 + [FAILED] * 3)
    first, first_saved = campaign('retry-1', [FAILED] * 3, recovery_of='initial',
                                  first_ordinal=7)
    second, second_saved = campaign('retry-2', [FAILED] * 3,
                                    recovery_of='retry-1', first_ordinal=7)
    scope = compute([initial, first, second],
                    persisted_by_authorization={**saved, **first_saved,
                                                **second_saved})

    assert scope['persisted_unique'] == 7
    assert scope['outstanding'] == 3
    assert scope['eligible'] == 3
    assert scope['manual_recovery_campaigns'] == 2


def test_the_retry_quantity_is_derived_from_the_remaining_eligible_slots():
    """Property 3, including the case where terminal slots are not retryable."""
    initial, saved = campaign('initial',
                              [SAVED] * 6 + [FAILED] * 2 + [SCHEMA_KIND] * 2)
    scope = compute([initial], persisted_by_authorization=saved)

    assert scope['outstanding'] == 4
    # A correctable validation failure is recoverable too, so all four are.
    assert scope['eligible'] == 4

    _, decision, targets = _next_round(scope, initial, 10)

    assert total(targets) == 4
    assert decision['requested'] == 4


def test_a_retry_cannot_be_addressed_to_another_campaign():
    """Property 4: ``recovery_of_campaign_id`` is a binding, not a hint."""
    initial, saved = campaign('initial', [SAVED] * 9 + [FAILED])
    scope = compute([initial], persisted_by_authorization=saved)
    plan = [{'objective_id': s['objective_id'], 'purpose': s['purpose'],
             'ordinal': s['ordinal']} for s in scope['eligible_slots']]

    assert_plan_matches_scope(scope, plan, 'initial')

    with pytest.raises(WorkflowHeld) as refused:
        assert_plan_matches_scope(scope, plan, 'some-other-campaign')
    assert 'QG_RECOVERY_SCOPE_BINDING_MISMATCH' in str(refused.value)


def test_a_retry_cannot_widen_or_narrow_the_servers_slot_list():
    """Property 3 and 4 together: the plan must be every eligible slot."""
    initial, saved = campaign('initial', [SAVED] * 7 + [FAILED] * 3)
    scope = compute([initial], persisted_by_authorization=saved)
    plan = [{'objective_id': s['objective_id'], 'purpose': s['purpose'],
             'ordinal': s['ordinal']} for s in scope['eligible_slots']]

    assert_plan_matches_scope(scope, plan, 'initial')

    with pytest.raises(WorkflowHeld) as narrowed:
        assert_plan_matches_scope(scope, plan[:2], 'initial')
    assert 'QG_RECOVERY_SCOPE_MISMATCH' in str(narrowed.value)

    widened = plan + [{'objective_id': 'O01', 'purpose': 'VALIDATION',
                       'ordinal': 99}]
    with pytest.raises(WorkflowHeld) as over:
        assert_plan_matches_scope(scope, widened, 'initial')
    assert 'QG_RECOVERY_SCOPE_MISMATCH' in str(over.value)


def test_a_retry_is_not_a_full_regeneration():
    """Property 5 and 10: a retry joins the scope, a regeneration opens one."""
    initial, saved = campaign('initial', [SAVED] * 7 + [FAILED] * 3)
    retry, retry_saved = campaign('retry', [FAILED] * 3, recovery_of='initial',
                                  first_ordinal=7)
    regeneration, regen_saved = campaign('regeneration', [SAVED] * 2,
                                         scope_id='scope-2')

    joined = compute([initial, retry],
                     persisted_by_authorization={**saved, **retry_saved})
    assert joined['scope_id'] == 'scope-1'
    assert joined['active_campaign_id'] == 'retry'
    assert joined['persisted_unique'] == 7
    assert joined['manual_recovery_campaigns'] == 1

    # A separate campaign id and scope id is what "explicitly initiated" means:
    # the regeneration has its own original count and does not inherit the
    # earlier scope's shortfall.
    separate = compute([regeneration], persisted_by_authorization=regen_saved)
    assert separate['scope_id'] == 'scope-2'
    assert separate['original_requested'] == 2
    assert separate['persisted_unique'] == 2
    assert separate['manual_recovery_campaigns'] == 0


def test_the_cumulative_account_is_not_the_sum_of_campaign_counts():
    """Property 7: requested stays the owner's number, saved stays unique."""
    initial, saved = campaign('initial', [SAVED] * 9 + [FAILED])
    retry, retry_saved = campaign('retry', [SAVED], recovery_of='initial',
                                  first_ordinal=9)
    scope = compute([initial, retry],
                    persisted_by_authorization={**saved, **retry_saved})

    # Eleven slots were planned across the two campaigns, ten were requested and
    # ten were saved. Reporting the sum of requested counts would show eleven.
    assert scope['original_requested'] == 10
    assert scope['persisted_unique'] == 10
    assert scope['outstanding'] == 0
    assert len(scope['persisted_question_ids']) == 10


def test_an_unknown_outcome_is_reconciled_before_a_replacement_dispatch():
    """Property 9: an unresolved slot is not eligible and stops the round."""
    initial, saved = campaign('initial', [SAVED] * 7 + [UNKNOWN_KIND] * 3)
    scope = compute([initial], persisted_by_authorization=saved)

    assert scope['outstanding'] == 3
    assert scope['unknown'] == 3
    assert scope['eligible'] == 0
    assert scope['eligible_slots'] == []

    _, decision, targets = _next_round(scope, initial, 10)

    assert decision['run'] is False
    assert decision['stopped_because'] == 'UNRESOLVED_EXECUTION'
    assert targets == {}


def test_the_alternate_model_never_raises_the_question_ceiling():
    """Property 6, first half: a backup slot is a call, not a question."""
    from sitewise.services.qg_v7_execution import envelope_limits

    without = envelope_limits(initial_calls=3, output_token_limit=4000)
    with_backup = envelope_limits(initial_calls=3, output_token_limit=4000,
                                  backup_calls=9)

    assert with_backup['maximum_questions'] == without['maximum_questions'] == 3
    # The rescue is still disclosed and still bounded: it widens calls, never
    # the number of questions this campaign may save.
    assert with_backup['maximum_provider_calls'] > without['maximum_provider_calls']


@pytest.mark.parametrize('code', [UNKNOWN, 'E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN',
                                  'PROVIDER_INCOMPLETE_RESPONSE',
                                  'PROVIDER_SCHEMA_MISMATCH',
                                  'PROVIDER_CREDENTIALS_REJECTED'])
def test_the_alternate_model_is_not_eligible_for_an_inconclusive_failure(code):
    """Property 6, second half: primary and fallback cannot both produce one."""
    from sitewise.project1 import model_fallback

    decision = model_fallback.decide(WorkflowHeld(code))

    assert decision.eligible is False
    assert decision.code == code


@pytest.mark.parametrize('code', ['PROVIDER_RATE_LIMITED',
                                  'PROVIDER_TEMPORARILY_UNAVAILABLE',
                                  'PROVIDER_HTTP_REJECTED'])
def test_the_alternate_model_is_eligible_only_for_a_conclusive_refusal(code):
    from sitewise.project1 import model_fallback

    decision = model_fallback.decide(WorkflowHeld(code))

    assert decision.eligible is True
    assert decision.reason in model_fallback.ELIGIBLE.values()


def test_the_generation_path_never_rewrites_a_question_decision():
    """Property 2: approval decisions are only written by the owner's decision.

    A retry inserts runs and question rows; it must not touch ``state``. The one
    statement that does is ``qg_v7_store.decide``, guarded to rows that are still
    ``UNDER_REVIEW`` and to an explicit owner action.
    """
    import inspect

    from sitewise.project1 import qg_v7_store
    from sitewise.services import qg_v7_execution

    for module in (legacy, qg_v7_execution):
        assert 'UPDATE public.m2_qg_v7_questions' not in inspect.getsource(module)

    source = inspect.getsource(qg_v7_store.decide)
    assert 'SET state = :decision' in source
    assert "state = 'UNDER_REVIEW'" in source


# -- the slot addressing a retry depends on ---------------------------------

@pytest.fixture
def planner(monkeypatch):
    """``prepare_requests`` with its database reads replaced by one objective.

    Only the inputs are stubbed; the ordinal assignment under test is the real
    code path.
    """
    objective = SimpleNamespace(
        objective_id='O01', name='Demand', construct_name='Demand',
        measurement_requirements=(), objective_authorized=True,
        exploration_ready=False, measurement_ready=True,
        exact_offer_required=False, eligible=lambda: True)
    probe = SimpleNamespace(objectives=[objective],
                            facts=SimpleNamespace(objective_text='Measure demand.'),
                            bcb_packet={}, binding=None, policy=None, payload={})
    monkeypatch.setattr(legacy, 'build_input',
                        lambda *a, **k: (probe, {'revision': 1}))
    from sitewise.project1 import additional_measurement_intents as intents
    from sitewise.project1 import assessment_measurement_declarations as declarations
    monkeypatch.setattr(intents, 'coverage', lambda *a, **k: [])
    monkeypatch.setattr(declarations, 'pending', lambda *a, **k: [])
    monkeypatch.setattr(declarations, 'plan_rows', lambda *a, **k: {})
    monkeypatch.setattr(legacy, 'request_hold', lambda *a, **k: None)
    monkeypatch.setattr(legacy, 'scope_request_input', lambda *a, **k: None)

    def plan(quantity, slot_ordinals=None):
        requests, _held = legacy.prepare_requests(
            None, actor_id='owner', assessment_id='assessment',
            objective_ids=['O01'], quantity=quantity,
            question_counts={'O01': quantity},
            request_purposes={'O01': ['VALIDATION'] * quantity})
        if slot_ordinals is not None:
            requests = rebind_requests(requests, slot_ordinals)
        return [(info['objective_id'], info['purpose'], info['ordinal'])
                for _source, _provenance, info in requests]

    return plan


def test_an_initial_generation_still_numbers_its_slots_from_zero(planner):
    assert planner(3) == [('O01', 'VALIDATION', 0),
                          ('O01', 'VALIDATION', 1),
                          ('O01', 'VALIDATION', 2)]


def test_a_retry_plan_addresses_the_scopes_own_slot_numbers(planner):
    """A retry for the tenth question must present ordinal 9, not ordinal 0.

    The scope owns slots 7..9, so the three-slot retry plan has to describe
    exactly those. Enumerating from zero produced a plan describing slots the
    scope does not have, and ``assert_plan_matches_scope`` refused it — which
    made a retry for anything but the leading ordinals impossible.
    """
    assert planner(3, slot_ordinals={('O01', 'VALIDATION'): [7, 8, 9]}) == [
        ('O01', 'VALIDATION', 7),
        ('O01', 'VALIDATION', 8),
        ('O01', 'VALIDATION', 9)]


def test_a_retry_plan_cannot_name_more_slots_than_the_scope_owns():
    rows = [{'objective_id': 'O01', 'purpose': 'VALIDATION', 'ordinal': index}
            for index in range(3)]
    with pytest.raises(WorkflowHeld) as refused:
        bind_recovery_slots(rows, {('O01', 'VALIDATION'): [9]})
    assert 'QG_RECOVERY_SCOPE_MISMATCH' in str(refused.value)


def test_a_retry_plan_cannot_invent_a_purpose_the_scope_does_not_have():
    rows = [{'objective_id': 'O01', 'purpose': 'EXPLORATION', 'ordinal': 0}]
    with pytest.raises(WorkflowHeld) as refused:
        bind_recovery_slots(rows, {('O01', 'VALIDATION'): [9]})
    assert 'QG_RECOVERY_SCOPE_MISMATCH' in str(refused.value)


def test_a_rebound_retry_plan_matches_the_scope_it_completed(planner):
    """The end-to-end binding: scope -> plan -> exactness check."""
    initial, saved = campaign('initial', [SAVED] * 9 + [FAILED])
    scope = compute([initial], persisted_by_authorization=saved)
    ordinals = slot_ordinals_from_scope(scope)

    plan = [{'objective_id': oid, 'purpose': purpose, 'ordinal': ordinal}
            for oid, purpose, ordinal in planner(1, slot_ordinals=ordinals)]

    assert plan == [{'objective_id': 'O01', 'purpose': 'VALIDATION',
                     'ordinal': 9}]
    assert_plan_matches_scope(scope, plan, 'initial')


def test_an_assessment_with_no_scope_keeps_its_own_refusal_code():
    """Rebinding must not replace a precise refusal with a generic one."""
    rows = [('source', 'provenance', {'objective_id': 'O01',
                                      'purpose': 'VALIDATION', 'ordinal': 0})]

    assert rebind_requests(rows, {}) is rows

    with pytest.raises(WorkflowHeld) as refused:
        assert_plan_matches_scope(None, [row[2] for row in rows], 'initial')
    assert 'QG_RECOVERY_SCOPE_CAMPAIGN_NOT_FOUND' in str(refused.value)
