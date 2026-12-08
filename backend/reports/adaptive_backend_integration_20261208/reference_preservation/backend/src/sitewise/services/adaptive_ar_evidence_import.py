"""Guarded bridge from accepted full-pool AR evidence to application review.

This module does not call a provider, write a row or publish a questionnaire.
It validates that a captured AR evidence bundle is the exact verified run bound
to the exact source context, then projects its accepted proposals into records
that the existing ``routing_design_store.record_admitted`` lifecycle can persist.
Review, adoption and EGD-CS policy adoption remain separate owner actions.

The hard stop is the source binding. A target assessment whose confirmation,
context id, packet hash or revision differs is refused; no approximate packet
or rebound hash is accepted.
"""
from __future__ import annotations

import uuid
from typing import Any

from sitewise.project1.contracts import WorkflowHeld, digest

EXPECTED_ASSESSMENT_ID = '5d961aa4-a1af-4425-b21e-7c7b7cbdf60a'
EXPECTED_CONFIRMATION_ID = '233b6055-9713-4ba2-b39c-4103fe4a9776'
EXPECTED_CONTEXT_ID = 'e734416b-728f-565b-a487-4012a1303bfc'
EXPECTED_CONTEXT_PACKET_HASH = (
    '45995d125cbe3ee12a9db9fcf2344e254c997b68e037a39086465ac7399ee40e')
EXPECTED_REVISION = 14
EXPECTED_AR_PROMPT_VERSION = 'AR-LT-PROMPT-4-POOL-2-COMPLETE-STRICTDEP-1'
EXPECTED_AR_PROMPT_SHA256 = (
    'fc05ab3e9e3f51e87c8c812bdef856c193d7b08aae8c3c5f2e4b233f2dbaea03')
EXPECTED_AR_CONTEXT_DIGEST = (
    '1c77910d7a1813fc9ae6465595c29e003bc7fc2443843b18bad1e280b0e96b36')
EXPECTED_DESIGN_DIGEST = (
    '5190a1b130561bfd86ce1efc8366913b2e8c8f190feb19fe0d7d24a2d5a73a07')
EXPECTED_ACCEPTED_KEYS = frozenset({
    'Q03_O02_COMPANION',
    'Q06_O04_FEATURE',
    'Q12_AO03_ACCESS_FIX',
    'Q14_AO03_WALK_FIX',
})
EXPECTED_PROPOSAL_IDS = frozenset({'PROP_' + key for key in EXPECTED_ACCEPTED_KEYS})


def _text(value: Any) -> str:
    return '' if value is None else str(value).strip()


def validate_source_binding(binding: dict) -> dict:
    """Refuse evidence import unless the current source binding is exact."""
    expected = {
        'assessment_id': EXPECTED_ASSESSMENT_ID,
        'confirmation_id': EXPECTED_CONFIRMATION_ID,
        'context_id': EXPECTED_CONTEXT_ID,
        'context_packet_hash': EXPECTED_CONTEXT_PACKET_HASH,
        'revision': EXPECTED_REVISION,
    }
    actual = {key: _text(binding.get(key)) for key in expected}
    if actual['revision']:
        try:
            actual['revision'] = int(actual['revision'])
        except (TypeError, ValueError):
            pass
    if actual != expected:
        raise WorkflowHeld('AR_EVIDENCE_SOURCE_BINDING_MISMATCH')
    return actual


