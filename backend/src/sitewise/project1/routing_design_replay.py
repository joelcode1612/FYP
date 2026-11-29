"""Offline replay of recorded cloud executions through the corrected diagnostics.

Why a replay rather than a re-run
---------------------------------
The budget is exhausted at 50/50 and the directive forbids further calls. The
twelve recorded responses are the only evidence that will ever exist for these
prompts. A replay extracts more from them than the original evaluation did — the
original stopped at the first presentation defect, so five refused candidates had
their routing conditions recorded and never examined.

What a replay must not do
-------------------------
1. **Not fabricate.** A 1.1 candidate has no ``design_title`` field. The replay
   reads it leniently and records the absence; it does not write an empty string
   in and then report the field as present.
2. **Not promote a non-parse.** A truncated or timed-out response is recorded as
   ``NOT_PARSED`` with its original cause. It is not inspected, because there is
   nothing safely parsed to inspect, and it must never enter an accuracy
   denominator.
3. **Not grant admission.** Inspecting a rejected candidate's conditions exposes
   its semantic defects. It does not make the candidate admissible; the original
   refusal stands and is preserved.

The context is rebuilt from ``input_packet`` — the bytes actually sent — not from
today's fixtures. Today's fixtures have moved on (contract 1.2 added fields and a
question), so rebuilding from them would score historical candidates against a
context they never saw.
"""
from __future__ import annotations

from dataclasses import asdict

from sitewise.project1.routing_design_contract import (
    AdditionalObjective, DesignContext, DesignQuestion, FactSpec, inspect_candidate,
    read_candidate, validate_design_candidate,
)

#: Semantic findings that disqualify a rule rather than annotate it.
BLOCKING_SEMANTIC_CODES = frozenset({
    'RD_CHANNEL_SUBSTITUTION',
    'RD_CAUSE_CATEGORY_INADMISSIBLE',
    'RD_FACT_UNCLASSIFIED',
})

#: Records whose validation result means "the provider's output was not safely
#: parsed". These are never inspected and never counted as candidates.
NOT_PARSED_CODES = frozenset({
    'PROVIDER_INCOMPLETE_RESPONSE',
    'PROVIDER_SCHEMA_MISMATCH',
    'E_PROVIDER_TIMEOUT_OUTCOME_UNKNOWN',
    'PROVIDER_INVALID_JSON',
    'PROVIDER_EMPTY_RESPONSE',
})


def context_from_packet(packet: dict) -> DesignContext:
    """Rebuild the context a call was actually sent, from its stored packet.

    Every field is copied. Nothing is defaulted into existence: if the packet
    lacked a field, the rebuilt context lacks it too, and a candidate that
    depended on it will be refused rather than quietly supported.
    """
    facts = {
        f['fact_id']: FactSpec(
            fact_id=f['fact_id'],
            kind=f.get('kind', 'BOOLEAN'),
            question_id=f.get('question_id'),
            domain=tuple(f.get('domain') or ()),
            description=f.get('description', ''),
        )
        for f in (packet.get('facts') or {}).values()
    }
    questions = tuple(
        DesignQuestion(
            question_id=q['question_id'],
            origin=q.get('origin', 'FIXED'),
            response_format=q.get('response_format', ''),
            stem=q.get('stem', ''),
            codes=tuple(q.get('codes') or ()),
            objective_ids=tuple(q.get('objective_ids') or ()),
            gate_token=q.get('gate_token'),
        )
        for q in packet.get('questions') or ()
    )
    objectives = tuple(
        AdditionalObjective(
            objective_id=o['objective_id'],
            objective_text=o.get('objective_text', ''),
            basis=o.get('basis', ''),
            construct=o.get('construct', ''),
        )
        for o in packet.get('additional_objectives') or ()
    )
    governed = frozenset(
        (pair[0], pair[1]) for pair in packet.get('governed_dependencies') or ()
        if isinstance(pair, (list, tuple)) and len(pair) == 2)

    return DesignContext(
        configuration_id=packet.get('configuration_id', ''),
        fixed_objectives=tuple(packet.get('fixed_objectives') or ()),
        additional_objectives=objectives,
        questions=questions,
        facts=facts,
        governed_dependencies=governed,
        constant_facts=frozenset(packet.get('constant_facts') or ()),
        # These two were added in 1.2. A 1.1 packet has neither, and inventing
        # them would change the digest the record is keyed by.
        declaration_keys=frozenset(packet.get('declaration_keys') or ()),
        test_stimulus_ids=frozenset(packet.get('test_stimulus_ids') or ()),
    )


