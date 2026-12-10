"""The QG alternate-model fallback, driven with a scripted provider.

No provider call is made and no paid model is touched. The point of these tests
is the *policy at the dispatch seam*: which failures may invoke the authorized
backup, which may not, how many times, and what the receipt then claims about
which model answered.

The generator is exercised through its real control flow (planning, consent,
dispatch, validation, persistence, accounting). Only the provider adapter and
the persistence sink are replaced, so a rescue that skipped validation or
double-spent a slot would show up here.
"""
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sitewise.services import legacy_qg_generation as legacy
from sitewise.services import qg_v7_execution as permissions

BACKUP = 'mimo-v2.6-flash:free'
PRIMARY = 'deepseek-v4.1-flash:free'


class ScriptedProvider:
    """Programmed outcomes, one per dispatch, counted per model identity.

    ``with_model`` returns a sibling with its own script and its own counter, so
    a test can decide independently what the primary and the backup do. That is
    what makes "the backup ran once" observable rather than inferred.
    """

    def __init__(self, script, *, model, backup_script, on_dispatch=None, siblings=None):
        self.script = list(script)
        self.backup_script = list(backup_script)
        self.model = model
        self.calls = 0
        self.on_dispatch = on_dispatch
        self.siblings = [] if siblings is None else siblings
        self.last_execution = None
        self.evidence_path = None

    def with_model(self, model):
        sibling = ScriptedProvider(self.backup_script, model=model,
                                   backup_script=self.backup_script,
                                   on_dispatch=self.on_dispatch,
                                   siblings=self.siblings)
        self.siblings.append(sibling)
        return sibling

    def prepare_payload(self, messages, output_type):
        return {'messages': len(messages)}

    def complete(self, messages, output_type):
        outcome = self.script[self.calls] if self.calls < len(self.script) else 'VALID'
        self.calls += 1
        if self.on_dispatch is not None:
            self.on_dispatch(self.model, self.calls)
        self.last_execution = {'http_status': 200, 'model_requested': self.model,
                               'usage': {'total_tokens': 100},
                               'schema_validation': 'VALID'}
        if outcome == 'TIMEOUT':
            raise legacy.WorkflowHeld('E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN')
        if outcome == 'RATE_LIMITED':
            raise legacy.WorkflowHeld('PROVIDER_RATE_LIMITED')
        if outcome == 'UNAVAILABLE':
            raise legacy.WorkflowHeld('PROVIDER_TEMPORARILY_UNAVAILABLE')
        if outcome == 'HTTP_REJECTED':
            raise legacy.WorkflowHeld('PROVIDER_HTTP_REJECTED')
        if outcome == 'MODEL_MISMATCH':
            raise legacy.WorkflowHeld('PROVIDER_MODEL_MISMATCH')
        return {'outcome': 'VALID'}


def _source(binding, objective_id='O01'):
    return SimpleNamespace(
        binding=binding,
        payload={'individual_request': {'measurement_intent_id': f'{objective_id}-I1'},
                 'objective': objective_id},
        facts=None, objectives=[], question_purpose='VALIDATION')


def _run(monkeypatch, tmp_path, *, script, backup_script=('VALID',),
         backup_authorized=True, quantity=3, rounds=0):
    """Run one campaign and return (tmp_path, primary_provider, backup_model)."""
    binding = SimpleNamespace(assessment_id=str(uuid4()),
                              confirmation_id=str(uuid4()),
                              revision=1, bcb_fingerprint='c' * 64)
    context_id = str(uuid4())
    assessment_id = str(uuid4())
    siblings = []
    provider = ScriptedProvider(script, model=PRIMARY, backup_script=backup_script,
                                siblings=siblings)
    state = {'persisted': 0}

    def fake_build_input(*a, **k):
        if len(k.get('objective_ids') or []) != 1:
            raise legacy.WorkflowHeld('LEGACY_QG_INDIVIDUAL_REQUEST_REQUIRED')
        return SimpleNamespace(binding=binding), {}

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
        for number in range(1, quantity + 1):
            requests.append((_source(binding),
                             {'confirmation_id': str(binding.confirmation_id),
                              'context_id': context_id, 'revision': 1,
                              'bcb_fingerprint': binding.bcb_fingerprint,
                              'restored_decisions': {}},
                             {'request_number': number, 'objective_id': 'O01',
                              'purpose': 'VALIDATION',
                              'measurement_intent': 'intent',
                              'measurement_intent_id': 'O01-I1'}))
        return requests, []

    def fake_validate(raw, facts, **kwargs):
        return SimpleNamespace(decision='DRAFT', question=f'Q{state["persisted"]}',
                               abstention_code=None,
                               model_dump=lambda **kw: {'decision': 'DRAFT'})

    def fake_project(candidate, source, *, key):
        return SimpleNamespace(model_dump=lambda **kw: {'stem': candidate.question,
                                                        'objective_id': 'O01'})

    def fake_persist(engine, *, actor_id, source, output, receipt, authorization_id,
                     execution):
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
    monkeypatch.setattr(legacy.qg_v7_store, 'read', lambda *a, **k: {'questions': []})
    monkeypatch.setattr(legacy.qg_attempt, 'reserve', lambda *a, **k: None)
    monkeypatch.setattr(legacy.provider, 'TokenHarbor', lambda *a, **k: provider)
    monkeypatch.setattr(legacy.config, 'tokenharbor_available', lambda: True)
    monkeypatch.setattr(permissions, 'issue',
                        lambda *a, **k: {'authorization_id': str(uuid4()),
                                         'v7_consent_id': str(uuid4())})
    monkeypatch.setattr(permissions, 'qg_backup_model',
                        lambda: (BACKUP if backup_authorized else None))
    from sitewise.services import qg_generation_status
    monkeypatch.setattr(qg_generation_status, 'read', lambda *a, **k: {'unresolved': False})
    from sitewise.services import qg_v7_generation
    monkeypatch.setattr(qg_v7_generation, '_authority',
                        lambda *a, **k: {'registry_authority_id': 'r',
                                         'decision_id': None,
                                         'source_fingerprint': 's'})
    monkeypatch.setattr(qg_v7_generation, '_bind', lambda *a, **k: None)

    legacy.generate(FakeEngine(), actor_id=uuid4(), assessment_id=assessment_id,
                    confirmation_id=binding.confirmation_id, context_id=context_id,
                    objective_ids=['O01'], quantity=quantity, recovery_rounds=rounds,
                    artifacts_root=str(tmp_path))
    return tmp_path, provider, siblings


