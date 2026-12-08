"""Candidate-only EE-01 explanations over the server-held readback context.

This service does NOT dispatch a prompt. That is a property of *this service*, not
of the ledger: since migration ``20261122_01`` the ``EXPLANATION`` stage **is**
registered, and ``disclosure.SyntheticExplanationDisclosure`` can authorise one
synthetic attempt bound to ``EE01-EXPLANATION-2-CAND``. The governed dispatch path
is ``explanation_execution.ExplanationExecutionService``, which requires that
binding explicitly (``authorized_prompt_version``) and validates V01–V09 before a
candidate may be used. This service injects no runner, so every candidate is
rendered locally:

* an empty authorized-claim set yields the insufficient-evidence candidate
  (prompt spec section 8);
* an authorized-claim set yields a template that restates the supplied counts,
  denominators, percentages, labels and reference periods without computing,
  rounding or aggregating anything;
* when the snapshot resolves to a Q01–Q13 item, the registry-backed
  deterministic template supplies the item-specific prose and the evidence-state
  sentence instead of the generic text. The registry is the single source of that
  prose; this module holds none of its own.

There is exactly one explanation module. The registry path is a *renderer choice*
inside it, not a second contract: the output object, the envelope, the guards and
the authority markers are unchanged.

Selection policy is strict and ordered: a validated model candidate if one is
supplied and passes every guard, otherwise the approved deterministic template,
otherwise HOLD. There is no path that emits partial prose.

``candidate.origin`` records which producer ran, so a consumer that persists only
the candidate can distinguish template prose from model prose.

This service NEVER writes to a report, admission table or any other durable
store. It reads the immutable EE-01 snapshot through its restricted principal
and returns a candidate envelope whose authority markers are all false.
"""
from __future__ import annotations

import json
from uuid import NAMESPACE_URL, UUID, uuid5

from sitewise.domain.cq_runtime import CqRefused
from sitewise.project1.contracts import WorkflowHeld, canonical, digest, no_authority
from sitewise.project1.disclosure import EXPLANATION_SCHEMA_VERSION
from sitewise.project1.explanation_contracts import (
    MAX_TEMPLATE_FINDINGS,
    SCHEMA_VERSION,
    ExplanationOutput,
    authorized_finding_output,
    insufficient_evidence_output,
    question_evidence_output,
    validate_candidate,
)
from sitewise.project1.explanation_registry import (
    decide_state,
    effective_state,
    load_registry,
    render_question,
    resolve_question,
)
from sitewise.project1.explanation_execution import (
    AI_VALIDATED,
    DETERMINISTIC_ONLY,
    ExecutionResult,
    ExplanationExecutionService,
    narrative_codes,
    validate_authoritative,
    result_record,
)
from sitewise.project1.explanation_store import build_result

CONTRACT_VERSION = 'ee01-explanation-candidate/3'
TEMPLATE_PRODUCER = 'EE01-EXPLANATION-TEMPLATE-1'
QUESTION_TEMPLATE_PRODUCER = 'EE01-EXPLANATION-QUESTION-REGISTRY-1'
EXTERNAL_PRODUCER = 'EXTERNAL_EXPLANATION_CANDIDATE'


def _numbers_in(value) -> set[str]:
    """Every number the server actually holds, so narrative cannot invent one."""
    from sitewise.project1.explanation_contracts import extract_numbers
    return extract_numbers(canonical(value))


def _explanation_authorized(finding) -> bool:
    """A finding is interpretable only when the server marked it authorized.

    Fail closed: an unmarked or malformed finding is a governance error, never a
    licence to explain held data.
    """
    return (isinstance(finding, dict) and finding.get('authorized') is True
            and isinstance(finding.get('claim_id'), str) and bool(finding['claim_id']))


