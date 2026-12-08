"""The versioned routing-design prompt, and its identity.

Why the prompt is not in ``prompts.PROMPTS``
--------------------------------------------
``PROMPTS`` is the dispatch registry. A key in it is an authorisation to put a
packet on the provider transport, so adding one is a governance act, not a code
edit: it changes what the runner is allowed to spend an attempt on, and the
explanation registry hash is pinned for the same reason.

This module therefore *builds* the prompt and can prove what it would send,
without making it dispatchable. Registering it is one line in ``prompts.py``
plus an authorization artifact — and both are the owner's decision, not this
module's. A reader can tell the two states apart by ``is_registered()``.

What the prompt asks for, and what it refuses to ask for
--------------------------------------------------------
* It never asks the model for an expected outcome. The reference is computed
  elsewhere; asking for both would let one answer define its own marking.
* It does not offer a "no relationship" escape hatch as a failure. Abstention
  with a reason is a first-class answer, because the directive forbids forcing
  an adaptive relationship where none exists.
* It states the answer domain of every fact. A model that invents
  ``Q04_ANSWER EQ 'NEVER_BUYS'`` is then contradicting supplied information
  rather than making a plausible guess.
"""
from __future__ import annotations

import json

from sitewise.project1.contracts import digest
from sitewise.project1.routing_design_contract import (
    CONTRACT_VERSION, DesignContext, RoutingDesignResponse,
)

PROMPT_VERSION = 'AR-LT-PROMPT-4'

#: Why 3 and not a silent edit of 2
#: --------------------------------
#: Round 1 was dispatched while the version label had already moved to 2 but the
#: text had not, so two different texts ran under one name (defect D-13). The
#: lesson is not "bump more often" — it is that the label and the text must move
#: in the same change, and that the fingerprint, not the label, identifies what
#: was actually sent. This constant and the instruction below are one edit.
#:
#: What changed in the text: the answer is now two arrays (``proposals`` and
#: ``abstentions``) rather than one list of mixed candidates, the report fields
#: are required by the schema rather than by this paragraph, and a citation must
#: be a governed fact id that appears in the packet — a declaration cannot be
#: cited here because none is supplied.

#: The key it would be registered under. Deliberately distinct from every
#: existing stage so a run can never be attributed to BDJ, QG or EXPLANATION.
PROPOSED_PROMPT_KEY = 'ROUTING_DESIGN'

ROLE = (
    'You design adaptive routing rules for a fixed-core customer questionnaire. '
    'You propose; you do not approve, adopt, publish or field anything.'
)

