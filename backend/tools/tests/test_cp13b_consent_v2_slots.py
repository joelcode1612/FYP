"""Actual consent emitter, captured before SQL; no DB or provider execution."""
from contextlib import contextmanager
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sitewise.project1.contracts import digest
from sitewise.services import qg_v7_execution as execution


@pytest.mark.parametrize('objective', ['O01','AO01','AO03'])
@pytest.mark.parametrize('round_index', [0,1,2])
def test_emitted_consent_binds_v2_recovery_slot_and_correct_authority(monkeypatch, objective, round_index):
    owner, assessment, confirmation, context, request = [str(uuid4()) for _ in range(5)]
    approval = str(uuid4())
    source = SimpleNamespace(binding=SimpleNamespace(assessment_id=assessment,
        confirmation_id=confirmation,revision=14,bcb_fingerprint='a'*64),
        policy=SimpleNamespace(selected_objective_ids=[objective]),
        payload={'individual_request':{'measurement_intent_id':objective+'-I01'}})
    authority = {'registry_authority_id':'registry' if objective=='O01' else None,
                 'decision_id':None if objective=='O01' else approval}
    call = execution.call_binding(source, {'context_id':context}, authority,
        'fixture-no-provider', round_index=round_index, purpose='VALIDATION', ordinal=0)
    manifest = {'calls':[call],'execution_limits':execution.envelope_limits(initial_calls=1)}
    fingerprint = digest(manifest)
    writes = []

    class Connection:
        def execute(self, statement, params):
            writes.append((str(statement),params))

    class Engine:
        @contextmanager
        def begin(self):
            yield Connection()

    monkeypatch.setattr(execution, '_bind', lambda *a:None)
    monkeypatch.setattr(execution, '_require_schema', lambda *a:None)
    monkeypatch.setattr(execution, 'prepare', lambda *a,**k:{
        'manifest':manifest,'manifest_sha256':fingerprint})
    value = execution.grant(Engine(),actor_id=owner,assessment_id=assessment,
        objective_ids=[objective],quantity=1,model='fixture-no-provider',
        manifest_sha256=fingerprint,granted=True,request_id=request)
    assert value['dispatched'] is False and len(writes)==1
    statement, params = writes[0]
    block = json.loads(params['block'])
    assert block['contract_version']=='qg-v7-execution-consent/2'
    assert block['call']==call
    assert block['round']==call['round']==round_index
    assert block['recovery_round']==(round_index>0)
    assert call['purpose']=='VALIDATION' and call['ordinal']==0
    assert block['max_attempts']==1 and block['automatic_retries'] is False
    assert block['maximum_recovery_rounds']==2
    if objective=='O01':
        assert 'restored_decision_id' not in call
        assert 'restored_decision_id' not in statement
    else:
        assert call['restored_decision_id']==params['restored']==approval
        assert call['registry_authority_id'] is None
        assert call['measurement_intent_id']==objective+'-I01'
