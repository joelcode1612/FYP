"""Authenticated, assessment-bound readback of candidate explanation results.

This is a read-only companion to the existing explanation service. It does not
render new prose, create a second explanation model or decide admission. It proves
that a stored result belongs to the caller's assessment, campaign, EE-01 snapshot
and question before returning it, and it refuses stale or authority-asserting
rows.
"""
from __future__ import annotations

import json
from uuid import UUID

from sitewise.domain.cq_runtime import CqRefused
from sitewise.project1.explanation_registry import load_registry
from sitewise.project1.explanation_store import (
    AUDIT_SCHEMA_RULES, audit_gap, staleness_reason)

WITHHELD_STATE = 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE'

#: Model identities that did not come from the governed provider.
#:
#: A row written by the explanation test-suite records the identity it ran
#: under, and that identity is `MOCKED-EXPLANATION-MODEL`. Such a row can be
#: `validation_status='valid'` with `authority='CANDIDATE_UNVERIFIED'` — the two
#: conditions this service used to require — so without an identity check a
#: fixture explanation would be served, and printed in the report, exactly like
#: a genuine one. The historical rows are kept (their provenance is the point);
#: they are simply refused for live reporting.
#:
#: The rule is deliberately narrow: it only rejects an identity that names
#: itself as non-live. A future provider that returns a versioned model id is
#: not refused, and a deterministic row (`execution_kind='DETERMINISTIC_ONLY'`,
#: no model at all) is not refused either — that is the authorised fallback.
NON_LIVE_MODEL_MARKERS = ('MOCKED', 'FIXTURE', 'TEST-ONLY')


def _is_non_live_model(model_returned: str | None) -> bool:
    """True when a recorded model identity did not come from the provider."""
    if not model_returned:
        return False
    identity = model_returned.strip().upper()
    return any(marker in identity for marker in NON_LIVE_MODEL_MARKERS)