class Ee01ExplanationService:
    """Reads EE-01 readback; produces a non-authoritative candidate only."""

    def __init__(self, ee01, *, candidate_source=None,
                 execution_service=None, store=None, dispatch=None,
                 execution_authorized: bool = False,
                 authorized_prompt_version: str | None = None,
                 report_sections: tuple[str, ...] = (),
                 technical_interpretation: bool = False,
                 explanation_context: dict | None = None,
                 entrepreneur_concept: dict | None = None,
                 entrepreneur_accounting: dict | None = None):
        self.ee01 = ee01
        # Validation-only seam retained for existing offline tests. It is not a
        # provider client and cannot persist model prose: only `dispatch` is a
        # governed execution seam with ledger metadata.
        self.candidate_source = candidate_source
        self.technical_interpretation=bool(technical_interpretation)
        self.explanation_context = explanation_context
        # Confirmed concept/offer/segment facts for the reader-facing contract.
        # Absent means the narrative relies on the question wording alone.
        self.entrepreneur_concept = entrepreneur_concept
        # The decomposed remainder of the answered total: how many answers sit
        # outside the substantive base and what they were. Supplied by the
        # caller from the frozen snapshot and refused unless it reconciles.
        self.entrepreneur_accounting = entrepreneur_accounting
        from sitewise.project1.explanation_technical import PROMPT_VERSION as TECHNICAL_PROMPT
        self.execution_service = execution_service or (ExplanationExecutionService(prompt_version=authorized_prompt_version or TECHNICAL_PROMPT) if self.technical_interpretation else ExplanationExecutionService())
        self.store = store
        self.dispatch = dispatch
        self.execution_authorized = bool(execution_authorized)
        self.authorized_prompt_version = authorized_prompt_version
        self.report_sections = tuple(report_sections)

    @staticmethod
    def _counts(snapshot: dict) -> dict:
        """Read the stored funnel counts without recomputing anything."""
        counts = snapshot.get('counts_json') or {}
        if isinstance(counts, str):
            counts = json.loads(counts)
        return {
            'q': int(snapshot.get('q') or 0),
            's': int(snapshot.get('s') or 0),
            'a': int(snapshot.get('a') or 0),
            'v': int(snapshot.get('v') or 0),
            'refused': int(counts.get('REFUSED') or 0),
            'invalid': int(counts.get('INVALID') or 0),
            'excluded': int(counts.get('excluded') or 0),
            'total_units': int(snapshot.get('q') or 0) + int(counts.get('excluded') or 0),
        }

    def _question_block(self, snapshot: dict, *, question_id: str | None = None, registry=None) -> dict | None:
        """Resolve the snapshot to a Q01–Q13 item and decide its evidence state.

        Returns ``None`` when the item cannot be resolved, in which case the caller
        keeps the generic explanation rather than guessing which item this is. The
        registry supplies the item's gate and routing resolution; the counts come
        from the stored snapshot, never from the caller.
        """
        registry = registry or load_registry()
        slot_id = snapshot.get('slot_id')
        if question_id and slot_id and not slot_id.startswith('Q10:'):
            # A caller-supplied item that disagrees with the snapshot's own slot
            # would bind one item's prose to another item's measurement.
            if question_id != slot_id:
                raise CqRefused('EXPLANATION_QUESTION_BINDING_MISMATCH', 409)
        entry, basis = resolve_question(registry, question_id=question_id,
                                        slot_id=slot_id)
        if entry is None:
            return None
        counts = self._counts(snapshot)
        gate, state = decide_state(entry, **counts)
        return {
            'question_id': entry.question_id,
            **({'question_version':snapshot['question_version']}
               if str(slot_id or '').startswith('v7:') else {}),
            'resolution_basis': basis,
            'instrument_gate': gate,
            'evidence_state': state,
            'effective_state': effective_state(gate, state),
            'routing_resolved': entry.routing_resolved,
            'report_sections': list(entry.report_sections),
            'template_usable_for_substantive_report':
                entry.template_usable_for_substantive_report,
            'registry_version': registry.registry_version,
            'registry_sha256': registry.sha256,
            'counts': counts,
            'response_labels': dict(entry.labels),
            'display_order': list(entry.codes),
        }

    @staticmethod
    def _packet(task_mode: str, context: dict, snapshot: dict, context_hash: str,
                question: dict | None = None) -> dict:
        """Assemble the V1.0 input contract strictly from server-held data.

        Missing fields stay empty/absent — they are never guessed from the
        client body or from an external document. ``_read`` (ee01_service.py)
        already verifies every digest before this point.
        """
        metadata = snapshot.get('metadata_json') or {}
        if isinstance(metadata, str):
            metadata = json.loads(metadata)
        findings = context.get('findings') or []
        gates = context.get('gates') or []
        codes = sorted({str(cell.get('code')) for cell in snapshot.get('cells', [])
                        if cell.get('code')})
        reference_universe = (
            list(gates) + [f.get('claim_id', '') for f in findings if f.get('claim_id')]
        )
        if question:
            # The state code and item id are themselves evidence references, so a
            # caller may name them without inventing a claim.
            reference_universe.extend([question['question_id'],
                                       question['effective_state'],
                                       question['evidence_state']])
            if question['instrument_gate']:
                reference_universe.append(question['instrument_gate'])
        return {
            'task_mode': task_mode,
            'context_id': context_hash,
            'assessment_id': str(snapshot['assessment_id']),
            'campaign_id': str(snapshot['campaign_id']),
            'cohort_id': None,
            'snapshot_id': str(snapshot['id']),
            'snapshot_hash': snapshot['fingerprint'],
            'measurement_ruleset_id': str(snapshot['question_version']),
            'measurement_ruleset_version': metadata.get('instrument_version', ''),
            'qualification_policy_version': metadata.get('qualification_versions', []),
            'privacy_policy_version': metadata.get('privacy_policy', ''),
            'report_admission_references': gates,
            'authorized_claims': findings,
            'question_versions': {
                'instrument_version': metadata.get('instrument_version', ''),
                'bank_version': metadata.get('bank_version', ''),
                'routing_version': metadata.get('routing_version', ''),
                'consent_version': metadata.get('consent_version', ''),
            },
            'approved_response_labels': dict((question or {}).get('response_labels') or {}),
            # Diagnostic aggregates are evidence of test execution, not adopted
            # scientific claims. Keep this separate from authorized_claims.
            'diagnostic_evidence': {
                'origin': metadata.get('origin','UNKNOWN'),
                'real_reportable': False,
                'interpretation_authorized': bool(findings),
                'counts': Ee01ExplanationService._counts(snapshot),
                'option_counts': [
                    {'code':cell['code'],'count':cell.get('x')}
                    for cell in snapshot.get('cells',[]) if cell.get('code')
                ],
                'limitation': 'Diagnostic aggregates do not authorize customer-demand findings or production report admission.',
            },
            'measurement_definitions': {
                'rule': metadata.get('rule', ''),
                'selection': metadata.get('selection', ''),
                'cutoff_basis': metadata.get('cutoff_basis', ''),
                'scope': snapshot.get('scope', ''),
            },
            'limitations': metadata.get('scientific_gaps', []),
            'allowed_report_destinations': [],
            'question': question,
            'reference_universe': reference_universe,
            # The disclosure port checks this against EXPLANATION_SCHEMA_VERSION
            # before anything leaves the process, and it reads the *packet*, not
            # the request. Without the key the guard raised
            # DISCLOSURE_SOURCE_CLASS_INVALID for every explanation dispatch —
            # which is why no governed explanation call had ever been made.
            'schema_version': EXPLANATION_SCHEMA_VERSION,
            # The port also compares the authorisation's fingerprint with
            # ``packet['source_fingerprint']`` (its default field name). The
            # packet only carried ``snapshot_hash``, so the check could only fail
            # with DISCLOSURE_SOURCE_MISMATCH. Both keys name the same value.
            'source_fingerprint': snapshot['fingerprint'],
        }

    def prepare(self, actor: UUID, assessment_id: UUID, campaign_id: UUID,
                snapshot_id: UUID, *, task_mode: str, context_hash: str,
                question_id: str | None = None):
        """Build the exact server-bound input without dispatch or persistence."""
        readback = self.ee01.report_readback(actor, assessment_id, campaign_id, snapshot_id)
        if readback['context_hash'] != context_hash:
            raise CqRefused('EXPLANATION_CONTEXT_HASH_MISMATCH', 409)
        if readback['status'] != 'REPORT_FINDINGS_WITHHELD_NO_AUTHORIZED_SOURCE':
            raise CqRefused('EXPLANATION_ADMISSION_STATE_CHANGED', 503)
        context = readback['context']
        if isinstance(context, str):
            context = json.loads(context)
        if context.get('authority') != 'AUTHORITY_UNVERIFIED':
            # An adopted scientific/admission authority changes the governance
            # position; V1.0 has no disclosure gate for that path. Findings being
            # present is a different question and no longer refuses here: each
            # finding must carry the server's own authorization marker.
            raise CqRefused('EXPLANATION_ADAPTER_UNVERIFIED', 503)
        findings = context.get('findings') or []
        if not all(_explanation_authorized(f) for f in findings):
            raise CqRefused('EXPLANATION_FINDING_NOT_AUTHORIZED', 503)

        snapshot = self.ee01.read(actor, assessment_id, campaign_id, snapshot_id)
        from sitewise.services.explanation_registry_binding import for_snapshot
        registry=(for_snapshot(self.ee01,actor=actor,assessment_id=assessment_id,
            campaign_id=campaign_id,snapshot_id=snapshot_id,snapshot=snapshot)
            if str(snapshot.get('slot_id') or '').startswith('v7:') else load_registry())
        question = self._question_block(snapshot, question_id=question_id,registry=registry)
        packet = self._packet(task_mode, context, snapshot, context_hash, question)
        if self.technical_interpretation:
            from sitewise.project1.explanation_technical import bind
            chart=self.ee01.dynamic_chart(actor,assessment_id,campaign_id,snapshot_id)
            # The approved V2 contract explains both controlled synthetic evidence
            # and genuine adopted customer evidence. The allow-list is taken from
            # the chart's own provenance, not from caller-supplied text; an
            # unadopted snapshot cannot enter the technical explanation path.
            provenance = (chart.get('spec') or {}).get('source_provenance')
            if provenance not in {'SYNTHETIC_TEST',
                                  'ADOPTED_DYNAMIC_CUSTOMER_EVIDENCE'}:
                raise CqRefused('EXPLANATION_TECHNICAL_SOURCE_NOT_AUTHORIZED', 403)
            packet=bind(packet,chart)
            from sitewise.project1.explanation_technical import (
                CONTEXT_PROMPT_VERSION, ENTREPRENEUR_VERSIONS)
            packet['prompt_version']=self.authorized_prompt_version
            if self.authorized_prompt_version in (CONTEXT_PROMPT_VERSION,
                                                 *ENTREPRENEUR_VERSIONS):
                from sitewise.project1.explanation_context import bind_execution_context
                if self.explanation_context is None:
                    raise CqRefused('EXPLANATION_CONTEXT_EXECUTION_CONTEXT_REQUIRED', 409)
                b = self.explanation_context.get('bindings') or {}
                if (b.get('assessment_id') != str(assessment_id)
                        or b.get('campaign_id') != str(campaign_id)):
                    raise CqRefused('EXPLANATION_CONTEXT_EXECUTION_SCOPE_MISMATCH', 409)
                packet = bind_execution_context(packet, self.explanation_context)
                if self.authorized_prompt_version in ENTREPRENEUR_VERSIONS:
                    # Additive: the audit block from ``bind`` stays, and this
                    # adds the reader-facing reading of the same measurement.
                    from sitewise.project1.explanation_technical import bind_entrepreneur
                    packet = bind_entrepreneur(packet, chart, self.explanation_context,
                                               self.entrepreneur_concept,
                                               self.entrepreneur_accounting)
        return readback,registry,question,packet

    def explain(self, actor: UUID, assessment_id: UUID, campaign_id: UUID,
                snapshot_id: UUID, *, task_mode: str, claim_ids: list[str],
                context_hash: str, question_id: str | None = None) -> dict:
        from sitewise.project1.explanation_technical import SUPPORTED_PROMPTS
        if self.technical_interpretation and (not self.execution_authorized or self.dispatch is None
                or self.authorized_prompt_version not in SUPPORTED_PROMPTS):
            raise CqRefused('EXPLANATION_TECHNICAL_EXECUTION_CONSENT_REQUIRED',403)
        readback,registry,question,packet=self.prepare(actor,assessment_id,campaign_id,snapshot_id,
            task_mode=task_mode,context_hash=context_hash,question_id=question_id)
        findings=packet['authorized_claims']
        if self.technical_interpretation:
            findings=[{'claim_id':packet['technical_interpretation']['claim_id'],
                'question_id':question['question_id'],'authorized':True,'scope':'SYNTHETIC_TECHNICAL_ONLY'}]
        permitted = {f['claim_id'] for f in findings}
        if not set(claim_ids) <= permitted:
            raise CqRefused('EXPLANATION_CLAIM_NOT_AUTHORIZED', 409)

        selected = []
        wanted = set(claim_ids)
        for finding in findings:
            if not wanted or finding['claim_id'] in wanted:
                selected.append(finding)

        if self.technical_interpretation:
            from sitewise.project1.explanation_technical import baseline as technical_baseline
            from sitewise.project1.explanation_technical import (
                ENTREPRENEUR_VERSIONS, entrepreneur_baseline)
            if (self.authorized_prompt_version in ENTREPRENEUR_VERSIONS
                    and packet.get('entrepreneur_interpretation')):
                # The governed fallback for this contract must itself satisfy the
                # contract: the audit baseline echoes ``CODE=COUNT`` lines the
                # entrepreneur validator correctly rejects.
                baseline = entrepreneur_baseline(packet)
                baseline_producer = 'EE01-EXPLANATION-ENTREPRENEUR-VALIDATION-BASELINE'
            else:
                baseline=technical_baseline(packet)
                baseline_producer='EE01-EXPLANATION-TECHNICAL-VALIDATION-BASELINE'
        else:
            baseline, baseline_producer = self._template(packet, selected,registry=registry)
        # Only the deterministic registry renderer may draw on the pinned
        # registry's own vocabulary. The model path stays on the strict guard.
        registry_literals = (registry.literals
                             if baseline_producer == QUESTION_TEMPLATE_PRODUCER else None)
        if packet.get('entrepreneur_interpretation'):
            # Same principle as the registry allowance above, narrowed to the
            # published response labels for this one question: the contract
            # requires those labels, so the quantity word or figure inside one
            # is supplied evidence rather than an invented number.
            from sitewise.project1.explanation_technical import entrepreneur_allowance
            registry_literals = frozenset(set(registry_literals or ())
                                          | set(entrepreneur_allowance(packet)))
        allowed_numbers = _numbers_in(packet)
        own_tokens = self._own_tokens(packet, question)
        if self.technical_interpretation:own_tokens |= set(packet['approved_response_labels'])
        if packet.get('context_aware'):
            own_tokens.add(packet['context_aware']['comparison']['state'])
        if baseline_producer == QUESTION_TEMPLATE_PRODUCER:
            # Registry-rendered prose is authoritative vocabulary. Its response
            # labels are not foreign item codes.
            own_tokens |= narrative_codes(baseline)
        effective = (question['effective_state'] if question
                     else 'VALID_APPROVED')
        if self.technical_interpretation:effective='TECHNICAL_TEST_AUTHORIZED'
        authority_markers = no_authority()

        # The baseline itself is governed even when no provider attempt occurs.
        baseline_findings = validate_authoritative(
            baseline, packet=packet, baseline=baseline,
            effective_state=effective, allowed_claim_ids=permitted,
            allowed_numbers=allowed_numbers, own_tokens=own_tokens,
            registry_literals=registry_literals,
            authority_markers=authority_markers,
            prompt_version=self.execution_service.prompt_version)
        self._fail_on_invalid(baseline_findings)

        execution = self.execution_service.execute(
            packet=packet, baseline=baseline, effective_state=effective,
            allowed_claim_ids=permitted, allowed_numbers=allowed_numbers,
            own_tokens=own_tokens, registry_literals=registry_literals,
            rule_available=(
                question is None or effective != 'VALID_APPROVED'
                or question.get('template_usable_for_substantive_report') is not False),
            execution_authorized=self.execution_authorized and self.dispatch is not None,
            authorized_prompt_version=self.authorized_prompt_version,
            dispatch=self.dispatch, authority_markers=authority_markers)
        if not execution.validation:
            execution.validation = baseline_findings
        output = execution.candidate or baseline
        if self.technical_interpretation and (execution.outcome!=AI_VALIDATED or output.origin!='LLM'):
            raise WorkflowHeld(execution.rejection_code or 'EXPLANATION_TECHNICAL_LLM_RESULT_REQUIRED')
        llm_execution = self._llm_label(execution.outcome)
        producer = (EXTERNAL_PRODUCER if execution.outcome == AI_VALIDATED
                    else baseline_producer)

        # Backward-compatible offline seam. It receives the same authoritative
        # validation as the governed path but has no ledger metadata, so it can
        # never be persisted as an AI result.
        if self.candidate_source is not None and self.dispatch is None:
            try:
                proposed = ExplanationOutput.model_validate(self.candidate_source(packet))
                proposed_findings = validate_authoritative(
                    proposed, packet=packet, baseline=baseline,
                    effective_state=effective, allowed_claim_ids=permitted,
                    allowed_numbers=allowed_numbers, own_tokens=own_tokens,
                    registry_literals=registry_literals,
                    authority_markers=authority_markers)
                self._fail_on_invalid(proposed_findings)
                if proposed.origin == 'LLM':
                    output, llm_execution, producer = proposed, 'RETURNED', EXTERNAL_PRODUCER
                else:
                    llm_execution = 'REJECTED_FELL_BACK'
            except Exception:
                output, llm_execution = baseline, 'REJECTED_FELL_BACK'
                producer = baseline_producer

        record = None
        stored_result_id = None
        # The result's ruleset_version is the snapshot's question_version: that is
        # the measurement identity the authenticated readback binds against.
        # measurement_ruleset_version is the broader instrument version carried in
        # the prompt packet; it is not the per-snapshot ruleset identity.
        stored_ruleset_version = str(packet['measurement_ruleset_id'])
        if self.store is not None:
            if output.origin == 'LLM' and execution.execution_kind != 'AI_ATTEMPTED':
                raise CqRefused('EXPLANATION_LLM_WITHOUT_LEDGER', 503)
            record = result_record(
                result=execution, packet=packet, assessment_id=str(assessment_id),
                campaign_id=str(campaign_id), snapshot_id=str(snapshot_id),
                question_id=(question['question_id'] if question else None),
                ruleset_version=stored_ruleset_version,
                registry_version=registry.registry_version,
                registry_sha256=registry.sha256)
            seed = digest(canonical({'record': record, 'candidate': output.model_dump()}))
            result_id = str(uuid5(NAMESPACE_URL,
                                  f'ee01-explanation-result:{seed}'))
            report_sections = (self.report_sections
                               or tuple(question.get('report_sections', ()))
                               if question else self.report_sections)
            row = build_result(
                record=record, candidate=output,
                registry_version=registry.registry_version,
                registry_sha256=registry.sha256, result_id=result_id,
                owner_user_id=str(actor), report_sections=tuple(report_sections))
            try:
                stored_result_id = self.store.record(row)
            except CqRefused:
                raise
            except WorkflowHeld:
                raise
            except Exception as exc:
                raise CqRefused('EXPLANATION_PERSISTENCE_FAILED', 503) from exc

        ledger = execution.ledger or {}
        return {
            'contract_version': CONTRACT_VERSION,
            'assessment_id': str(assessment_id),
            'campaign_id': str(campaign_id),
            'snapshot_id': str(snapshot_id),
            'question_id': question['question_id'] if question else None,
            'result_id': stored_result_id,
            'source_fingerprint': packet.get('snapshot_hash'),
            'registry_version': registry.registry_version,
            'registry_sha256': registry.sha256,
            'ruleset_version': stored_ruleset_version,
            'validation_status': (record['validation_status'] if record else
                                  'valid' if all(f.passed for f in baseline_findings)
                                  else 'invalid'),
            'validation_failures': [f.as_record() for f in execution.validation
                                    if not f.passed],
            'stale_reason': None,
            'admission_state': readback['status'],
            'admitted': False,
            'execution_kind': execution.execution_kind,
            'outcome': execution.outcome,
            'retry_authorized': execution.retry_authorized,
            'run_id': ledger.get('run_id'),
            'attempt_no': ledger.get('attempt_no'),
            'producer': producer,
            'prompt_version': ledger.get('prompt_version'),
            'authority': 'CANDIDATE_UNVERIFIED',
            'llm_execution': llm_execution,
            'candidate': output.model_dump(),
            'question': question,
            **no_authority(),
        }

    @staticmethod
    def _own_tokens(packet: dict, question: dict | None) -> set[str]:
        tokens = {str(value) for value in (packet.get('reference_universe') or [])}
        tokens |= {str(value) for value in (packet.get('report_admission_references') or [])}
        if question:
            for key in ('question_id', 'instrument_gate', 'evidence_state',
                        'effective_state', 'routing_resolved'):
                if question.get(key):
                    tokens.add(str(question[key]))
        return tokens

    @staticmethod
    def _fail_on_invalid(findings) -> None:
        failed = [finding for finding in findings if not finding.passed]
        if failed:
            raise WorkflowHeld(failed[0].code or 'EXPLANATION_VALIDATION_FAILED')

    @staticmethod
    def _llm_label(outcome: str) -> str:
        if outcome == DETERMINISTIC_ONLY:
            return 'NOT_ATTEMPTED'
        if outcome == AI_VALIDATED:
            return 'RETURNED'
        if outcome == 'AI_REJECTED_FELL_BACK':
            return 'REJECTED_FELL_BACK'
        return outcome

    def _render(self, packet: dict, selected: list[dict], permitted: set[str]):
        """Prefer a validated model candidate; otherwise render the template."""
        if selected and self.candidate_source is not None:
            try:
                proposed = ExplanationOutput.model_validate(self.candidate_source(packet))
                validate_candidate(proposed, packet=packet,
                                   allowed_claim_ids=permitted,
                                   allowed_numbers=_numbers_in(packet))
                if proposed.origin == 'LLM':
                    return proposed, 'RETURNED', EXTERNAL_PRODUCER
            except Exception:
                # Any failure of the optional source (absent, malformed, invented
                # number, unauthorized claim) falls back to the deterministic
                # template. It must never raise and never emit partial prose.
                pass
            output, producer = self._template(packet, selected)
            return output, 'REJECTED_FELL_BACK', producer
        output, producer = self._template(packet, selected)
        return output, 'NOT_ATTEMPTED', producer

    @classmethod
    def _template(cls, packet: dict, selected: list[dict],registry=None) -> tuple[ExplanationOutput, str]:
        """Render the deterministic candidate, and name which template produced it."""
        missing = list(packet['report_admission_references'])
        question = packet.get('question')
        if question:
            rendered = cls._question_template(packet, question, selected, missing,registry=registry)
            if rendered is not None:
                return rendered, QUESTION_TEMPLATE_PRODUCER
        if not selected:
            # Section 8: no authorized claim ⇒ no interpretation, produced locally.
            return insufficient_evidence_output(
                context_id=packet['context_id'],
                snapshot_id=packet['snapshot_id'],
                task_mode=packet['task_mode'],
                missing=missing,
            ), TEMPLATE_PRODUCER
        if len(selected) > MAX_TEMPLATE_FINDINGS:
            # A faithful restatement no longer fits the field limits; refuse
            # rather than truncate the claim set silently.
            raise CqRefused('EXPLANATION_TEMPLATE_SCOPE_EXCEEDED', 503)
        return authorized_finding_output(
            context_id=packet['context_id'],
            snapshot_id=packet['snapshot_id'],
            task_mode=packet['task_mode'],
            findings=selected,
            missing=missing,
        ), TEMPLATE_PRODUCER

    @staticmethod
    def _question_template(packet: dict, question: dict, selected: list[dict],
                           missing: list[str],registry=None) -> ExplanationOutput | None:
        """Registry-backed rendering for a resolved Q01–Q13 item.

        Returns ``None`` only when the item resolved but the registry cannot render
        it, in which case the caller keeps the generic template. A ``VALID_APPROVED``
        state with no authorized finding for the item is not such a case: the
        measurement exists but may not be interpreted, so it holds.
        """
        registry = registry or load_registry()
        entry = registry.question(question['question_id'])
        if entry is None:
            return None
        state = question['effective_state']
        gate = question['instrument_gate']
        counts = question['counts']
        state_refs = [question['question_id'], state]

        if state == 'VALID_APPROVED':
            # Figures come from an authorized finding bound to this item. Without
            # one there is a measurement but no permission to explain it.
            bound = [f for f in selected if f.get('question_id') == entry.question_id]
            if not bound:
                raise CqRefused('EXPLANATION_FINDING_NOT_AUTHORIZED', 503)
            figures = dict(bound[0])
            figures.setdefault('V', counts['v'])
            rendered = render_question(
                registry, entry, gate=None, state=state,
                question_id=entry.question_id, figures=figures,
                missing=state_refs + [str(f['claim_id']) for f in bound])
            return question_evidence_output(
                context_id=packet['context_id'],
                snapshot_id=packet['snapshot_id'],
                task_mode=packet['task_mode'],
                rendered=rendered,
                used_claim_ids=[str(f['claim_id']) for f in bound],
                missing=rendered['missing_evidence_references'],
            )

        rendered = render_question(
            registry, entry, gate=gate, state=state,
            question_id=entry.question_id,
            figures={'count': counts['a'] - counts['v'], 'shown': counts['s'],
                     'V': counts['v']},
            missing=missing + state_refs)
        return question_evidence_output(
            context_id=packet['context_id'],
            snapshot_id=packet['snapshot_id'],
            task_mode=packet['task_mode'],
            rendered=rendered,
            used_claim_ids=[],
            missing=rendered['missing_evidence_references'],
        )
