"""A recorded failure cannot reconcile an unknown provider execution."""
from contextlib import nullcontext
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest


@pytest.fixture(autouse=True)
def no_revision_schema_in_legacy_status_fakes(monkeypatch):
    # Existing fake connections model installations before revision adoption.
    from sitewise.services import live_question_revision
    monkeypatch.setattr(live_question_revision,'adopted',lambda connection:False)

from sitewise.services import qg_generation_status as status


@pytest.mark.parametrize('reason,expected,unresolved', [
    ('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN', 'UNKNOWN', True),
    ('E_PROVIDER_RESPONSE_DECODE_OUTCOME_UNKNOWN', 'UNKNOWN', True),
    ('PROVIDER_TIMEOUT', 'UNKNOWN', True),
    ('PROVIDER_INCOMPLETE_RESPONSE', 'COMPLETED_WITH_ERRORS', False),
])
def test_committed_failure_preserves_unknown_provider_outcome(monkeypatch,reason,expected,unresolved):
    row=dict(authorization_id='auth',objective_id='O01',issued_at=datetime.now(timezone.utc),
             consumed_at=None,run_id='run',result='EXECUTION_FAILED',reason=reason,question_count=0)
    class Connection:
        def execute(self,statement,params):
            if 'SELECT 1 FROM' in str(statement):
                return SimpleNamespace(scalar=lambda:1)
            return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:[row]))
    monkeypatch.setattr(status,'_bind',lambda *a:None)
    monkeypatch.setattr(status,'_campaign',lambda *a:{'accounting':{
        'terminal_executable':1,'planned_executable':1,'shortfall':1,
        'maximum_recovery_rounds':2,'recovery_rounds_used':1,
        'yield':{'requested':1,'persisted':0,'by_objective':[{'objective_id':'O01'}]}}})
    engine=SimpleNamespace(connect=lambda:nullcontext(Connection()))
    result=status.read(engine,actor_id='owner',assessment_id='assessment',
                       confirmation_id='confirmation',context_id='context')
    assert result['status']==expected
    assert result['unresolved'] is unresolved
    assert result['unknown_provider_outcomes']==int(unresolved)
    assert result['automatic_retry_allowed'] is False
    assert result['automatic_recovery_rounds']==2
    assert result['recovery_rounds_used']==1
    assert result['yield']['by_objective']==[{'objective_id':'O01'}]


def test_durable_accounting_counts_failed_attempts_and_preserves_unknown_usage():
    rows=[{'authorization_id':str(i),'consumed_at':'recorded',
        'execution':{'dispatch_attempted':True,'max_tokens':4000,
          'usage':{'prompt_tokens':100,'completion_tokens':50,'total_tokens':150} if i==0 else None}}
        for i in range(10)]
    result=status.recorded_dispatch_accounting(rows)
    assert result['reserved_dispatches']==result['consumed_reservations']==10
    assert result['confirmed_attempted_dispatches']==10
    assert result['attempted_dispatches_without_usage']==9
    assert result['known_or_reserved_output_tokens']==36050
    assert result['known_usage']['total_tokens']==150
    assert result['usage_complete'] is False
    assert result['remaining_dispatch_authority'] is None


def test_missing_usage_or_ceiling_is_unavailable_rather_than_zero_cost():
    result=status.recorded_dispatch_accounting([{
        'authorization_id':'reserved','consumed_at':None,'execution':None}])
    assert result['reserved_dispatches']==1
    assert result['confirmed_attempted_dispatches']==0
    assert result['reservations_without_known_output_ceiling']==1
    assert result['usage_complete'] is False