class ExplanationReadService:
    def __init__(self, ee01, store):
        self.ee01 = ee01
        self.store = store

    @staticmethod
    def _context(readback) -> dict:
        context = readback.get('context')
        if isinstance(context, str):
            context = json.loads(context)
        if not isinstance(context, dict):
            raise CqRefused('EXPLANATION_CONTEXT_UNAVAILABLE', 503)
        return context

    @staticmethod
    def _question_matches(snapshot_slot: str | None, question_id: str) -> bool:
        if not snapshot_slot:
            return True
        if snapshot_slot.startswith('Q10:') or question_id.startswith('Q10:'):
            return snapshot_slot.split(':', 1)[0] == question_id.split(':', 1)[0]
        return snapshot_slot == question_id

    def read(self, actor: UUID, assessment_id: UUID, campaign_id: UUID,
             snapshot_id: UUID, question_id: str,
             *, expected_context_hash: str | None = None,
             explanation_context: dict | None = None,
             official: bool = False) -> dict:
        if official:
            raise CqRefused('EXPLANATION_OFFICIAL_RELEASE_NOT_AUTHORIZED', 403)
        readback = self.ee01.report_readback(actor, assessment_id, campaign_id, snapshot_id)
        if readback.get('status') != WITHHELD_STATE:
            raise CqRefused('EXPLANATION_ADMISSION_STATE_CHANGED', 503)
        context = self._context(readback)
        context_hash = str(readback.get('context_hash') or '')
        if expected_context_hash and context_hash != expected_context_hash:
            raise CqRefused('EXPLANATION_CONTEXT_HASH_MISMATCH', 409)
        if (str(context.get('assessment_id')) != str(assessment_id)
                or str(context.get('campaign_id')) != str(campaign_id)
                or str(context.get('snapshot_id')) != str(snapshot_id)
                or context.get('authority') != 'AUTHORITY_UNVERIFIED'):
            raise CqRefused('EXPLANATION_SOURCE_BINDING_INVALID', 409)

        snapshot = self.ee01.read(actor, assessment_id, campaign_id, snapshot_id)
        if (str(snapshot.get('assessment_id')) != str(assessment_id)
                or str(snapshot.get('campaign_id')) != str(campaign_id)
                or str(snapshot.get('id')) != str(snapshot_id)
                or not self._question_matches(snapshot.get('slot_id'), question_id)):
            raise CqRefused('EXPLANATION_SNAPSHOT_BINDING_INVALID', 409)

        result = self.store.current(
            assessment_id=str(assessment_id), snapshot_id=str(snapshot_id),
            question_id=question_id)
        if result is None:
            raise CqRefused('EXPLANATION_RESULT_NOT_FOUND', 404)
        if (result.owner_user_id != str(actor)
                or result.assessment_id != str(assessment_id)
                or result.campaign_id != str(campaign_id)
                or result.snapshot_id != str(snapshot_id)):
            raise CqRefused('EXPLANATION_RESULT_BINDING_INVALID', 409)

        from sitewise.services.explanation_registry_binding import for_snapshot
        registry=for_snapshot(self.ee01,actor=actor,assessment_id=assessment_id,
            campaign_id=campaign_id,snapshot_id=snapshot_id,snapshot=snapshot)
        source_fingerprint = str(snapshot.get('fingerprint'))
        from sitewise.project1.explanation_context import PROMPT_VERSION as CONTEXT_PROMPT, context_source_fingerprint
        from sitewise.project1.explanation_technical import ENTREPRENEUR_VERSIONS
        # Both context-bound prompt versions carry the same binding obligation:
        # the result must belong to the recomputed context packet for *this*
        # assessment, campaign, snapshot and question. Adding the reader-facing
        # versions to this branch widens which prompt may be read; it does not
        # relax a single one of the checks.
        if result.prompt_version in (CONTEXT_PROMPT, *ENTREPRENEUR_VERSIONS):
            b = (explanation_context or {}).get('bindings') or {}
            if (not explanation_context
                    or b.get('assessment_id') != str(assessment_id)
                    or b.get('campaign_id') != str(campaign_id)
                    or b.get('snapshot_id') != str(snapshot_id)
                    or b.get('question_id') != question_id
                    or b.get('snapshot_fingerprint') != source_fingerprint
                    or b.get('evidence_context_hash') != context_hash
                    or result.context_id != explanation_context.get('context_hash')):
                raise CqRefused('EXPLANATION_CONTEXT_RESULT_BINDING_INVALID', 409)
            source_fingerprint = context_source_fingerprint(explanation_context)
        reason = staleness_reason(
            result, source_fingerprint=source_fingerprint,
            registry_version=registry.registry_version,
            ruleset_version=str(snapshot.get('question_version')))
        if reason:
            raise CqRefused(f'EXPLANATION_RESULT_STALE:{reason}', 409)
        if result.validation_status != 'valid':
            raise CqRefused('EXPLANATION_RESULT_INVALID', 409)
        if result.admitted or result.authority != 'CANDIDATE_UNVERIFIED':
            raise CqRefused('EXPLANATION_RESULT_AUTHORITY_INVALID', 409)
        # A validated row is not automatically a live row. A mock-generated
        # result satisfies every check above, so provenance is checked here
        # rather than assumed from the presence of a record.
        if _is_non_live_model(result.model_returned):
            raise CqRefused('EXPLANATION_RESULT_NOT_LIVE', 409)

        return {
            'contract_version': 'ee01-explanation-readback/1',
            'assessment_id': str(assessment_id),
            'campaign_id': str(campaign_id),
            'snapshot_id': str(snapshot_id),
            'question_id': question_id,
            'result_id': result.result_id,
            'source_fingerprint': result.source_fingerprint,
            'context_id': result.context_id,
            'registry_version': result.registry_version,
            'registry_sha256': result.registry_sha256,
            'ruleset_version': result.ruleset_version,
            'validation_status': result.validation_status,
            # The rules that actually ran for *this* result. A result written
            # before 2026-11-29 carries V01-V09; one written after carries V10.
            'validation_rules': list(result.validation_rules),
            # The rules the deployed audit table admits. Surfaced separately from
            # the row's own rules because the two answer different questions:
            # "what did we evaluate?" and "what can we record?". Without this the
            # reader has to infer the schema from the constant in the code, and a
            # schema that silently admits one rule fewer than the engine evaluates
            # is exactly the omission this contract exists to make visible.
            'audit_schema_rules': sorted(AUDIT_SCHEMA_RULES),
            'validation_failures': [dict(item) for item in result.validation_failures],
            # Rules that ran but have no audit row. Empty now that the audit
            # table's CHECK admits V10; still computed rather than hardcoded to
            # ``[]`` so a future rule that outruns the schema reappears here
            # instead of being assumed recordable.
            'audit_gap': audit_gap(result.validation_rules),
            'stale_reason': result.stale_reason,
            'admission_state': readback['status'],
            'admitted': False,
            'authority': result.authority,
            'execution_kind': result.execution_kind,
            'outcome': result.outcome,
            'run_id': result.run_id,
            'attempt_no': result.attempt_no,
            # Provenance of the prose itself. `execution_kind` was already
            # reported; the model identity was not, which left a reader unable
            # to tell a provider-generated explanation from a test fixture.
            # Null for the deterministic fallback, which has no model.
            'model_requested': result.model_requested,
            'model_returned': result.model_returned,
            'prompt_version': result.prompt_version,
            'prompt_sha256': result.prompt_sha256,
            'request_sha256': result.request_sha256,
            'interpretation_scope': ('SYNTHETIC_TECHNICAL_ONLY' if result.prompt_version in ('EE01-EXPLANATION-SYNTHETIC-TECHNICAL-1','EE01-EXPLANATION-SYNTHETIC-TECHNICAL-2') else None),
            'created_at': result.created_at,
            'candidate': {
                'origin': ('LLM' if result.execution_kind=='AI_ATTEMPTED' and result.outcome=='AI_VALIDATED' else 'DETERMINISTIC_TEMPLATE'),
                'headline': result.headline,
                'observation_interpretation': result.observation_interpretation,
                'research_interpretation': result.research_interpretation,
                'planning_implication': result.planning_implication,
                'limitations': result.limitations,
                'summary': result.summary,
                'insufficient_evidence': result.insufficient_evidence,
                'missing_evidence_references': list(result.missing_evidence_references),
                'report_sections': list(result.report_sections),
            },
            'scientific_acceptance': False,
            'report_release_authorized': False,
        }