def validate_evidence(bundle: dict, binding: dict) -> dict:
    """Validate the accepted run and return its four governed proposals."""
    source = validate_source_binding(binding)
    if not isinstance(bundle, dict):
        raise WorkflowHeld('AR_EVIDENCE_BUNDLE_REQUIRED')
    if _text(bundle.get('contract')) != 'COMPLETE-QUESTIONNAIRE-VERIFICATION/1':
        raise WorkflowHeld('AR_EVIDENCE_CONTRACT_MISMATCH')
    if _text(bundle.get('assessment')) != EXPECTED_ASSESSMENT_ID:
        raise WorkflowHeld('AR_EVIDENCE_ASSESSMENT_MISMATCH')

    ar = bundle.get('ar') or {}
    if _text(ar.get('outcome')) != 'COMPLETE':
        raise WorkflowHeld('AR_EVIDENCE_OUTCOME_NOT_COMPLETE')
    if _text(ar.get('prompt_version')) != EXPECTED_AR_PROMPT_VERSION:
        raise WorkflowHeld('AR_EVIDENCE_PROMPT_VERSION_MISMATCH')
    if _text(ar.get('prompt_sha256')) != EXPECTED_AR_PROMPT_SHA256:
        raise WorkflowHeld('AR_EVIDENCE_PROMPT_FINGERPRINT_MISMATCH')
    if _text(ar.get('context_digest')) != EXPECTED_AR_CONTEXT_DIGEST:
        raise WorkflowHeld('AR_EVIDENCE_CONTEXT_DIGEST_MISMATCH')

    egd = bundle.get('egd_cs') or {}
    if _text(egd.get('design_digest')) != EXPECTED_DESIGN_DIGEST:
        raise WorkflowHeld('AR_EVIDENCE_DESIGN_DIGEST_MISMATCH')
    accepted = {_text(v) for v in (egd.get('adoption') or {}).get('accepted') or []}
    if accepted != EXPECTED_ACCEPTED_KEYS:
        raise WorkflowHeld('AR_EVIDENCE_ACCEPTED_PROPOSALS_MISMATCH')

    raw = ar.get('raw') or {}
    # The top-level `accepted_proposals` are the server-validated projection of
    # the provider's raw proposals. Import only those, never raw model prose.
    proposals = bundle.get('accepted_proposals') or []
    if {_text(p.get('candidate_id')) for p in proposals} != EXPECTED_PROPOSAL_IDS:
        raise WorkflowHeld('AR_EVIDENCE_PROPOSAL_SET_MISMATCH')

    meta = bundle.get('pool_metadata') or {}
    facts = meta.get('facts') or {}
    condition_ids = set(ar.get('condition_fact_ids') or [])
    for proposal in proposals:
        candidate_id = _text(proposal.get('candidate_id'))
        if _text(proposal.get('validation')) != 'ACCEPTED':
            raise WorkflowHeld('AR_EVIDENCE_PROPOSAL_NOT_ACCEPTED')
        conditions = proposal.get('cause_conditions') or []
        if len(conditions) != 1:
            raise WorkflowHeld('AR_EVIDENCE_CONDITION_SHAPE_INVALID')
        fact_id = _text(conditions[0].get('fact'))
        if fact_id not in condition_ids:
            raise WorkflowHeld('AR_EVIDENCE_FACT_NOT_AUTHORIZED')
        if _text(conditions[0].get('source_ref')) != 'GOVERNED:' + fact_id:
            raise WorkflowHeld('AR_EVIDENCE_FACT_SOURCE_REF_INVALID')
        related = [_text(v) for v in proposal.get('related_questions') or []]
        effects = [_text(e.get('question_id'))
                   for e in proposal.get('routing_effects') or []]
        if len(related) != 1 or effects != related:
            raise WorkflowHeld('AR_EVIDENCE_ROUTE_TARGET_INVALID')
        dependencies = [_text(v) for v in proposal.get('declared_dependencies') or []]
        matching = [v for v in facts.values() if isinstance(v, dict)
                    and _text((v.get('fact') or {}).get('fact_id')) == fact_id]
        if len(matching) != 1 or dependencies != [matching[0].get('primary_id')]:
            raise WorkflowHeld('AR_EVIDENCE_STRICT_DEPENDENCY_INVALID')
    return {'source': source, 'proposals': proposals, 'ar': ar, 'egd_cs': egd}