@pytest.mark.parametrize('valid', [True,False])
def test_explicit_acknowledgement_releases_hold_without_changing_outcome(monkeypatch,valid):
    from sitewise.project1.ai_processing_consent import consent_digest
    row=dict(authorization_id='prior',objective_id='O01',issued_at=datetime.now(timezone.utc),
        consumed_at='retained',run_id='run',result='EXECUTION_FAILED',
        reason='E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',question_count=0)
    block={'granted':True,'granted_by':'owner','recovery_acknowledgement':{
        'decision':'ABANDON_UNAVAILABLE_OUTPUTS_KEEP_CONSUMED_AUTHORITY','owner_user_id':'owner',
        'assessment_id':'assessment','confirmation_id':'confirmation','context_id':'context',
        'authorization_ids':['prior']}}
    grant={'consent_block':block,'consent_digest':consent_digest(block) if valid else 'invalid'}
    class Connection:
        def execute(self,statement,params):
            if 'SELECT 1 FROM' in str(statement):return SimpleNamespace(scalar=lambda:1)
            rows=[grant] if 'SELECT consent_block' in str(statement) else [row]
            return SimpleNamespace(mappings=lambda:SimpleNamespace(all=lambda:rows))
    monkeypatch.setattr(status,'_bind',lambda *a:None)
    monkeypatch.setattr(status,'_campaign',lambda *a:None)
    result=status.read(SimpleNamespace(connect=lambda:nullcontext(Connection())),actor_id='owner',
        assessment_id='assessment',confirmation_id='confirmation',context_id='context')
    assert result['unresolved'] is (not valid)
    assert result['unknown_provider_outcomes']==1
    assert result['attempts'][0]['reason']=='E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN'
    assert result['dispatch_accounting']['consumed_reservations']==1
    assert result['automatic_retry_allowed'] is False


def test_active_question_count_is_not_the_per_execution_saved_count(monkeypatch):
    """A receipt's saved count is not the size of the active generation.

    An assessment whose questions were saved across two consent grants reported
    5 persisted questions while actually holding 11. ``persisted_questions``
    sums only the attempts the receipt tracks, which is correct for a receipt
    and wrong as a question count, so the two are now reported separately and
    the basis is named.
    """
    now = datetime.now(timezone.utc)
    older = dict(authorization_id='auth-old-1', objective_id='O01', issued_at=now,
                 consumed_at=now, run_id='run-old-1', result='EXECUTION_FAILED',
                 reason='PROVIDER_INCOMPLETE_RESPONSE', question_count=3, is_latest=False)
    older2 = dict(older, authorization_id='auth-old-2', run_id='run-old-2',
                  objective_id='O04', question_count=3)
    latest = dict(older, authorization_id='auth-new', run_id='run-new',
                  objective_id='O05', question_count=5, is_latest=True)

    class Connection:
        def execute(self, statement, params):
            if 'SELECT 1 FROM' in str(statement):
                return SimpleNamespace(scalar=lambda: 1)
            return SimpleNamespace(
                mappings=lambda: SimpleNamespace(all=lambda: [older, older2, latest]))

    monkeypatch.setattr(status, '_bind', lambda *a: None)
    monkeypatch.setattr(status, '_campaign', lambda *a: {'accounting': {
        'terminal_executable': 1, 'planned_executable': 1, 'shortfall': 0,
        'maximum_recovery_rounds': 2, 'recovery_rounds_used': 0, 'yield': None}})
    engine = SimpleNamespace(connect=lambda: nullcontext(Connection()))

    result = status.read(engine, actor_id='owner', assessment_id='assessment',
                         confirmation_id='confirmation', context_id='context')

    # The receipt number stays a receipt number: only the tracked grant counts.
    assert result['persisted_questions'] == 5
    # The binding-wide count is the one a question list must show.
    assert result['active_question_count'] == 11
    assert result['active_question_count'] != result['persisted_questions']
    # No campaign artifacts here, so the scope is unknown rather than empty and
    # the response says so instead of implying a proven generation.
    assert result['question_count_basis'] == 'PERSISTED_PROVENANCE_NO_CAMPAIGN_ARTIFACTS'
    assert 'generation_scope' not in result