def _classify(candidate_report: dict, decision: str, raw: dict) -> dict:
    """Turn one inspection report into the classifications required.

    ``structurally_valid`` and ``semantically_valid`` are separate axes because
    they fail for different reasons and one does not imply the other. The
    important case is a candidate refused for missing prose whose *rule* is also
    wrong: ``D-A1-TAKEAWAY-TIMEBAND`` gates a takeaway question on general
    purchase frequency, and because the presentation check fired first, that was
    never adjudicated. Running the semantics assessment here surfaces it without
    changing the refusal.
    """
    from sitewise.project1 import routing_design_semantics as SEM

    codes = [d['code'] for d in candidate_report.get('defects') or []]
    read = read_candidate(raw, decision)

    # Presentation defects are the report fields and the citation shape. Anything
    # else the inspector reports is structural: an unknown fact, a value outside
    # its domain, a self-dependency, a duplicate of a governed rule.
    presentation_codes = [c for c in codes if c.startswith('RD_PRESENTATION')]
    structural_codes = [c for c in codes if not c.startswith('RD_PRESENTATION')]

    # The semantics assessment runs on the conditions the candidate actually
    # carried, whether or not it was admitted. This is the diagnostic the
    # directive asks for: expose the semantic defect behind a presentation one.
    target = None
    for effect in read.routing_effects:
        if isinstance(effect, dict) and effect.get('question_id'):
            target = effect['question_id']
            break
    if target is None and read.related_questions:
        target = read.related_questions[0]

    semantic_codes: list[str] = []
    relationship = None
    if target and read.cause_conditions:
        conditions = [
            _Condition(c.get('fact', ''), c.get('operator', ''), tuple(c.get('values') or ()))
            for c in read.cause_conditions if isinstance(c, dict)]
        assessment = SEM.assess_relationship(
            question_id=target, conditions=conditions,
            routing_effect=(read.routing_effects[0].get('effect')
                            if read.routing_effects
                            and isinstance(read.routing_effects[0], dict) else 'NONE'))
        semantic_codes = list(assessment.defects)
        relationship = assessment.as_dict()

    structurally_valid = not presentation_codes and not structural_codes

    # Semantic state is three-valued, because a finding is not always a
    # disqualification. A rule that restates a global prerequisite is redundant,
    # not wrong: it can be reviewed and corrected. A rule that substitutes general
    # purchase frequency for a channel-specific behaviour is wrong. Flattening the
    # two into "invalid" would discard the only genuine proposal in the programme.
    blocking = [c for c in semantic_codes if c in BLOCKING_SEMANTIC_CODES]
    if blocking:
        semantic_state = 'INVALID'
    elif semantic_codes:
        semantic_state = 'UNRESOLVED'
    else:
        semantic_state = 'VALID'

    return {
        'structurally_valid': structurally_valid,
        'semantically_valid': semantic_state == 'VALID',
        'semantic_state': semantic_state,
        'blocking_semantic_codes': blocking,
        'presentation_codes': presentation_codes,
        'structural_codes': structural_codes,
        'semantic_codes': semantic_codes,
        'all_codes': codes,
        'relationship': relationship,
        # A rejected candidate stays rejected. "Eligible for further review" is a
        # narrower question than "admissible": a proposal that is structurally
        # valid and not semantically wrong is worth a reviewer's time; an
        # abstention never is, and neither is a rule built on a wrong construct.
        'eligible_for_further_review': bool(
            decision == 'PROPOSE' and structurally_valid and semantic_state != 'INVALID'),
        'scientific_review': ('REVIEW_REQUIRED' if decision == 'PROPOSE'
                              else 'NOT_APPLICABLE_ABSTENTION'),
    }


class _Condition:
    """Minimal adapter for the semantics interface."""

    __slots__ = ('fact', 'operator', 'values')

    def __init__(self, fact: str, operator: str, values: tuple):
        self.fact, self.operator, self.values = fact, operator, values