INSTRUCTION = """\
You are given one questionnaire configuration. It always contains six fixed research
objectives (O1-O6) and a fixed core of governed questions. It may also contain
additional objectives and their questions.

Your task is to propose, for each additional question, whether its applicability to a
respondent depends on something the questionnaire already knows, and if so on what.

WHAT YOU MAY PROPOSE
- A cause condition is a test over one fact listed in `facts`. Use only the facts and
  only the values listed there. A value that is not in a fact's domain cannot occur.
- `logical_operator` combines your conditions. Only ALL is supported by this
  evaluation's interpreter: every condition must hold. ANY is not available, so a
  rule that would need one of several conditions cannot be expressed and should be
  declined rather than approximated with ALL.
- A routing effect applies to a question in `questions`. Only ADMIT (the question
  becomes applicable) is supported. WITHHOLD is not available: a proposed rule can
  add a question for the respondents it applies to, and cannot remove one.
- `declared_dependencies` must list exactly the questions whose answers your conditions
  read - no more, no fewer. Deriving it from your conditions is how it is checked.

WHAT YOU MUST NOT DO
- Do not propose a rule whose condition can never vary in this configuration. If a fact
  is listed in `constant_facts`, it cannot change here, so a rule built on it routes
  nothing.
- Do not restate a rule that is already governed. `governed_dependencies` lists the
  question/fact pairs the published questionnaire already enforces; proposing one of
  them again changes no decision.
- Do not bind an objective that is not in `additional_objectives` or O1-O6.
- Do not invent a question, a fact, a value or a declaration key.

ABSTAINING IS A VALID ANSWER
If no additional question has a meaningful dependency, return an entry in `abstentions`
with an `abstention_code` (upper snake case) and an `abstention_reason` that names what
would have to be known for a rule to exist. An abstention has no conditions, no effects
and no report fields: the schema does not let it carry any, because a rule attached to a
reason would be adopted by someone reading only the reason.

Do not invent a dependency to avoid abstaining. A rule that changes nothing is worse than
a stated abstention, because it looks like a finding.

A QUESTION MAY LEGITIMATELY HAVE NO DEPENDENCY
Some questions are asked of everyone screened in. If a question's own construct can be
reported without knowing any other answer, it has no dependency, and saying so is a
correct answer rather than a missing one. In that case do not return a proposal for it;
return an abstention that says the question applies unconditionally, and name the
question in `related_questions`.

WHEN YOU PROPOSE
Put every proposal in `proposals`. Every proposal must carry, non-empty:
`design_title` (short, plain language), `related_objectives`, `related_questions`,
`research_contribution` (what decision the answer would inform), `research_limitation`
(what the answer cannot support), `measurement_implications` (what the denominator
becomes) and `scientific_uncertainties` (what the measurement cannot establish). The
schema marks these as required, so an empty string is a rejected response, not a
cautious one. They are shown to a business owner; the clause table is not.

Every condition needs a `source_ref`, and it must name something in this packet. Write
`GOVERNED:<FACT_ID>`, using the fact id exactly as it appears as a key of `facts` — for
example `GOVERNED:Q04_ANSWER`, never `Q04_ANSWER` on its own and never `Q04 spend
frequency`. No declaration is supplied in this packet, so a `M2-…` citation cannot be
checked and will be refused; cite only the facts listed under `citable_source_refs`.
Uppercase letters, digits, underscore, hyphen and colon only: no spaces, no parentheses,
no explanation, and no more than 64 characters. A sentence in this field is not a
stronger citation, it is a rejected answer.

Return ONE JSON object with a `proposals` array and an `abstentions` array. Put one
proposal in `proposals` for every additional question that has a dependency, so a
configuration with three additional questions may get three proposals. Use `abstentions`
when the configuration as a whole has no dependency to propose, or when a question is
unconditional — at most one abstention, because several different reasons for not
proposing is an answer that has not decided what it is.

Every proposal must name the question it is about in `related_questions` and the
objective it serves in `related_objectives`. Do not return one combined rule that
covers several questions; each question is judged on its own.
"""


def _context_payload(context: DesignContext) -> dict:
    """The facts, questions and constraints, as the model receives them.

    ``schema_version`` and ``source_fingerprint`` are part of the payload, not
    metadata added afterwards. Two reasons, and the second is the important one:
    the disclosure predicate reads them from the packet, and the prompt hash must
    cover everything that is actually sent. A hash computed over a payload that
    later gains two keys would approve one body and dispatch another.

    ``RD_SCHEMA_VERSION`` is imported here rather than at module scope because
    ``prompts`` imports this module to register the prompt, and ``disclosure``
    imports ``provider``. Keeping this module's import cost to ``contracts`` and
    the contract is what lets ``PROMPTS`` register it without pulling the
    transport in at registry-import time.
    """
    from sitewise.project1.disclosure import RD_SCHEMA_VERSION
    return {
        'schema_version': RD_SCHEMA_VERSION,
        'source_fingerprint': context.digest(),
        'configuration_id': context.configuration_id,
        'context_digest': context.digest(),
        'contract_version': CONTRACT_VERSION,
        'fixed_objectives': [
            {'objective_id': oid, 'mandatory': True} for oid in context.fixed_objectives],
        'additional_objectives': [
            {'objective_id': o.objective_id, 'objective_text': o.objective_text,
             'construct': o.construct, 'basis': o.basis}
            for o in context.additional_objectives],
        'questions': [
            {'question_id': q.question_id, 'origin': q.origin,
             'response_format': q.response_format, 'stem': q.stem,
             'codes': list(q.codes), 'objective_ids': list(q.objective_ids),
             **({'question_version':q.question_version,'measurement_specification':q.measurement_specification}
                if q.question_version else {})}
            for q in context.questions],
        'facts': {k: v.as_dict() for k, v in sorted(context.facts.items())},
        'derived_facts': [
            dict(v) for _, v in sorted((context.derived_facts or {}).items())],
        # The exact citations this packet can verify. Listing them removes the
        # guessing that produced ``GOVERNED:Q11`` in round 3: a fact id that
        # looks plausible and names nothing. The backend refuses anything else,
        # so a model that ignores this list loses the candidate for a reason it
        # could have avoided.
        'citable_source_refs': [f'GOVERNED:{k}' for k in sorted(context.facts)],
        'governed_dependencies': [list(p) for p in sorted(context.governed_dependencies)],
        'constant_facts': sorted(context.constant_facts),
    }


