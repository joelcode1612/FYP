"""Hermetic retirement/target/integrity regressions: no DB or provider writes."""
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.engine import make_url

from sitewise.core.config import Settings, settings
from sitewise.db import m2_session, targets
from sitewise.project1.research_artifacts import (
    ArtifactIntegrityError, ROOT, validate_manifest, historical_ruleset_identity,
)


def test_removed_settings_are_not_runtime_dependencies():
    names = Settings.model_fields
    assert 'project1_bdj_contract' not in names
    assert 'm2_database_url' not in names
    assert 'm2_default_instrument_code' not in names
    for prefix in ('project1_rules_m2v2_', 'project1_objective_prompt_',
                   'project1_issue_policy_'):
        assert not any(name.startswith(prefix) for name in names)


def test_expected_database_is_guard_not_second_target():
    primary = make_url(settings.database_url)
    assert settings.m2_expected_database == primary.database
    with pytest.raises(ValueError, match='M2_EXPECTED_DATABASE'):
        Settings(_env_file=None, database_url=settings.database_url,
                 m2_expected_database='deliberately_different_target')


def test_all_m2_connections_use_central_target(monkeypatch):
    monkeypatch.setattr(m2_session, '_engine', lambda raw: raw)
    assert m2_session.get_m2_engine() == settings.database_url
    assert m2_session.get_bcb_engine() == settings.database_url


@pytest.mark.parametrize('change', [dict(host='drift.invalid'), dict(port=1),
                                   dict(database='drift'), dict(drivername='sqlite')])
def test_runtime_roles_cannot_drift_to_another_endpoint(change):
    url = make_url(settings.database_url).set(**change)
    with pytest.raises(ValueError):
        targets.verified_research_url(url.render_as_string(hide_password=False))


def test_separate_role_credentials_still_use_the_central_endpoint():
    raw = make_url(settings.database_url).set(username='p1_m2_runtime', password='test')
    assert targets.verified_research_url(raw.render_as_string(hide_password=False)) == raw


def test_restricted_role_and_actor_rebind_on_each_transaction(monkeypatch):
    from sitewise.repositories import m2_context_bindings
    listeners, calls = [], []
    class FakeSession:
        def __init__(self, engine): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
    monkeypatch.setattr(m2_session, 'get_m2_engine', lambda: object())
    monkeypatch.setattr(m2_session, 'Session', FakeSession)
    monkeypatch.setattr(m2_session.event, 'listen', lambda session, event, fn: listeners.append(fn))
    monkeypatch.setattr(m2_session.event, 'remove', lambda *args: None)
    monkeypatch.setattr(m2_context_bindings, 'bind_restricted_principal',
                        lambda connection, actor: calls.append((connection, actor)))
    actor = uuid4()
    with m2_session.m2_session_for(actor) as session:
        listeners[0](session, None, 'first-transaction')
        listeners[0](session, None, 'after-rollback')
    assert calls == [('first-transaction', actor), ('after-rollback', actor)]


def test_retired_writes_are_absent_and_historical_reads_remain():
    from sitewise.api.v1 import m2, project1_workflow, project1_objective_proposals
    routes = [r for module in (m2, project1_workflow, project1_objective_proposals)
              for r in module.router.routes]
    writes = [r.path for r in routes if 'POST' in getattr(r, 'methods', ())]
    assert not any('/bdj/evaluate' in p or '/business-understanding' in p
                   or '/objective-proposals' in p for p in writes)
    reads = [r.path for r in routes if 'GET' in getattr(r, 'methods', ())]
    assert any('/bdj/current' in p for p in reads)
    assert any(p.endswith('/objective-proposals/{proposal_id}/decision') for p in reads)
    assert any(p.endswith('/objective-proposals/{proposal_id}/admission') for p in reads)
    assert any(p.endswith('/technical-audit/runs/{run_id}') for p in reads)


def test_active_instrument_has_one_authoritative_policy():
    from sitewise.services.active_m2_policy import ACTIVE_M2_CODE
    from sitewise.services.assessment_link_service import default_instrument_code
    assert default_instrument_code() == ACTIVE_M2_CODE


def test_manifest_passes_and_preserves_historical_identity():
    result = validate_manifest()
    assert len(result['artifacts']) >= 9
    assert historical_ruleset_identity('M2V2-historical')['purpose'] == 'historical-readback'


def test_manifest_rejects_changed_bytes(tmp_path):
    (tmp_path / 'artifact.txt').write_text('modified content')
    path = tmp_path / 'manifest.json'
    path.write_text(json.dumps({'schema_version': 'sitewise-research-artifacts/1',
        'artifacts': {'test': {'kind': 'file-lf', 'path': 'artifact.txt',
                                'sha256': '0' * 64}}}))
    with pytest.raises(ArtifactIntegrityError, match='FINGERPRINT_MISMATCH'):
        validate_manifest(path, tmp_path)


def test_manifest_is_not_an_approval_receipt():
    manifest = validate_manifest()
    for entry in manifest['artifacts'].values():
        assert 'adoption_receipt' not in entry
        assert 'approval_state' not in entry
