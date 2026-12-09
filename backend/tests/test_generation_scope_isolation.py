"""One active generation scope, shared by every question consumer.

These tests are deterministic: they build the server-written campaign artifacts
that ``qg_generation_scope`` already reads and assert the resulting scope, the
superseded-vs-outdated classification and the adoption gate. No provider call,
no database and no browser are involved.

The contract under test:

* a full regeneration opens its own campaign, so the newest campaign group is
  the active generation and every earlier question is history;
* a targeted retry joins the parent's ``scope_id``, so the questions it did not
  ask for stay active;
* an artifact stamped with a different generation is *superseded*, never
  *outdated*, while a genuine version change inside one generation still
  reports as outdated.
"""
from __future__ import annotations

import json

import pytest

from sitewise.services import confirmed_routing_policy as policy
from sitewise.services import qg_generation_scope as scope
from sitewise.services import routing_pool_integration as ar


class _Result:
    def __init__(self, rows=()):
        self._rows = [dict(r) for r in rows]

    def mappings(self):
        return self

    def __iter__(self):
        return iter(self._rows)

    def all(self):
        return self._rows

    def first(self):
        return self._rows[0] if self._rows else None

    def one_or_none(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._rows[0] if self._rows else None


class _Conn:
    """Answers the two reads the scope resolver performs.

    The question read emulates the SQL's own predicate (``r.qg_authorization_id
    IN :ids``) so a test cannot pass by returning rows the query would exclude.
    """

    def __init__(self, *, authorizations, questions, lineage_adopted=True):
        self.authorizations = authorizations
        self.questions = questions
        self.lineage_adopted = lineage_adopted

    def execute(self, statement, parameters=None):
        sql = str(statement)
        if 'to_regclass' in sql:
            return _Result([self.lineage_adopted])
        if 'FROM public.m2_qg_authorizations' in sql:
            return _Result(self.authorizations)
        if 'FROM public.m2_qg_v7_questions' in sql:
            ids = set((parameters or {}).get('ids') or ())
            return _Result([
                {'question_id': row['question_id']}
                for row in self.questions
                if row.get('authorization_id') is None or row['authorization_id'] in ids])
        return _Result([])


def _auths(*ids):
    """Owner-issued authorizations with a deterministic issuance order."""
    return [{'authorization_id': ident, 'issued_at': f'2026-12-10T00:00:{i:02d}+00:00'}
            for i, ident in enumerate(ids)]


def _campaign(root, campaign_id, authorization_ids, *, count=1,
              recovery_of=None, scope_id=None):
    folder = root / campaign_id
    folder.mkdir(parents=True, exist_ok=True)
    requests = [{'authorization_id': a, 'objective_id': 'O01',
                 'purpose': 'VALIDATION', 'ordinal': i, 'round': 0}
                for i, a in enumerate(authorization_ids)]
    (folder / 'plan.json').write_text(json.dumps({
        'requests': requests, 'requested_count': count,
        'scope_id': scope_id or campaign_id}), encoding='utf-8')
    summary = {'requested_count': count, 'rounds': []}
    if recovery_of:
        summary['recovery_of_campaign_id'] = recovery_of
        summary['scope_id'] = scope_id or recovery_of
    (folder / 'summary.json').write_text(json.dumps(summary), encoding='utf-8')
    return folder


@pytest.fixture()
def artifacts(tmp_path, monkeypatch):
    root = tmp_path / 'legacy_qg_individual' / 'assessment-1'
    root.mkdir(parents=True)
    monkeypatch.setattr(scope, '_root', lambda assessment_id: root)
    return root


def test_a_full_regeneration_excludes_the_previous_campaign(artifacts):
    _campaign(artifacts, 'campaign-old', ['auth-old'])
    _campaign(artifacts, 'campaign-new', ['auth-new'])
    conn = _Conn(authorizations=_auths('auth-old', 'auth-new'),
                 questions=[{'question_id': 'q-old', 'authorization_id': 'auth-old'},
                            {'question_id': 'q-new', 'authorization_id': 'auth-new'}])
    assert scope.active_question_ids(conn, actor_id='u', assessment_id='assessment-1') == {
        'q-new'}


def test_only_the_newest_campaign_group_is_active(artifacts):
    _campaign(artifacts, 'campaign-old', ['auth-old'])
    _campaign(artifacts, 'campaign-new', ['auth-new'])
    conn = _Conn(authorizations=_auths('auth-old', 'auth-new'),
                 questions=[{'question_id': 'q-old', 'authorization_id': 'auth-old'},
                            {'question_id': 'q-new', 'authorization_id': 'auth-new'}])
    generation = scope.active_generation(conn, actor_id='u', assessment_id='assessment-1')
    assert generation['scope_id'] == 'campaign-new'
    assert generation['campaign_ids'] == ['campaign-new']
    assert generation['authorization_ids'] == ['auth-new']


def test_a_targeted_retry_keeps_the_parent_scope(artifacts):
    _campaign(artifacts, 'campaign-base', ['auth-base'])
    _campaign(artifacts, 'campaign-retry', ['auth-retry'],
              recovery_of='campaign-base', scope_id='campaign-base')
    conn = _Conn(authorizations=_auths('auth-base', 'auth-retry'),
                 questions=[{'question_id': 'q-base', 'authorization_id': 'auth-base'},
                            {'question_id': 'q-retry', 'authorization_id': 'auth-retry'}])
    generation = scope.active_generation(conn, actor_id='u', assessment_id='assessment-1')
    assert sorted(generation['campaign_ids']) == ['campaign-base', 'campaign-retry']
    assert sorted(generation['authorization_ids']) == ['auth-base', 'auth-retry']
    assert scope.active_question_ids(
        conn, actor_id='u', assessment_id='assessment-1') == {'q-base', 'q-retry'}


def test_an_assessment_without_campaign_history_is_not_scoped(tmp_path, monkeypatch):
    monkeypatch.setattr(scope, '_root', lambda assessment_id: tmp_path / 'absent')
    conn = _Conn(authorizations=[], questions=[])
    assert scope.active_generation(conn, actor_id='u', assessment_id='x') is None
    assert scope.active_question_ids(conn, actor_id='u', assessment_id='x') is None


def _result(root, name, *, scope_id=None, bindings=None, context='ctx-1'):
    payload = {'assessment_id': 'assessment-1', 'context_digest': context,
               'question_bindings': bindings or {}, 'transition_design': {'validation': 'VALID'}}
    if scope_id is not None:
        payload['generation_scope_id'] = scope_id
    (root / f'{name}.result.json').write_text(json.dumps(payload), encoding='utf-8')


@pytest.fixture()
def ar_root(tmp_path, monkeypatch):
    root = tmp_path / 'confirmed_pool'
    root.mkdir()
    monkeypatch.setattr(ar, '_authorization_root', lambda: root)
    return root


def test_a_result_from_a_previous_generation_is_superseded_not_outdated(ar_root):
    _result(ar_root, 'old', scope_id='scope-old',
            bindings={'q-old': {'question_version': 'v1'}})
    state = ar.adaptive_execution_state(
        'assessment-1', question_versions={'q-new': 'v1'}, context_digest='ctx-1',
        generation_scope_id='scope-new')
    assert [r['authorization_id'] for r in state['superseded']] == ['old']
    assert state['outdated'] == []
    assert state['current'] == []


def test_an_unstamped_result_naming_no_current_question_is_superseded(ar_root):
    _result(ar_root, 'legacy', bindings={'q-old': {'question_version': 'v1'}})
    state = ar.adaptive_execution_state(
        'assessment-1', question_versions={'q-new': 'v1'}, context_digest='ctx-1',
        generation_scope_id='scope-new')
    assert [r['authorization_id'] for r in state['superseded']] == ['legacy']
    assert state['outdated'] == []


def test_a_version_change_inside_one_generation_is_still_outdated(ar_root):
    _result(ar_root, 'stale', scope_id='scope-new',
            bindings={'q-new': {'question_version': 'v0'}})
    state = ar.adaptive_execution_state(
        'assessment-1', question_versions={'q-new': 'v1'}, context_digest='ctx-1',
        generation_scope_id='scope-new')
    assert state['superseded'] == []
    assert [r['authorization_id'] for r in state['outdated']] == ['stale']


def test_an_unchanged_pool_still_reuses_its_result(ar_root):
    _result(ar_root, 'live', scope_id='scope-new',
            bindings={'q-new': {'question_version': 'v1'}})
    state = ar.adaptive_execution_state(
        'assessment-1', question_versions={'q-new': 'v1'}, context_digest='ctx-1',
        generation_scope_id='scope-new')
    assert [r['authorization_id'] for r in state['current']] == ['live']
    assert state['outdated'] == [] and state['superseded'] == []


class _AdoptionSession:
    def __init__(self, detail):
        self.detail = detail

    def execute(self, statement, parameters=None):
        return _Result([{'id': 1, 'actor': 'user:u', 'receipt': 'owner review receipt',
                         'detail': self.detail}])


def _adoption(detail, monkeypatch, *, current_scope='scope-new'):
    monkeypatch.setattr(policy, '_generation_scope_id',
                        lambda engine, *, actor_id, assessment_id: current_scope)
    return policy._adopted_execution_policy(
        _AdoptionSession(detail), None, 'u', 'assessment-1', 1, engine=None)


def test_an_adoption_from_a_previous_generation_reads_as_not_started(monkeypatch):
    detail = {'event_kind': 'EGD_EXECUTION_POLICY_ADOPTED',
              'contract_version': 'egd-adopted-execution-policy/1',
              'generation_scope_id': 'scope-old',
              'question_versions': {'q-old': 'v1'}}
    assert _adoption(detail, monkeypatch) is None


def test_an_unstamped_adoption_naming_no_current_question_reads_as_not_started(monkeypatch):
    """A pre-stamp adoption is history once the pool has been regenerated."""
    detail = {'event_kind': 'EGD_EXECUTION_POLICY_ADOPTED',
              'contract_version': 'egd-adopted-execution-policy/1',
              'question_versions': {'q-old': 'v1'}}

    class _Question:
        question_id = 'q-new'
        question_version = 'v1'

    class _Context:
        questions = (_Question(),)

        def digest(self):
            return 'ctx-1'

    session = _AdoptionSession(detail)
    monkeypatch.setattr(policy, '_generation_scope_id',
                        lambda engine, *, actor_id, assessment_id: 'scope-new')
    assert policy._adopted_execution_policy(
        session, _Context(), 'u', 'assessment-1', 1, engine=None) is None


class _ResetSession:
    """Records the DESELECT events a full regeneration appends."""

    def __init__(self, digests):
        self.digests = digests
        self.deselected = []

    def execute(self, statement, parameters=None):
        sql = str(statement)
        if 'SELECT revision,confirmed_revision' in sql:
            return _Result([{'revision': 14, 'confirmed_revision': 14}])
        if 'SELECT question_row_id,question_sha256' in sql:
            return _Result([{'question_row_id': q, 'question_sha256': s}
                            for q, s in self.digests.items()])
        if 'INSERT INTO public.m2_qg_v7_pool_decisions' in sql:
            self.deselected.append(dict(parameters))
            return _Result([])
        return _Result([])


class _ResetEngine:
    def __init__(self, session):
        self.session = session

    def begin(self):
        from contextlib import contextmanager

        @contextmanager
        def transaction():
            yield self.session
        return transaction()


def _reset(monkeypatch, events, digests, **kwargs):
    from sitewise.services import v7_question_selection as selection
    session = _ResetSession(digests)
    monkeypatch.setattr(selection, '_bind', lambda conn, actor_id: None)
    monkeypatch.setattr(selection, 'adopted', lambda conn: True)
    monkeypatch.setattr(selection, 'events', lambda conn, assessment_id: events)
    result = selection.reset_confirmed_pool(
        _ResetEngine(session), actor_id='u', assessment_id='assessment-1',
        revision=14, confirmation_id='conf-1', context_packet_hash='ctx-1',
        rationale='full regeneration', **kwargs)
    return result, session.deselected


def _event(action, *, revision=14, confirmation='conf-1', context='ctx-1', codes=('A',)):
    return {'action': action, 'assessment_revision': revision,
            'confirmation_id': confirmation, 'context_packet_hash': context,
            'expected_option_codes': list(codes)}


def test_a_full_regeneration_deselects_only_the_current_binding(monkeypatch):
    events = {
        'q-confirmed': _event('CONFIRM'),
        'q-selected': _event('SELECT'),
        'q-old-revision': _event('CONFIRM', revision=13),
        'q-other-confirmation': _event('CONFIRM', confirmation='conf-2'),
        'q-other-context': _event('CONFIRM', context='ctx-2'),
        'q-already-deselected': _event('DESELECT'),
    }
    digests = {q: 'sha-' + q for q in events}
    result, inserted = _reset(monkeypatch, events, digests)
    assert result == {'deselected': 2, 'schema_adopted': True}
    assert sorted(row['q'] for row in inserted) == ['q-confirmed', 'q-selected']


def test_a_reset_preserves_the_previous_owner_intention_verbatim(monkeypatch):
    events = {'q-1': _event('CONFIRM', codes=('B', 'C'))}
    result, inserted = _reset(monkeypatch, events, {'q-1': 'sha-1'})
    assert result['deselected'] == 1
    assert json.loads(inserted[0]['codes']) == ['B', 'C']
    assert inserted[0]['s'] == 'sha-1'


def test_a_targeted_retry_is_not_a_full_regeneration(monkeypatch):
    """``generate`` only calls the reset when no recovery parent is named."""
    from sitewise.services import legacy_qg_generation as generation
    import inspect
    source = inspect.getsource(generation.generate)
    assert 'if not recovery_parent:' in source
    assert 'reset_confirmed_pool' in source
    # The reset must sit inside that branch, not before it.
    assert source.index('if not recovery_parent:') < source.index('reset_confirmed_pool')


def test_a_dry_run_retires_nothing_but_reports_the_same_rows(monkeypatch):
    """The pre-flight must be able to refuse *and* to promise, without writing.

    Generation runs the retirement as a dry run before any provider token is
    spent, then applies it only once the replacement campaign has persisted a
    question. Both halves therefore have to agree on the row set, or the
    pre-flight would be a different question from the one actually asked.
    """
    events = {'q-confirmed': _event('CONFIRM'), 'q-selected': _event('SELECT'),
              'q-old': _event('CONFIRM', revision=13)}
    digests = {q: 'sha-' + q for q in events}
    dry, inserted = _reset(monkeypatch, events, digests, dry_run=True)
    assert dry == {'deselected': 0, 'would_deselect': 2,
                   'schema_adopted': True, 'dry_run': True}
    assert inserted == []
    applied, inserted = _reset(monkeypatch, events, digests)
    assert applied['deselected'] == dry['would_deselect']
    assert sorted(row['q'] for row in inserted) == ['q-confirmed', 'q-selected']


def test_the_previous_pool_is_retired_only_after_the_replacement_persists():
    """CP-06: activation and retirement are one transition.

    A campaign that persists nothing must leave the previous generation active
    *and* its confirmed selections intact. ``active_generation`` only promotes a
    group that produced questions, so retiring the predecessor before the first
    persisted row would strand an active generation with an empty pool.
    """
    from sitewise.services import legacy_qg_generation as generation
    import inspect
    source = inspect.getsource(generation.generate)

    # The pre-dispatch call is the dry run, and it happens before the campaign
    # directory exists, i.e. before any dispatch.
    assert 'dry_run=True' in source
    assert source.index('dry_run=True') < source.index('root.mkdir')

    # The applying call lives in the guarded helper, not in the preamble.
    helper = source[source.index('def retire_previous_pool_once'):source.index('root.mkdir')]
    assert 'not persisted' in helper
    assert 'dry_run' not in helper

    # And the helper is invoked from inside the round loop, after the dispatch
    # that could have persisted the first question.
    dispatch = source.index('results,plan_rows,held_round=run_round(')
    invocation = source.index('\n        retire_previous_pool_once()\n')
    assert dispatch < invocation


def test_a_campaign_that_persists_nothing_keeps_the_previous_pool(monkeypatch, tmp_path):
    """End-to-end gate: no persisted question means no retirement."""
    from tests.test_cp_qg_recovery_generation import _run

    rejected, _ = _run(monkeypatch, tmp_path, script=['REJECTED', 'REJECTED', 'REJECTED'],
                       rounds=0)
    assert rejected['persisted_question_ids'] == []
    assert rejected['previous_pool_retirement']['applied'] is False

    accepted, _ = _run(monkeypatch, tmp_path / 'accepted',
                       script=['VALID', 'VALID', 'VALID'], rounds=0)
    assert accepted['persisted_question_ids']
    assert accepted['previous_pool_retirement']['applied'] is True
