"""QG Explanation candidate prompt — a separate, versioned specification.

This is the *cloud* half of QG explanation. The deterministic renderer already
produces a grounded explanation from the record; this module specifies what a
model would be asked to do instead, and what it would be allowed to return.

It dispatches nothing. There is no provider client here, and no code path in this
module can reach one. A governed call would additionally require a disclosure
grant for the QG explanation purpose, an authorization bound to this exact prompt
version and fingerprint, and a budget line of its own — none of which exist yet,
which is why the pilot in ``deliverables/qg_explanation_pilot_20261129/`` is
BLOCKED rather than merely unrun.

Why a second prompt rather than extending EE-01's
-------------------------------------------------
EE-01 explains a *measurement snapshot* whose findings are already admitted. This
prompt explains a *proposal* that no respondent has answered. The inputs differ,
the authority differs, and the failure modes differ: an EE-01 explanation can
misstate a finding, while a QG explanation can only misstate a proposal or
smuggle in a fact the entrepreneur never declared. Reusing EE-01's prompt would
invite the second to inherit the first's authority.

The five formats
----------------
``BINARY_CHOICE``, ``MULTIPLE_CHOICE``, ``NUMERIC_RANGE_OPTIONS``,
``ORDERED_SCALE`` and ``SINGLE_CHOICE``. The instruction names the rule for each
one rather than describing "a question", because format suitability is the
judgement most likely to be answered from taste.

What the model may not do
-------------------------
* invent a fact, a number, a price, an offer component or a population;
* approve, admit, pretest, validate or field a candidate;
* rewrite or "fix" the persisted candidate — it recommends, it does not revise;
* replace the deterministic verdict. The requirement findings it is given are the
  authoritative ones; it interprets them and may not overrule them.
"""
from __future__ import annotations

import hashlib

from sitewise.project1.qg_explanation_contract import (
    MEASUREMENT_REQUIREMENTS,
    QGExplanationInput,
    RESPONSE_FORMATS,
)

PROMPT_VERSION = 'QG-EXPLANATION-1-CAND'
REQUEST_SCHEMA_VERSION = 'qg-explanation-request/1'
OUTPUT_SCHEMA_VERSION = 'qg-explanation/1'

#: The stage this prompt would run under. Deliberately **not** one of the stages
#: already registered in the attempt ledger: reusing ``EXPLANATION`` would make a
#: QG explanation attempt indistinguishable from an EE-01 one in the audit trail,
#: which is the same mislabelling the RD preflight refuses in the other direction.
INTENDED_STAGE = 'QG_EXPLANATION'

ROLE = (
    'You are the PROJECT1 Questionnaire Design Explainer. You interpret a proposed '
    'question, its response format and its options, and you say what the record '
    'does and does not support. You are NOT the questionnaire designer, the '
    'scientific approver, the measurement authority or the admission authority.'
)

