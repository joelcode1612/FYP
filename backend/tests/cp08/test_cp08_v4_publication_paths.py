"""CP08-V4 -- publication path routing, and the two reported defects.

Pure unit tests: no database, no network, no files written. The publication
services are exercised through their routing decisions with a stub legacy
service and a stubbed readiness verdict, so the tests assert *which path ran*
and *what was reported* rather than what a database returned.

What these tests do not prove: that a real assessment with a confirmed v7 pool
publishes, that distribution rows land, or that a respondent can answer. Those
are integration facts and are left to owner acceptance testing.
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path
from uuid import UUID

import pytest

from sitewise.domain.cq_runtime import CqRefused
from sitewise.services import dynamic_cq_publication as dcp
from sitewise.services import publication_readiness_v2 as readiness

OWNER = UUID('f56fa3fa-6dde-4176-92e5-d8a460aafd01')
ASSESSMENT = UUID('da774d86-2e75-41a5-8ab2-39bb96a7cd12')


def _verdict(*, eligible: bool) -> dict:
    return {
        'eligible': eligible,
        'blockers': [] if eligible else [
            {'code': 'PUB_01', 'message': 'No confirmed question pool.'}],
        'requirements': [
            {'id': f'PUB_0{i}', 'status': 'SATISFIED' if eligible else 'NOT_SATISFIED'}
            for i in range(1, 8)],
        'satisfied_count': 7 if eligible else 0,
        'total': 7,
        'verdict': 'ELIGIBLE' if eligible else 'NOT_SATISFIED',
        'outstanding': [] if eligible else ['PUB_01'],
        'verification': {'assessment_revision': 3, 'confirmation_id': None},
    }


class _Legacy:
    """Stands in for ``PublicationService``. Fails loudly if it is consulted."""

    def __init__(self):
        self.store = object()
        self.calls: list[str] = []

    def publish(self, *args, **kwargs):
        self.calls.append('publish')
        raise AssertionError('the retired legacy path was used to publish')

    def preview(self, *args, **kwargs):
        self.calls.append('preview')
        raise AssertionError('the retired legacy path was used to preview')


# -- CP01: legacy path retired from the entrepreneur workflow ----------------

def test_non_dynamic_publish_is_refused_and_legacy_never_runs(monkeypatch):
    monkeypatch.setattr(dcp, 'is_dynamic_assessment', lambda a, u: False)
    monkeypatch.setattr(readiness, 'verify', lambda **k: _verdict(eligible=False))
    legacy = _Legacy()
    service = dcp.DynamicPublicationService(legacy)

    with pytest.raises(CqRefused) as caught:
        service.publish(ASSESSMENT, OWNER, expected_revision=3)

    assert caught.value.code == 'CQ_CONFIRMED_POOL_REQUIRED'
    assert caught.value.status == 409
    assert legacy.calls == []


def test_refusal_carries_the_seven_requirements(monkeypatch):
    """The owner is told what is missing, not just that something is."""
    monkeypatch.setattr(dcp, 'is_dynamic_assessment', lambda a, u: False)
    monkeypatch.setattr(readiness, 'verify', lambda **k: _verdict(eligible=False))
    service = dcp.DynamicPublicationService(_Legacy())

    with pytest.raises(CqRefused) as caught:
        service.publish(ASSESSMENT, OWNER)

    detail = caught.value.detail
    assert len(detail['requirements']) == 7
    assert detail['requirement_summary']['total'] == 7
    assert detail['requirement_summary']['satisfied'] == 0
    assert caught.value.blockers == [{'code': 'PUB_01',
                                      'message': 'No confirmed question pool.'}]


def test_non_dynamic_preview_reports_instead_of_delegating(monkeypatch):
    """Stage 5 must still render the seven rows for a non-dynamic assessment."""
    monkeypatch.setattr(dcp, 'is_dynamic_assessment', lambda a, u: False)
    monkeypatch.setattr(readiness, 'verify', lambda **k: _verdict(eligible=False))
    legacy = _Legacy()
    service = dcp.DynamicPublicationService(legacy)

    report = service.preview(ASSESSMENT, OWNER)

    assert legacy.calls == []
    assert report['state'] == 'PREVIEW'
    assert report['publication_eligible'] is False
    assert len(report['publication_requirements']) == 7
    assert report['resolution_refusal'] == 'CQ_CONFIRMED_POOL_REQUIRED'
    assert report['publication_requirement_summary']['total'] == 7


def test_retired_path_reports_the_same_contract_shape(monkeypatch):
    """The refusal report keeps every key Stage 5 reads, explicitly empty."""
    monkeypatch.setattr(dcp, 'is_dynamic_assessment', lambda a, u: False)
    monkeypatch.setattr(readiness, 'verify', lambda **k: _verdict(eligible=False))
    report = dcp.DynamicPublicationService(_Legacy()).preview(ASSESSMENT, OWNER)

    for key in ('release_id', 'manifest_hash', 'manifest', 'question_count',
                'authorized_count', 'already_published', 'campaign',
                'fielding_authorized', 'fielding_blockers'):
        assert key in report
    assert report['release_id'] is None
    assert report['question_count'] == 0
    assert report['fielding_blockers'] == []


def test_legacy_classification_still_marks_its_own_releases_synthetic():
    """CP01: retirement must not relabel what the remaining callers produce."""
    from sitewise.services import cq_publication_service as legacy
    assert legacy.SOURCE_CLASS == 'SYNTHETIC_FIXTURE'


# -- CP03: the two reported defects -----------------------------------------

def test_explanation_context_is_not_gated_by_the_synthetic_preview_flag():
    """A test-only switch must not gate a production explanation writer.

    Asserted structurally because the function's body opens database sessions;
    exercising it here would be an integration test in disguise. The check walks
    the parsed body rather than the source text, so the explanatory comment that
    names the flag does not satisfy it -- only a real attribute access would.
    """
    from sitewise.api.v1 import customer_questionnaire as api

    tree = ast.parse(inspect.getsource(api.explanation_context_bundle).lstrip())
    accessed = {node.attr for node in ast.walk(tree)
                if isinstance(node, ast.Attribute)}
    assert 'cq_synthetic_preview_enabled' not in accessed


def test_egd_adoption_stub_accepts_the_strict_keyword():
    """The reported ``strict=`` incompatibility was in the test, not the service.

    ``_adopted_execution_policy`` declares ``strict`` as a keyword-only argument
    and line 428 passes ``strict=False``. This asserts both halves, so the next
    stub written against it cannot silently drift again.
    """
    from sitewise.services import confirmed_routing_policy as policy

    signature = inspect.signature(policy._adopted_execution_policy)
    assert 'strict' in signature.parameters
    assert signature.parameters['strict'].kind is inspect.Parameter.KEYWORD_ONLY

    module_path = Path(policy.__file__)
    tree = ast.parse(module_path.read_text(encoding='utf-8'))
    calls = [node for node in ast.walk(tree)
             if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name)
             and node.func.id == '_adopted_execution_policy'
             and any(k.arg == 'strict' for k in node.keywords)]
    assert calls, 'strict=False adoption call disappeared'
    assert all(k.value.value is False for c in calls for k in c.keywords
               if k.arg == 'strict' and isinstance(k.value, ast.Constant))
