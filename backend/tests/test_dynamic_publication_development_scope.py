"""Research advisories must not become a publication gate."""
from types import SimpleNamespace
from uuid import uuid4
import pytest
from sitewise.services.dynamic_cq_publication import (
    DynamicPublicationService,
    require_publishable_pool,
)


def test_research_advisory_pool_is_publishable_for_production():
    """Owner decision 2026-12-10: external research is disabled.

    A pool whose questions carry research advisories is a production pool. It
    used to raise CQ_DEFERRED_RESEARCH_REVIEW_REQUIRED, which made every
    advisory-bearing questionnaire unpublishable.
    """
    pool = {'development_only': False,
            'research_advisories': [{'question_id': 'v7:1',
                                     'advisories': ['OBJECTIVE_NOT_ELIGIBLE']}]}
    require_publishable_pool(pool)  # must not raise
    assert pool['research_advisories'][0]['question_id'] == 'v7:1'


def test_explicit_synthetic_run_still_validated_and_advisories_preserved():
    pool = {'development_only': False,
            'research_advisories': [{'question_id': 'v7:1', 'advisories': ['X']}]}
    require_publishable_pool(pool, synthetic_run_id=uuid4())
    assert pool['research_advisories'] == [{'question_id': 'v7:1', 'advisories': ['X']}]


def test_invalid_synthetic_run_is_still_refused():
    with pytest.raises(ValueError):
        require_publishable_pool({'development_only': False}, synthetic_run_id='not-a-run')


def _report_source():
    manifest = {
        'questions': [{'question_id': 'q1'}, {'question_id': 'q2'}],
        'authorized_question_ids': ['q1', 'q2'],
    }
    binding = {
        'assessment_id': 'assessment-1',
        'revision': 14,
        'confirmation_id': 'confirmation-1',
        'context_id': 'context-1',
        'context_packet_hash': 'hash-1',
    }
    return manifest, {}, binding, {}


def test_first_publish_report_carries_committed_assignment_receipt():
    report = DynamicPublicationService(legacy=SimpleNamespace(store=None))._report(
        _report_source(), 'owner-1', 'PUBLISHED',
        campaign={'id': 'campaign-1', 'release_id': 'release-1'},
        assignments=2, already_published=False,
    )
    assert report['state'] == 'PUBLISHED'
    assert report['already_published'] is False
    assert report['release_id']
    assert report['manifest_hash']
    assert report['assignments'] == 2


def test_preview_without_release_has_no_assignment_receipt():
    report = DynamicPublicationService(legacy=SimpleNamespace(store=None))._report(
        _report_source(), 'owner-1', 'PREVIEW',
    )
    assert report['already_published'] is False
    assert report['assignments'] is None


def test_idempotent_publish_report_still_identifies_existing_release():
    report = DynamicPublicationService(legacy=SimpleNamespace(store=None))._report(
        _report_source(), 'owner-1', 'ALREADY_PUBLISHED',
        campaign={'id': 'campaign-1', 'release_id': 'release-1'},
        assignments=2, already_published=True,
    )
    assert report['state'] == 'ALREADY_PUBLISHED'
    assert report['already_published'] is True
    assert report['assignments'] == 2
