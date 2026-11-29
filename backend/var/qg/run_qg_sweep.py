"""Broad regression sweep for the QG surface after the lifecycle separation.

Runs every QG-touching module plus the two persisted-workflow modules that
exercise the candidate routes end to end. Uses the disposable clone's own
principal, for the reason recorded in ``run_privileged.py``.
"""
import os
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
env = (BACKEND / '.env').read_text(encoding='utf-8', errors='replace')
url = re.search(r'^DATABASE_URL=(.*)$', env, re.M).group(1).strip()
password = re.match(r'^[^:]+://[^:]+:([^@]+)@', url).group(1)
os.environ['DATABASE_URL'] = (
    f'postgresql+psycopg2://postgres:{password}@127.0.0.1:5433/project1_workflow_tests')

import pytest  # noqa: E402

sys.exit(pytest.main([
    'tests/project1/test_direct_qg.py',
    'tests/project1/test_direct_qg_service.py',
    'tests/project1/test_qg_batch_route.py',
    'tests/project1/test_qg_binding.py',
    'tests/project1/test_qg_candidate_live_route.py',
    'tests/project1/test_qg_candidate_provenance.py',
    'tests/project1/test_qg_consent_store.py',
    'tests/project1/test_qg_contract_v2.py',
    'tests/project1/test_qg_fixed_adapter.py',
    'tests/project1/test_qg_fixed_option_prompt_revision.py',
    'tests/project1/test_qg_fixed_options.py',
    'tests/project1/test_qg_iteration.py',
    'tests/project1/test_qg_live_candidate.py',
    'tests/project1/test_qg_live_runner.py',
    'tests/project1/test_qg_objective_authority_2_1.py',
    'tests/project1/test_qg_policy_fingerprint.py',
    'tests/project1/test_qg_policy_resolver.py',
    'tests/project1/test_qg_research_suitability_reason.py',
    'tests/project1/test_qg_retry_slots.py',
    'tests/project1/test_qg_run_provisioning.py',
    'tests/project1/test_qg_source_gate.py',
    'tests/project1/test_qg_suitability_refusal.py',
    'tests/project1/test_objective_admission_policy.py',
    'tests/project1/test_qj_qg_service.py',
    'tests/project1/test_v31_qg_v6_offline.py',
    'tests/api/test_qg_candidate_api.py',
    'tests/m2_bcb/test_candidate_revision.py',
    'tests/v31/test_track_a_persisted_workflow.py',
    '-q', '--no-header', '-p', 'no:cacheprovider', '--tb=line',
]))
