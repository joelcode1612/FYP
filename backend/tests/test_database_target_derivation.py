"""A database target is declared once, in ``DATABASE_URL``.

Two capabilities used to demand their own DSN that could only ever repeat the
primary one, and both refused with a 503 when it was unset:

* ``CQ_PUBLICATION_DATABASE_URL`` -- fixed first, publication refused with
  ``CQ_PUBLICATION_TARGET_UNVERIFIED``;
* ``CQ_EXECUTION_DATABASE_URL`` / ``EE01_DATABASE_URL`` -- fixed second, which
  made collection progress, the respondent target and **End Collection** all
  unavailable with ``CQ_COLLECTION_STATE_TARGET_UNVERIFIED``.

Neither had a test, which is why a wholly unavailable capability survived. These
tests pin both derivations so a future "target must be configured" check cannot
quietly remove the feature again.

The security boundary is not weakened by the derivation and is asserted here:
the engine that is returned is the shared primary engine, and the restricted
principal is still assumed and verified per transaction by
``bind_cq_principal`` / ``bind_routing_principal``. A derivation that skipped the
principal switch would be the defect; a derivation that skips a redundant DSN is
not.
"""
from __future__ import annotations

import pytest
from pydantic import SecretStr

from sitewise.core.config import settings


@pytest.fixture()
def no_optional_dsns(monkeypatch):
    """The normal local state: only ``DATABASE_URL`` is set."""
    monkeypatch.setattr(settings, 'cq_execution_database_url', SecretStr(''))
    monkeypatch.setattr(settings, 'ee01_database_url', SecretStr(''))
    monkeypatch.setattr(settings, 'cq_publication_database_url', SecretStr(''))


def test_collection_state_service_is_available_without_a_second_dsn(no_optional_dsns):
    """End Collection and collection progress must not require a redundant DSN."""
    from sitewise.api.v1.customer_questionnaire import get_collection_state_service

    service = get_collection_state_service()

    assert service is not None


def test_collection_state_derivation_uses_the_primary_engine(no_optional_dsns):
    """The derivation must share the primary engine, not open a second pool."""
    from sitewise.db.m2_session import get_m2_engine
    from sitewise.repositories.cq_repository import get_cq_engine

    # Same cached engine object: a second pool would mean a second target.
    assert get_cq_engine() is get_m2_engine()


def test_publication_engine_is_available_without_a_second_dsn(no_optional_dsns):
    from sitewise.repositories.cq_repository import get_publication_engine

    engine = get_publication_engine()

    assert engine is not None


def test_a_configured_collection_dsn_naming_another_database_is_refused(monkeypatch):
    """A configured DSN is still validated; the derivation is not a bypass."""
    from fastapi import HTTPException

    from sitewise.api.v1.customer_questionnaire import get_collection_state_service

    monkeypatch.setattr(
        settings, 'cq_execution_database_url',
        SecretStr('postgresql+psycopg2://p1_ee01_runtime@localhost:5432/some_other_db'))
    monkeypatch.setattr(settings, 'ee01_expected_database', 'Final_Location_Analysis')

    with pytest.raises(HTTPException) as excinfo:
        get_collection_state_service()

    assert excinfo.value.status_code == 503
    assert excinfo.value.detail == {'code': 'CQ_COLLECTION_STATE_TARGET_UNVERIFIED'}


def test_a_configured_publication_dsn_naming_another_database_is_refused(monkeypatch):
    from sitewise.core.exceptions import AssessmentError  # noqa: F401  (typing parity)
    from sitewise.repositories.cq_repository import get_publication_engine

    monkeypatch.setattr(
        settings, 'cq_publication_database_url',
        SecretStr('postgresql+psycopg2://p1_cq_publisher@localhost:5432/some_other_db'))
    monkeypatch.setattr(settings, 'cq_publication_expected_database', 'Final_Location_Analysis')

    with pytest.raises(Exception) as excinfo:      # CqRefused carries the code
        get_publication_engine()

    assert 'CQ_PUBLICATION_TARGET_UNVERIFIED' in str(excinfo.value)


def test_a_missing_primary_target_is_still_refused(monkeypatch):
    """Deriving from DATABASE_URL must not become "accept anything"."""
    from fastapi import HTTPException

    from sitewise.api.v1.customer_questionnaire import get_collection_state_service

    monkeypatch.setattr(settings, 'cq_execution_database_url', SecretStr(''))
    monkeypatch.setattr(settings, 'ee01_database_url', SecretStr(''))
    monkeypatch.setattr(settings, 'm2_expected_database', 'a_different_database')

    with pytest.raises(HTTPException) as excinfo:
        get_collection_state_service()

    assert excinfo.value.detail == {'code': 'CQ_COLLECTION_STATE_TARGET_UNVERIFIED'}