INSTRUCTION = """\
You are given one proposed questionnaire item and everything the system knows about
it: the item itself, the confirmed business facts it may draw on, the eleven
measurement requirements with their recorded outcomes, and the validator verdicts.
Explain the item. Do not improve it.

WHAT YOU MUST EXPLAIN, in these fields:

1. `intended_construct` — the construct the item intends to measure, in one or two
   sentences. Take it from the recorded construct interpretation or measurement
   description. Do not substitute your own reading of the stem, and do not widen it.

2. `format_adequacy` and `format_rationale` — whether the declared format is the one
   the construct warrants, and why. Use these rules, which are the adopted standard:
   two named alternatives take BINARY_CHOICE; three or more named alternatives take
   SINGLE_CHOICE; a degree with a natural order takes ORDERED_SCALE; a quantity whose
   bands are anchored takes NUMERIC_RANGE_OPTIONS; every applicable item takes
   MULTIPLE_CHOICE. Two points of a scale are a truncated scale, not a choice. A
   genuine degree flattened into unordered categories is INAPPROPRIATE. If the option
   labels carry no signal about the construct, answer UNDETERMINED and say so; do not
   guess.

3. `stem_option_alignment` and `stem_option_rationale` — whether the stem can be
   answered by selecting one of the supplied options. MISALIGNED when the stem asks
   the respondent to describe, explain or tell you about something, when it asks two
   things at once, when it asks for an unanchored magnitude, when it enumerates its
   own option labels, or when it is not interrogative. Otherwise ALIGNED. Use
   UNDETERMINED only when the stem or the options are absent.

4. `requirement_findings` — one entry per measurement requirement you were given,
   carrying that requirement's recorded status and code verbatim. Add a `bearing`
   sentence saying what the requirement means for this item. You may not change a
   status. **UNVERIFIED is not FAIL.** An unverified requirement means the record
   does not establish it; a failed requirement means it is definitively not met.
   Only FAIL is a defect in the question. Never report an unverified requirement as
   a failure, and never describe missing verification evidence as a defect.

5. `supporting_facts` — the confirmed facts the item actually rests on, each with the
   kind of fact it is and where in the item it is used. Only facts that appear in the
   supplied confirmed set. A fact that is true but unused is not support.

6. `unverified_assumptions` — what the record does not establish. Include the
   recorded unresolved assumptions, and say plainly that no pretest, pilot or fielding
   is recorded for a generated candidate.

7. `recommended_action` and `action_rationale` — DRAFT if no defect is recorded,
   REVISE if a defect is, ABSTAIN for a justified abstention. A defect is an
   INAPPROPRIATE format, a MISALIGNED stem, a FAILED requirement, an unsourced number
   or amount, or an abstention that contradicts its own reason. An unverified
   requirement is not a defect and must not by itself change DRAFT to REVISE.

8. `corrections` — the specific correction each defect needs. One sentence each,
   naming the field and what to change. Empty when there is no defect. Never write a
   replacement question: you recommend, you do not revise.

9. `limitations` — what this explanation cannot establish, and the standing limits of
   the item. At minimum: that this is a proposal, not an approved measurement, and
   that nothing here has been answered by a respondent.

FORMAT-SPECIFIC CHECKS, when the declared format is:
- BINARY_CHOICE: exactly two options, and the two must be named alternatives rather
  than two points of a scale.
- MULTIPLE_CHOICE: the selection limits must admit more than one answer, and the
  options must be combinable except where marked exclusive.
- NUMERIC_RANGE_OPTIONS: a non-empty unit, and every option must carry a lower and an
  upper bound with lower <= upper.
- ORDERED_SCALE: the labels must form one ordinal family in a consistent direction.
  State the direction you observe. If the construct could count up or down, say that
  the direction is an owner decision, not a defect.
- SINGLE_CHOICE: three or more named alternatives and no ordinal family among them.

GROUNDING RULES. These are enforced, not stylistic.
- Use only the confirmed facts supplied. Do not invent or introduce a number, a
  currency amount, a price, a package size, a product, a location or a population
  that is not in them.
- When you cite a fact, cite it as it appears in the confirmed set.
- Do not describe the item as approved, validated, pretested, piloted, scientifically
  sound, fit to field or ready to publish. No approval is recorded for a generated
  candidate, so none may be asserted.
- Do not state what customers prefer, want, would buy or are willing to pay. No
  authorized finding supports such a claim, and a limitation that reads as a
  conclusion is worse than no explanation. You MAY say the item cannot establish
  those things; that is the limitation.
- Do not revise the item. You have no ability to change the persisted candidate, and
  a correction is a recommendation for its owner.

OUTPUT DISCIPLINE. Return exactly one JSON object matching the supplied schema and
nothing else. No preamble, no commentary, no markdown fence. Set `origin` to "LLM"
and `authority` to "NONE". Every string field is bounded: keep each rationale under
600 characters and each correction under 300. `requirement_findings` carries exactly
the requirements you were given, no more and no fewer.
"""

#: The pinned identity of the text above. ``is_registered`` compares the computed
#: hash to this value, so editing the instruction without re-pinning fails rather
#: than silently changing what a version label means.
#:
#: Note there are two identities, and they answer different questions:
#:
#: * ``EXPECTED_PROMPT_SHA256`` — sha256 of ``INSTRUCTION`` alone. Answers "is this
#:   the text that was reviewed?".
#: * ``EXPECTED_REGISTRY_FINGERPRINT`` — ``Prompt.fingerprint`` over version, role,
#:   instruction and examples. Answers "is this the prompt the dispatcher would
#:   actually send?".
#:
#: A change to ``ROLE`` moves only the second. Both are pinned so neither can drift
#: unnoticed, and the preflight records both.
EXPECTED_PROMPT_SHA256 = (
    '635e3683982f8ca33e05acd5dc0f056e46afabebaf0fbbc01afeb55ddfff82eb')

