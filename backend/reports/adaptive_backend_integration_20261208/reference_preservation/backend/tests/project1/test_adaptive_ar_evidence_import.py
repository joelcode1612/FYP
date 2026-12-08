"""Pure checks for the guarded full-pool AR evidence bridge.

No database session, provider call or publication is used. The accepted bundle
is a minimal synthetic copy of the verified evidence shape; the assertions
protect exact binding and fail-closed behaviour.
"""
import pytest

from sitewise.project1.contracts import WorkflowHeld
from sitewise.services.adaptive_ar_evidence_import import (
    EXPECTED_ACCEPTED_KEYS, EXPECTED_AR_CONTEXT_DIGEST,
    EXPECTED_AR_PROMPT_SHA256, EXPECTED_AR_PROMPT_VERSION,
    EXPECTED_DESIGN_DIGEST, build_import_record, import_records,
)

BINDING = {
    'assessment_id': '5d961aa4-a1af-4425-b21e-7c7b7cbdf60a',
    'confirmation_id': '233b6055-9713-4ba2-b39c-4103fe4a9776',
    'context_id': 'e734416b-728f-565b-a487-4012a1303bfc',
    'context_packet_hash': '45995d125cbe3ee12a9db9fcf2344e254c997b68e037a39086465ac7399ee40e',
    'revision': 14,
}


def _bundle():
    raw = []
    accepted = []
    facts = {}
    bindings = {}
    for index, key in enumerate(sorted(EXPECTED_ACCEPTED_KEYS), start=1):
        cid = 'PROP_' + key
        fact_id = 'DERIVED_' + key
        primary = 'v7:primary-' + key
        follow = 'v7:follow-' + key
        proposal = {
            'candidate_id': cid,
            'contract_version': 'p1-routing-design/1.2',
            'design_title': 'Design ' + key,
            'related_objectives': ['O02'],
            'related_questions': [follow],
            'research_contribution': 'contribution',
            'research_limitation': 'limitation',
            'cause_conditions': [{
                'fact': fact_id,
                'operator': 'IS_TRUE',
                'values': [],
                'source_ref': 'GOVERNED:' + fact_id,
            }],
            'logical_operator': 'ALL',
            'declared_dependencies': [primary],
            'routing_effects': [{'question_id': follow, 'effect': 'ADMIT'}],
            'source_references': ['GOVERNED:' + fact_id],
        }
        raw.append(proposal)
        accepted.append({**proposal, 'validation': 'ACCEPTED', 'compiler_defects': []})
        facts[key] = {
            'fact': {'fact_id': fact_id},
            'primary_id': primary,
            'follow_id': follow,
        }
        bindings[primary] = {'question_version': 'primary-v1', 'objective_id': 'O02'}
        bindings[follow] = {'question_version': 'follow-v1', 'objective_id': 'O02'}
    return {
        'contract': 'COMPLETE-QUESTIONNAIRE-VERIFICATION/1',
        'assessment': BINDING['assessment_id'],
        'accepted_proposals': accepted,
        'pool_metadata': {'facts': facts},
        'ar': {
            'outcome': 'COMPLETE',
            'prompt_version': EXPECTED_AR_PROMPT_VERSION,
            'prompt_sha256': EXPECTED_AR_PROMPT_SHA256,
            'context_digest': EXPECTED_AR_CONTEXT_DIGEST,
            'condition_fact_ids': sorted(f['fact']['fact_id'] for f in facts.values()),
            'raw': {'contract_version': 'p1-routing-design/1.2', 'proposals': raw},
        },
        'egd_cs': {
            'design_digest': EXPECTED_DESIGN_DIGEST,
            'adoption': {'accepted': sorted(EXPECTED_ACCEPTED_KEYS)},
            'design': {'contract': 'internal-test-only'},
        },
    }, bindings


def test_exact_evidence_builds_four_unreviewed_candidates():
    bundle, bindings = _bundle()
    record = build_import_record(bundle, BINDING, bindings)
    assert len(record['candidates']) == 4
    assert {c['candidate_id'] for c in record['candidates']} == {
        'PROP_' + key for key in EXPECTED_ACCEPTED_KEYS}
    assert all(c['decision'] == 'PROPOSE' for c in record['candidates'])
    assert all(c['prompt_fingerprint'] == EXPECTED_AR_PROMPT_SHA256
               for c in record['candidates'])
    # Structural acceptance is not scientific or fielding adoption.
    assert all(c['structural_validation'][0]['semantics']['semantic_state'] == 'UNRESOLVED'
               for c in record['candidates'])


def test_wrong_context_hash_is_refused():
    bundle, bindings = _bundle()
    wrong = {**BINDING, 'context_packet_hash': '0' * 64}
    with pytest.raises(WorkflowHeld) as exc:
        build_import_record(bundle, wrong, bindings)
    assert str(exc.value) == 'AR_EVIDENCE_SOURCE_BINDING_MISMATCH'


def test_tampered_prompt_fingerprint_is_refused():
    bundle, bindings = _bundle()
    bundle['ar']['prompt_sha256'] = '1' * 64
    with pytest.raises(WorkflowHeld) as exc:
        build_import_record(bundle, BINDING, bindings)
    assert str(exc.value) == 'AR_EVIDENCE_PROMPT_FINGERPRINT_MISMATCH'


def test_missing_pool_binding_is_refused():
    bundle, bindings = _bundle()
    bindings.pop(next(iter(bindings)))
    with pytest.raises(WorkflowHeld) as exc:
        build_import_record(bundle, BINDING, bindings)
    assert str(exc.value) == 'AR_EVIDENCE_POOL_BINDING_MISSING'


def test_import_is_dry_run_by_default():
    bundle, bindings = _bundle()
    result = import_records(object(), bundle, BINDING, bindings)
    assert result['dry_run'] is True
    assert result['would_write'] == 4