def _records(root: Path):
    """Every per-slot result artifact, which is the durable evidence."""
    return [json.loads(p.read_text(encoding='utf-8'))
            for p in sorted(Path(root).rglob('result.json'))]


def test_no_backup_is_even_composed_when_none_is_authorized(monkeypatch, tmp_path):
    _, provider, siblings = _run(monkeypatch, tmp_path, script=['RATE_LIMITED'] * 3,
                                 backup_authorized=False)
    assert siblings == [], 'an unauthorized backup must not be built at all'
    assert provider.calls == 3
    for record in _records(tmp_path):
        assert record['validation_result'] == 'EXECUTION_FAILED'
        assert record['fallback']['reason'] == 'NO_AUTHORIZED_BACKUP'


@pytest.mark.parametrize('outcome', ['RATE_LIMITED', 'UNAVAILABLE', 'HTTP_REJECTED'])
def test_a_conclusive_provider_refusal_is_rescued_once_on_the_backup(
        monkeypatch, tmp_path, outcome):
    root, provider, siblings = _run(
        monkeypatch, tmp_path, script=[outcome, 'VALID', 'VALID'],
        backup_script=['VALID', 'VALID'])
    assert provider.calls == 3, 'each slot still makes exactly one primary attempt'
    assert sum(s.calls for s in siblings) == 1, 'one rescue, never a loop'
    records = _records(root)
    rescued = [r for r in records if r.get('fallback', {}).get('outcome') == 'RETURNED']
    assert len(rescued) == 1
    fallback = rescued[0]['fallback']
    assert fallback['decision']['eligible'] is True
    assert fallback['model'] == BACKUP
    # Provenance: the receipt names the model that answered, not the one tried first.
    assert rescued[0]['validation_result'] == 'VALID'
    assert rescued[0]['execution']['answered_by_fallback'] is True
    assert rescued[0]['execution']['model_requested'] == BACKUP


def test_an_unknown_outcome_is_never_retried_on_the_backup(monkeypatch, tmp_path):
    root, provider, siblings = _run(monkeypatch, tmp_path,
                                    script=['TIMEOUT', 'VALID', 'VALID'])
    assert sum(s.calls for s in siblings) == 0, \
        'an unresolved outcome must not trigger a second generation'
    records = _records(root)
    timed_out = [r for r in records
                 if r.get('reason') == 'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN']
    assert timed_out, 'the timeout must remain the recorded failure'
    assert timed_out[0]['validation_result'] == 'EXECUTION_FAILED'
    assert timed_out[0]['fallback']['decision']['reason'] == 'UNKNOWN_OUTCOME'
    assert timed_out[0]['fallback']['decision']['eligible'] is False


def test_an_ineligible_refusal_is_never_retried_on_the_backup(monkeypatch, tmp_path):
    _, provider, siblings = _run(monkeypatch, tmp_path, script=['MODEL_MISMATCH'] * 3)
    assert sum(s.calls for s in siblings) == 0, \
        'a model-identity failure is not a rescue-eligible refusal'
    for record in _records(tmp_path):
        assert record['fallback']['decision']['reason'] == 'MODEL_IDENTITY'


def test_a_failing_backup_does_not_replace_the_primary_failure(monkeypatch, tmp_path):
    root, provider, siblings = _run(
        monkeypatch, tmp_path, script=['RATE_LIMITED', 'VALID', 'VALID'],
        backup_script=['RATE_LIMITED'])
    assert sum(s.calls for s in siblings) == 1, 'the backup is attempted at most once'
    records = _records(root)
    attempted = [r for r in records if r.get('fallback', {}).get('outcome') == 'FAILED']
    assert len(attempted) == 1
    assert attempted[0]['validation_result'] == 'EXECUTION_FAILED'


def test_a_rescued_slot_persists_exactly_one_question(monkeypatch, tmp_path):
    root, provider, siblings = _run(
        monkeypatch, tmp_path, script=['RATE_LIMITED', 'VALID', 'VALID'],
        backup_script=['VALID'])
    records = _records(root)
    rescued = [r for r in records if r.get('fallback', {}).get('outcome') == 'RETURNED']
    assert len(rescued) == 1
    assert len(rescued[0].get('persisted_question_ids') or []) == 1, \
        'a rescue must not duplicate an accepted question'
    # Every slot contributes at most one question, rescued or not.
    created = [q for r in records for q in r.get('persisted_question_ids') or []]
    assert len(created) == 3
