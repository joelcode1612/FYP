"""Hermetic concurrency and failure accounting; no provider or database."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from sitewise.services.qg_recovery import Budget

def test_concurrent_reservation_cannot_overspend_calls_or_tokens():
    budget = Budget(3, 8000)
    gate = Barrier(20)
    def reserve(i):
        gate.wait()
        return budget.reserve(str(i), objective_id='O01', estimated_tokens=4000)[0]
    with ThreadPoolExecutor(max_workers=20) as pool:
        assert sum(pool.map(reserve, range(20))) == 2
    assert budget.calls == 2 and budget.tokens == 8000
    assert budget.snapshot()['pending_reservations'] == 2

def test_timeout_retains_call_and_full_unknown_output_allowance():
    budget = Budget(1, 4000)
    assert budget.reserve('a', objective_id='O01', estimated_tokens=4000)[0]
    budget.reconcile('a', {'usage': None}, attempted=True)
    budget.reconcile('a', {'usage': {'completion_tokens': 0}}, attempted=True)
    assert budget.calls == 1 and budget.tokens == 4000
    assert not budget.can_dispatch()[0]
    assert budget.snapshot()['unknown_usage_calls'] == 1

def test_known_nested_usage_counts_output_against_output_budget_separately():
    budget = Budget(2, 8000)
    assert budget.reserve('a', objective_id='O02', estimated_tokens=4000)[0]
    budget.reconcile('a', {'usage': {'prompt_tokens': 5943, 'completion_tokens': 4000,
                                    'total_tokens': 9943}}, attempted=True)
    assert budget.tokens == 4000
    assert budget.snapshot()['known_usage']['total_tokens'] == 9943
    assert budget.reserve('b', objective_id='O02', estimated_tokens=4000)[0]

def test_failed_durable_consent_reservation_is_visible_and_not_refunded():
    budget = Budget(1, 4000)
    budget.reserve('a', objective_id='O01', estimated_tokens=4000)
    budget.reconcile('a', None, attempted=False)
    assert budget.calls == 1 and budget.tokens == 4000
    assert budget.snapshot()['not_dispatched_reservations'] == 1
    assert budget.snapshot()['attempted_calls'] == 0

def test_same_authorization_cannot_reserve_twice():
    budget = Budget(3, 12000)
    assert budget.reserve('a', objective_id='O01', estimated_tokens=4000)[0]
    assert budget.reserve('a', objective_id='O01', estimated_tokens=4000) == (
        False, 'QG_EXECUTION_BUDGET_RESERVATION_EXISTS')
    assert budget.calls == 1

def test_partial_usage_does_not_invent_zero_output():
    budget = Budget(1, 4000)
    budget.reserve('a', objective_id='O01', estimated_tokens=4000)
    budget.reconcile('a', {'usage': {'total_tokens': 10}}, attempted=True)
    assert budget.tokens == 4000

def test_durable_cumulative_cap_refuses_before_consuming_another_consent(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    import pytest
    from sitewise.project1 import qg_attempt
    from sitewise.project1.contracts import WorkflowHeld
    statements=[]
    class Connection:
        def execute(self,statement,params):
            sql=str(statement);statements.append(sql)
            if 'FOR UPDATE' in sql:return SimpleNamespace(first=lambda:(1,))
            if 'SELECT consent_block' in sql:return SimpleNamespace(scalar=lambda:{'recovery_acknowledgement':{'cumulative_dispatch_ceiling':33}})
            if 'count(*)' in sql:return SimpleNamespace(scalar_one=lambda:33)
            raise AssertionError('Unexpected mutation after cumulative cap')
    monkeypatch.setattr(qg_attempt,'_bind',lambda *a:None)
    with pytest.raises(WorkflowHeld,match='QG_CUMULATIVE_DISPATCH_LIMIT_REACHED'):
        qg_attempt.reserve(SimpleNamespace(begin=lambda:nullcontext(Connection())),actor_id='owner',
            authorization_id='new',assessment_id='assessment',confirmation_id='confirmation',
            assessment_revision=14,objective_decision_id=None,v7_consent_id='consent')
    assert not any('UPDATE public.m2_qg_v7_execution_consents' in s for s in statements)