def iter_candidates(parsed: dict):
    """Yield ``(kind, raw)`` from either envelope shape.

    1.2 puts proposals and abstentions in two lists. 1.1 put every candidate in
    one ``candidates`` list with an inline ``decision``. Both are read, and the
    kind is inferred for the older shape rather than assumed — a 1.1 abstention
    read as a proposal would be reported as a missing design.
    """
    if not isinstance(parsed, dict):
        return
    if 'proposals' in parsed or 'abstentions' in parsed:
        for kind, key in (('PROPOSE', 'proposals'),
                          ('ABSTAIN_NEEDS_REVIEW', 'abstentions')):
            for raw in parsed.get(key) or []:
                yield kind, raw
        return
    for raw in parsed.get('candidates') or []:
        yield read_candidate(raw).kind, raw


def replay_record(record: dict) -> dict:
    """Re-evaluate one recorded call without touching the record."""
    validation = record.get('validation') or {}
    code = validation.get('code')
    packet = record.get('input_packet') or {}

    out = {
        'call_id': record.get('call_id'),
        'configuration_id': record.get('configuration_id'),
        'contract_version': record.get('contract_version'),
        'prompt_version': record.get('prompt_version'),
        'context_digest': record.get('context_digest'),
        # The originals are copied verbatim, not re-derived.
        'original': {
            'validation_result': validation.get('result'),
            'validation_code': code,
            'structural_validation': record.get('structural_validation'),
            'reference_comparison': record.get('reference_comparison'),
        },
        'replay_version': 'diagnostics/2',
    }

    if code in NOT_PARSED_CODES or record.get('parsed_response') is None:
        out['parse_state'] = 'NOT_PARSED'
        out['not_parsed_cause'] = code or 'NO_PARSED_RESPONSE'
        out['candidates'] = []
        out['note'] = ('not inspected: the provider output was not safely parsed, '
                       'so there is nothing to inspect and this call must not enter '
                       'any accuracy denominator')
        return out

    out['parse_state'] = 'PARSED'
    try:
        context = context_from_packet(packet)
    except Exception as exc:  # noqa: BLE001 - a packet we cannot rebuild is a finding
        out['parse_state'] = 'CONTEXT_UNREBUILDABLE'
        out['note'] = f'{type(exc).__name__}: {exc}'
        out['candidates'] = []
        return out

    parsed = record.get('parsed_response') or {}
    candidates = []
    for kind, raw in iter_candidates(parsed):
        report = inspect_candidate(raw, context, kind)
        read = read_candidate(raw, kind)
        entry = {
            'candidate_id': report.get('candidate_id'),
            'decision': kind,
            'admissible_now': report.get('admissible'),
            'defects': report.get('defects'),
            'semantics': report.get('semantics'),
            **_classify(report, kind, raw),
        }
        # Whether the candidate was admissible under the contract it was
        # returned against — the historical verdict, preserved.
        entry['admissible_at_the_time'] = _was_accepted(
            record, report.get('candidate_id'))
        # A lenient projection for a 1.1 candidate records what it actually
        # carried, including absent prose fields, rather than filling them.
        entry['carried_fields'] = sorted(
            k for k, v in asdict(read).items() if v not in (None, '', [], ()))
        candidates.append(entry)

    out['candidates'] = candidates
    out['counts'] = {
        'proposals': sum(1 for c in candidates if c['decision'] == 'PROPOSE'),
        'abstentions': sum(1 for c in candidates if c['decision'] != 'PROPOSE'),
        'structurally_valid': sum(1 for c in candidates if c['structurally_valid']),
        'semantically_valid': sum(1 for c in candidates if c['semantically_valid']),
    }
    return out


def _was_accepted(record: dict, candidate_id: str | None) -> bool | None:
    for row in record.get('structural_validation') or []:
        if row.get('candidate_id') == candidate_id:
            return row.get('outcome') == 'ACCEPTED'
    return None


__all__ = ['BLOCKING_SEMANTIC_CODES', 'NOT_PARSED_CODES', 'context_from_packet',
           'iter_candidates', 'replay_record']