EXPECTED_REGISTRY_FINGERPRINT = (
    '978a816b0a936099e35065d3082d7756df7bfed49480f2f8453426a6e65f3628')


def prompt_sha256() -> str:
    """SHA-256 of the instruction text exactly as it would be sent."""
    return hashlib.sha256(INSTRUCTION.encode('utf-8')).hexdigest()


def registry_fingerprint() -> str | None:
    """The fingerprint of the registered entry, or ``None`` if it is absent.

    Imported inside the function because ``prompts`` imports this module at the
    bottom of its own module body; a module-scope import would be circular.
    """
    from sitewise.project1.prompts import PROMPTS
    entry = PROMPTS.get('QG_EXPLANATION')
    return entry.fingerprint if entry is not None else None


def is_registered() -> bool:
    """True only when the text and the registry entry both match their pins.

    Deliberately checks three things rather than one: the text hash, the registry
    fingerprint, and that the registered instruction *is* this instruction. A
    fingerprint match alone would pass if both sides drifted together.
    """
    from sitewise.project1.prompts import PROMPTS
    entry = PROMPTS.get('QG_EXPLANATION')
    if entry is None:
        return False
    return (prompt_sha256() == EXPECTED_PROMPT_SHA256
            and entry.version == PROMPT_VERSION
            and entry.instruction == INSTRUCTION
            and entry.fingerprint == EXPECTED_REGISTRY_FINGERPRINT)


#: Request fields a dispatch may not proceed without. Each is a fact about the
#: item that the model must have to answer the corresponding question honestly.
REQUIRED_REQUEST_FIELDS = (
    'candidate_id', 'assessment_id', 'output_sha256', 'response_format',
    'decision', 'requirement_findings', 'validator_status', 'confirmed_facts',
)

#: Confirmed-fact fields that must be present (possibly empty lists, never absent).
REQUIRED_FACT_FIELDS = (
    'objective_text', 'uncertainty_text', 'source_refs', 'confirmed_numbers',
    'confirmed_currency', 'confirmed_offers',
)


def build_request(input_: QGExplanationInput) -> dict:
    """The minimum-necessary packet. Nothing here is derived or inferred.

    Deliberately excludes the deterministic renderer's output. Supplying a finished
    explanation would turn the model into a paraphraser, and a paraphrase of a
    verified rendering is not an independent explanation — it is the deterministic
    result laundered as model output.
    """
    body = dict(input_.candidate or {})
    fixed = body.get('fixed_measurement') or {}
    options = fixed.get('options') if isinstance(fixed, dict) else None
    if not isinstance(options, list):
        options = [{'code': c, 'label': l, 'order': i}
                   for i, (c, l) in enumerate(
                       zip(body.get('response_codes') or [],
                           body.get('response_options') or []))]
    facts = input_.confirmed_facts
    return {
        'schema_version': REQUEST_SCHEMA_VERSION,
        'candidate_id': input_.candidate_id,
        'assessment_id': input_.assessment_id,
        'output_sha256': input_.output_sha256,
        'response_format': input_.response_format,
        'decision': input_.decision,
        'item': {
            'question': body.get('question') or '',
            'response_options': list(body.get('response_options') or []),
            'response_codes': list(body.get('response_codes') or []),
            'options': [{'order': o.get('order'), 'code': o.get('code'),
                         'label': o.get('label'), 'lower': o.get('lower'),
                         'upper': o.get('upper')} for o in options
                        if isinstance(o, dict)],
            'unit': fixed.get('unit') if isinstance(fixed, dict) else None,
            'min_selections': (fixed.get('min_selections')
                               if isinstance(fixed, dict) else None),
            'max_selections': (fixed.get('max_selections')
                               if isinstance(fixed, dict) else None),
            'construct_interpretation': body.get('construct_interpretation') or '',
            'measurement_description': body.get('measurement_description') or '',
            'reference_period': body.get('reference_period') or '',
            'denominator_specification': body.get('denominator_specification') or '',
            'limitations': body.get('limitations') or '',
            'unresolved_assumptions': list(body.get('unresolved_assumptions') or []),
            'used_confirmed_facts': list(body.get('used_confirmed_facts') or []),
            'abstention_code': body.get('abstention_code'),
            'missing_business_facts': list(body.get('missing_business_facts') or []),
        },
        'confirmed_facts': {
            'objective_text': facts.objective_text,
            'uncertainty_text': facts.uncertainty_text,
            'source_refs': list(facts.source_refs),
            'confirmed_numbers': list(facts.confirmed_numbers),
            'confirmed_currency': list(facts.confirmed_currency),
            'confirmed_offers': [str(o) for o in facts.confirmed_offers],
            'bdj_findings': list(facts.bdj_findings),
        },
        'measurement_identity': {
            'measurement_id': input_.measurement_id,
            'measurement_version': input_.measurement_version,
            'measurement_basis': input_.measurement_basis,
        },
        'requirement_findings': [
            {'requirement_id': f.requirement_id, 'title': f.title,
             'status': f.status, 'code': f.code, 'bearing': f.bearing,
             'source': f.source}
            for f in _findings(input_)
        ],
        'validator_status': {
            'structural': input_.structural_status,
            'semantic': input_.semantic_status,
            'provenance': input_.provenance_status,
        },
        'vocabulary': {
            'formats': list(RESPONSE_FORMATS),
            'requirements': list(MEASUREMENT_REQUIREMENTS),
            'requirement_titles': {f.requirement_id: f.title for f in _findings(input_)},
        },
        'prohibitions': [
            'no invented fact, number, amount, offer component or population',
            'no approval, admission, pretest, validation or fielding claim',
            'no revision of the persisted candidate',
            'no overruling of a recorded requirement status',
            'no preference, demand, willingness-to-pay or viability assertion',
        ],
    }