def build_import_record(bundle: dict, binding: dict, question_bindings: dict) -> dict:
    """Build a record accepted by ``routing_design_store.record_admitted``.

    ``question_bindings`` must come from the application's confirmed pool and
    map every routed question id to ``question_version`` and ``objective_id``.
    It is never inferred from provider prose.
    """
    validated = validate_evidence(bundle, binding)
    ar = validated['ar']
    if not isinstance(question_bindings, dict) or not question_bindings:
        raise WorkflowHeld('AR_EVIDENCE_QUESTION_BINDINGS_REQUIRED')

    call_id = str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        'sitewise-normalized-full-pool-ar/'
        + EXPECTED_AR_PROMPT_SHA256 + '/' + EXPECTED_AR_CONTEXT_DIGEST))
    request_record = {
        'prompt_sha256': EXPECTED_AR_PROMPT_SHA256,
        'context_digest': EXPECTED_AR_CONTEXT_DIGEST,
        'design_digest': EXPECTED_DESIGN_DIGEST,
    }
    raw_by_id = {_text(p.get('candidate_id')): p
                 for p in (ar.get('raw') or {}).get('proposals') or []}
    raw_ids = set(raw_by_id)
    if raw_ids != EXPECTED_PROPOSAL_IDS:
        raise WorkflowHeld('AR_EVIDENCE_RAW_PROPOSAL_SET_MISMATCH')

    records = []
    for accepted in validated['proposals']:
        candidate_id = _text(accepted.get('candidate_id'))
        source_proposal = raw_by_id[candidate_id]
        proposal = {**source_proposal,
                    'validation': 'ACCEPTED',
                    'compiler_defects': accepted.get('compiler_defects') or []}
        target = _text((proposal.get('routing_effects') or [])[0].get('question_id'))
        dependency = _text((proposal.get('declared_dependencies') or [])[0])
        for qid in (target, dependency):
            bound = question_bindings.get(qid)
            if not isinstance(bound, dict) or not _text(bound.get('question_version')):
                raise WorkflowHeld('AR_EVIDENCE_POOL_BINDING_MISSING')
        objective = _text((proposal.get('related_objectives') or [None])[0])
        records.append({
            'candidate_id': proposal.get('candidate_id'),
            'contract_version': _text((ar.get('raw') or {}).get('contract_version'))
            or 'p1-routing-design/1.2',
            'prompt_version': EXPECTED_AR_PROMPT_VERSION,
            'prompt_fingerprint': EXPECTED_AR_PROMPT_SHA256,
            'context_digest': EXPECTED_AR_CONTEXT_DIGEST,
            'request_sha256': digest(request_record),
            'source': 'NORMALIZED_FULL_POOL_AR',
            'answer_origin': 'CLOUD_PROVIDER',
            'assessment_id': EXPECTED_ASSESSMENT_ID,
            'assessment_revision': EXPECTED_REVISION,
            'business_context_id': EXPECTED_CONTEXT_ID,
            'objective_id': objective,
            'question_id': target,
            'question_version': _text(question_bindings[target]['question_version']),
            'decision': 'PROPOSE',
            'payload': proposal,
            'structural_validation': [{
                'candidate_id': proposal.get('candidate_id'),
                'outcome': 'ACCEPTED',
                'semantics': {'semantic_state': 'UNRESOLVED'},
            }],
            'question_bindings': question_bindings,
        })
    return {
        'call_id': call_id,
        'configuration_id': EXPECTED_AR_PROMPT_VERSION,
        'contract_version': 'p1-routing-design/1.2',
        'prompt_version': EXPECTED_AR_PROMPT_VERSION,
        'prompt_fingerprint': EXPECTED_AR_PROMPT_SHA256,
        'context_digest': EXPECTED_AR_CONTEXT_DIGEST,
        'request_sha256': digest(request_record),
        'source': 'NORMALIZED_FULL_POOL_AR',
        'answer_origin': 'CLOUD_PROVIDER',
        'assessment_id': EXPECTED_ASSESSMENT_ID,
        'assessment_revision': EXPECTED_REVISION,
        'business_context_id': EXPECTED_CONTEXT_ID,
        'question_bindings': question_bindings,
        'transition_design': validated['egd_cs'].get('design') or {},
        'candidates': records,
        # Every record shares the call identity; the store projects each one.
        'parsed_response': {'proposals': [r['payload'] for r in records]},
        'structural_validation': [row for r in records for row in r['structural_validation']],
    }


def import_records(session, bundle: dict, binding: dict, question_bindings: dict,
                   *, dry_run: bool = True) -> dict:
    """Dry-run by default. Writing still leaves candidates un-reviewed."""
    record = build_import_record(bundle, binding, question_bindings)
    if dry_run:
        return {'dry_run': True, 'would_write': len(record['candidates']),
                'call_id': record['call_id'],
                'candidate_ids': [r['candidate_id'] for r in record['candidates']]}
    from sitewise.project1.routing_design_store import record_admitted
    written = []
    for candidate in record['candidates']:
        single = {k: v for k, v in record.items()
                  if k not in ('candidates', 'parsed_response', 'structural_validation')}
        single.update(candidate)
        written.extend(record_admitted(session, single))
    return {'dry_run': False, 'written': written,
            'candidate_ids': [r['candidate_id'] for r in record['candidates']]}


__all__ = [
    'EXPECTED_ACCEPTED_KEYS', 'EXPECTED_AR_CONTEXT_DIGEST',
    'EXPECTED_AR_PROMPT_SHA256', 'EXPECTED_AR_PROMPT_VERSION',
    'EXPECTED_ASSESSMENT_ID',
    'EXPECTED_CONFIRMATION_ID', 'EXPECTED_CONTEXT_ID',
    'EXPECTED_CONTEXT_PACKET_HASH', 'EXPECTED_DESIGN_DIGEST', 'EXPECTED_PROPOSAL_IDS',
    'EXPECTED_REVISION', 'build_import_record', 'import_records',
    'validate_evidence', 'validate_source_binding',
]