HISTORICAL_POOL_PROMPT_VERSION = 'AR-LT-PROMPT-4-POOL-1'
POOL_PROMPT_VERSION = 'AR-LT-PROMPT-4-POOL-2'
POOL_PROMPT_KEY = 'ROUTING_DESIGN_POOL'
POOL_ROLE = 'Propose dependencies for the entire confirmed question pool; never approve, adopt or publish.'


def pool_instruction(prompt_version=POOL_PROMPT_VERSION):
    instruction=INSTRUCTION
    instruction=instruction.replace('fixed-core customer questionnaire','confirmed questionnaire')
    instruction=instruction.replace('It always contains six fixed research\nobjectives (O1-O6) and a fixed core of governed questions. It may also contain\nadditional objectives and their questions.',
        'All questions in this packet are current owner-confirmed items. Research objectives are not measurements: multiple questions may share one objective. Analyze every supplied question, including permanent-objective items.')
    instruction=instruction.replace('additional question','supplied question').replace('or O1-O6.','or fixed_objectives.')
    instruction=instruction.replace('at most one abstention, because several different reasons for not\nproposing is an answer that has not decided what it is.',
        'independent questions may each have an explicit abstention. Every supplied question must be named by a proposal or abstention; never invent a dependency to meet a quota.')
    instruction += ('\nFor an independent question, use abstention_code INDEPENDENT_QUESTION and name exactly that question. '
        'Copy its exact question_id verbatim from context.questions into a related_questions array with exactly one element. '
        'Never append descriptions, answered flags, fact IDs, response codes or context notes to a question_id. Put explanations only in abstention_reason. '
        'Other abstention codes represent unresolved design information and do not authorize unconditional presentation. '
        'For conditional questions, use IS_TRUE on a supplied code-selection fact ending in _C<number>. '
        'Do not use an ANSWERED fact as a substitute for a substantive response dependency. '
        'A conditional dependency is an applicability condition, not evidence that the dependent question was exposed. '
        'Never infer verified segment membership or measurement coverage from question existence.')
    if prompt_version==POOL_PROMPT_VERSION:
        instruction += ('\nEXECUTABLE WHOLE-POOL SUBSET: ALL conditions only, one target and one ADMIT effect per proposal. '
            'Every condition must use operator IS_TRUE, values [], and an exact fact from condition_fact_ids. '
            'Only supplied question-option code facts are executable; ANSWERED flags, generic Boolean facts, '
            'enum comparisons, IS_FALSE, EQ, NE, IN, NOT_IN, ANY and WITHHOLD are unsupported. '
            'Cite exactly GOVERNED:<that option fact>. Do not approximate OR with ALL. '
            'Use INDEPENDENT_QUESTION for genuinely independent items; preserve unresolved abstentions otherwise. '
            'No group exits, evidence-sufficiency rules, utility or new termination authority may be proposed.')
    elif prompt_version!=HISTORICAL_POOL_PROMPT_VERSION:
        raise ValueError('Unsupported whole-pool prompt version')
    return instruction


