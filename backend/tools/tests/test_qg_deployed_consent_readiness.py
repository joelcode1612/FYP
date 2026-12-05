"""Prevent paid-readiness claims against the inspected v1 deployment."""
import json
from pathlib import Path

from sitewise.services.qg_v7_execution import objective_execution_blockers, execution_contract_blockers


class Result:
    def __init__(self, rows=None, value=None):
        self.rows,self.value=rows,value
    def scalar(self):return self.value
    def mappings(self):return iter(self.rows)


class MetadataConnection:
    def __init__(self, constraints, guard, installed=True):
        self.constraints,self.guard,self.installed=constraints,guard,installed
        self.queries=[]
    def execute(self, statement, params=None):
        sql=str(statement);self.queries.append(sql)
        assert sql.lstrip().upper().startswith('SELECT')
        if 'pg_get_functiondef' in sql:return Result(value=self.guard)
        if 'pg_constraint' in sql:return Result(rows=self.constraints)
        return Result(value=self.installed)


def test_inspected_v1_schema_cannot_advertise_permanent_execution_as_ready():
    evidence=json.loads((Path(__file__).parent/'fixtures/qg_consent_v1_shape.json').read_text())
    rows=evidence['constraints']
    c=MetadataConnection(rows,"NEW.consent_version='qg-v7-execution-consent/1'")
    blockers=objective_execution_blockers(c,'O01')
    assert set(blockers)=={'QG_EXECUTION_CONSENT_VERSION_UNSUPPORTED',
        'QG_EXECUTION_SLOT_BINDING_SCHEMA_UNSUPPORTED','QG_EXECUTION_AUTHORITY_VERSION_UNSUPPORTED'}


def test_current_slot_contract_has_no_common_schema_hold():
    c=MetadataConnection([
        {'conname':'m2_qg_v7_execution_consents_consent_block_check1',
         'definition':"CHECK contract IN ('qg-v7-execution-consent/1','qg-v7-execution-consent/2')"},
        {'conname':'m2_qg_v7_execution_consents_check4',
         'definition':"jsonb_build_object('round',round,'purpose',purpose,'ordinal',ordinal)"},
    ],"NEW.consent_version IN ('qg-v7-execution-consent/1','qg-v7-execution-consent/2') AND NEW.consent_version=g.consent_block->>'contract_version'")
    assert execution_contract_blockers(c)==[]


def test_missing_schema_is_not_a_ready_permanent_objective():
    assert objective_execution_blockers(MetadataConnection([],None,False),'O01') == [
        'QG_V7_REGISTRY_EXECUTION_SCHEMA_NOT_ADOPTED']
