"""Functional connector separation; no database/RLS acceptance claims."""
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from pydantic import SecretStr
from sitewise.api.v1 import synthetic_execution as api

READER='postgresql+psycopg2://restricted:unused@localhost:5432/Final_Location_Analysis?options=-c%20default_transaction_read_only%3Don'
WRITER='postgresql+psycopg2://restricted:unused@localhost:5432/Final_Location_Analysis'

def config(monkeypatch,writer=WRITER):
    monkeypatch.setattr(api,'settings',SimpleNamespace(cq_synthetic_interactive_enabled=True,
        cq_synthetic_execution_database_url=SecretStr(writer),ee01_database_url=SecretStr(READER),
        ee01_expected_database='Final_Location_Analysis'))

def test_explicit_execution_connector_preserves_reader_configuration(monkeypatch):
    from sitewise.api.v1 import customer_questionnaire
    config(monkeypatch)
    monkeypatch.setattr(customer_questionnaire,'_ee01_engine',lambda url:SimpleNamespace(url=url))
    service=api.get_execution()
    assert service.engine.url==WRITER
    assert api.settings.ee01_database_url.get_secret_value()==READER

@pytest.mark.parametrize('writer',['','invalid-url',WRITER.replace('5432','5544'),WRITER.replace('localhost','example.com'),WRITER.replace('Final_Location_Analysis','other')])
def test_missing_or_wrong_target_fails_without_borrowing_reader(monkeypatch,writer):
    config(monkeypatch,writer)
    with pytest.raises(HTTPException) as error:api.get_execution()
    assert error.value.status_code==503
    assert error.value.detail['code']=='SYNTHETIC_EXECUTION_TARGET_UNVERIFIED'