def _findings(input_: QGExplanationInput):
    """The requirement findings the renderer would produce, without re-deriving them.

    Imported lazily so this module stays importable from ``prompts`` without a
    cycle through the renderer's own imports.
    """
    from sitewise.project1.qg_explanation_renderer import requirement_findings
    return requirement_findings(input_, dict(input_.candidate or {}))


def build_prompt(input_: QGExplanationInput) -> dict:
    """The full dispatch payload: instruction, request and the three identities."""
    from sitewise.project1.contracts import digest
    request = build_request(input_)
    return {
        'prompt_version': PROMPT_VERSION,
        'prompt_sha256': prompt_sha256(),
        'request_schema_version': REQUEST_SCHEMA_VERSION,
        'output_schema_version': OUTPUT_SCHEMA_VERSION,
        'request_sha256': digest(request),
        'role': ROLE,
        'instruction': INSTRUCTION,
        'request': request,
    }


def evidence_report(input_: QGExplanationInput) -> dict:
    """What the packet contains, and what it is missing.

    A dispatch must not proceed on an incomplete packet: the model would answer the
    missing question from priors, and the resulting explanation would look complete
    while resting on nothing. Reported as data so the preflight can refuse with a
    specific code rather than a generic one.
    """
    request = build_request(input_)
    missing = [field for field in REQUIRED_REQUEST_FIELDS
               if request.get(field) in (None, '', [], {})]
    facts = request.get('confirmed_facts') or {}
    missing_facts = [field for field in REQUIRED_FACT_FIELDS if field not in facts]
    item = request.get('item') or {}
    # A drafted item with no question cannot be explained; an abstention has no
    # question by contract and is explained from its reason instead.
    missing_item = []
    if input_.decision == 'DRAFT' and not str(item.get('question') or '').strip():
        missing_item.append('question')
    if input_.decision == 'ABSTAIN_NEEDS_REVIEW':
        if not str(item.get('abstention_code') or '').strip() \
                and not item.get('missing_business_facts'):
            missing_item.append('abstention_reason')
    complete = not missing and not missing_facts and not missing_item
    return {
        'complete': complete,
        'missing_request_fields': missing,
        'missing_fact_fields': missing_facts,
        'missing_item_fields': missing_item,
        'requirement_count': len(request.get('requirement_findings') or []),
        'refusal_code': None if complete else 'QG_EXPLANATION_REQUEST_INCOMPLETE',
    }
