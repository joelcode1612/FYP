"""Readback must not require row locks or promote unconfirmed contexts."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from sitewise.core.exceptions import ConflictError
from sitewise.services.persisted_business_context_service import PersistedBusinessContextService as Service
from sitewise.services.ports.business_context_store_port import ContextActor, ContextSelection


def state(*, revision=14, confirmed=14, write=False):
    aid, owner, cid = uuid4(), uuid4(), uuid4()
    selection = ContextSelection(aid, cid, 14, None)
    actor = ContextActor(owner, 'entrepreneur')
    calls = []

    def assessment(a, o):
        assert (a, o) == (aid, owner)
        calls.append('read')
        return {'revision': revision, 'confirmed_revision': confirmed}

    def locked(a, o):
        if not write:
            raise AssertionError('row lock forbidden in read-only reproduction')
        calls.append('lock')
        return {'revision': revision, 'confirmed_revision': confirmed}

    def ensure(*args):
        if not write:
            raise AssertionError('build insertion forbidden in read-only reproduction')
        calls.append('ensure')

    repo = SimpleNamespace(get_assessment=assessment, get_assessment_for_update=locked,
        get_confirmation=lambda c, o: {'assessment_id': aid, 'assessment_revision': 14})
    unit = SimpleNamespace(m2=repo, ensure_build=ensure,
        read_build=lambda c, o: {'assessment_id': aid, 'assessment_revision': 14})
    return unit, selection, actor, calls


def test_confirmed_reproduction_works_without_lock_or_build_write():
    unit, selection, actor, calls = state()
    Service._select(unit, selection, actor, initialize_build=False)
    assert calls == ['read']


@pytest.mark.parametrize('revision,confirmed', [(15,14), (14,None), (15,15)])
def test_read_only_reproduction_still_rejects_changed_or_unconfirmed_revision(revision, confirmed):
    unit, selection, actor, calls = state(revision=revision, confirmed=confirmed)
    with pytest.raises(ConflictError):
        Service._select(unit, selection, actor, initialize_build=False)


def test_construction_preserves_serialization_and_build_initialization():
    unit, selection, actor, calls = state(write=True)
    Service._select(unit, selection, actor)
    assert calls == ['lock', 'ensure']


def test_synthetic_inspection_accepts_configured_connector_but_still_uses_guarded_service(monkeypatch):
    from pydantic import SecretStr
    from sitewise.api.v1 import synthetic_inspection as api
    from sitewise.api.v1 import customer_questionnaire as cq
    monkeypatch.setattr(api.settings, 'cq_synthetic_preview_enabled', True)
    monkeypatch.setattr(api.settings, 'ee01_database_url', SecretStr(
        'postgresql+psycopg2://sitewise_ee01_reader:test-only@localhost:5432/Final_Location_Analysis'))
    monkeypatch.setattr(api.settings, 'ee01_expected_database', 'Final_Location_Analysis')
    sentinel = object()
    monkeypatch.setattr(cq, '_ee01_engine', lambda raw: sentinel)
    service = api.get_inspector()
    assert service.engine is sentinel


def test_synthetic_inspection_refuses_undeclared_database(monkeypatch):
    from pydantic import SecretStr
    from fastapi import HTTPException
    from sitewise.api.v1 import synthetic_inspection as api
    monkeypatch.setattr(api.settings, 'cq_synthetic_preview_enabled', True)
    monkeypatch.setattr(api.settings, 'ee01_database_url', SecretStr(
        'postgresql+psycopg2://reader:test-only@localhost:5432/other_database'))
    monkeypatch.setattr(api.settings, 'ee01_expected_database', 'Final_Location_Analysis')
    with pytest.raises(HTTPException) as exc:
        api.get_inspector()
    assert exc.value.status_code == 503