def build_prompt(context: DesignContext, *, pool_prompt_version=POOL_PROMPT_VERSION) -> dict:
    """The exact request body, with an identity that can be pinned."""
    from sitewise.project1.routing_design_contract import BoundResponseSchema
    payload = _context_payload(context)
    # The bound schema is what the provider is asked to enforce: the same shape
    # as RoutingDesignResponse, with ``fact`` narrowed to this packet's ids.
    schema = BoundResponseSchema(context,executable_pool=pool_prompt_version!=HISTORICAL_POOL_PROMPT_VERSION).model_json_schema()
    dynamic=any(q.origin=='CONFIRMED' for q in context.questions)
    version=pool_prompt_version if dynamic else PROMPT_VERSION
    role=POOL_ROLE if dynamic else ROLE
    instruction=INSTRUCTION
    if dynamic:
        instruction=pool_instruction(pool_prompt_version)
        if pool_prompt_version==POOL_PROMPT_VERSION:
            from sitewise.project1.routing_design_contract import confirmed_code_facts
            allowed=sorted(confirmed_code_facts(context))
            payload['condition_fact_ids']=allowed
            payload['facts']={k:payload['facts'][k] for k in allowed}
            payload['citable_source_refs']=['GOVERNED:'+k for k in allowed]
            payload['constant_facts']=[k for k in payload['constant_facts'] if k in allowed]
    body = {
        'prompt_version': version,
        'contract_version': CONTRACT_VERSION,
        'role': role,
        'instruction': instruction,
        'context': payload,
        # Part of the identity, not metadata: the schema is now per-context
        # (it carries this packet's fact vocabulary), so two calls with the same
        # instruction but different facts are different requests.
        'response_schema': schema,
    }
    return {
        'prompt_version': version,
        'contract_version': CONTRACT_VERSION,
        'prompt_sha256': digest(body),
        'context_digest': payload['context_digest'],
        # The packet itself, returned with the identity that covers it.
        #
        # ``dispatch`` reads ``prompt_body['context']`` for three things: the
        # disclosure predicate, the ``context_digest`` it binds the authorization
        # against, and the ``request_sha256`` of what is actually sent. Returning
        # only the hash left the caller to re-derive the payload with a second
        # call to ``_context_payload`` — two derivations of the thing whose whole
        # guarantee is that the approved bytes and the sent bytes are the same
        # bytes. It is returned here so there is exactly one.
        'context': payload,
        'messages': [
            {'role': 'system', 'content': role},
            {'role': 'user', 'content': instruction + '\n\nCONFIGURATION\n'
             + json.dumps(payload, indent=1, ensure_ascii=False)},
        ],
        'response_schema': schema,
        'registered': is_registered(POOL_PROMPT_KEY if dynamic else PROPOSED_PROMPT_KEY),
    }


def is_registered(key=PROPOSED_PROMPT_KEY) -> bool:
    """Whether the dispatch registry already admits this prompt.

    Always false until an owner registers it. Reported as data so a caller
    cannot mistake "the prompt is written" for "the prompt may be dispatched".
    """
    from sitewise.project1.prompts import PROMPTS
    return key in PROMPTS


def registration_state() -> dict:
    """Everything a reader needs to see why dispatch is or is not possible."""
    from sitewise.project1.prompts import PROMPTS
    return {
        'proposed_key': PROPOSED_PROMPT_KEY,
        'prompt_version': PROMPT_VERSION,
        'registered': is_registered(),
        'registered_keys': sorted(PROMPTS),
        'note': ('A key in PROMPTS is an authorisation to spend an attempt on the '
                 'provider transport. It is not added by a code change; see '
                 'PHASE5_PREFLIGHT.md.'),
    }


__all__ = [
    'INSTRUCTION', 'PROMPT_VERSION', 'PROPOSED_PROMPT_KEY', 'ROLE', 'build_prompt',
    'is_registered', 'registration_state',
]
