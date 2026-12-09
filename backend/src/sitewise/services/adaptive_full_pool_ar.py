"""Reusable application path for adaptive-aware, full-pool Adaptive Routing.

This module is the maintained application AR path. It builds its measurement
plan, governed derived Boolean facts, AR packet and recovery decision from the
current confirmed pool supplied by the application. It contains no assessment
id, question id, experiment key or report path from the verification campaign.

The assessment-specific evidence bridge remains a controlled import bridge only;
it is not used here. Nothing in this module adopts, publishes or changes a
respondent answer. Provider dispatch is opt-in and requires a caller-supplied
authorization receipt.
"""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone

from sitewise.project1.adaptive_aware_ar_experiment import narrow_abstention_reason
from sitewise.project1.adaptive_relationship_evaluation import (
    classify_adaptive_evaluation,
)
from sitewise.project1.automated_measurement_planner import (
    build_automated_plan,
)
from sitewise.project1.contracts import WorkflowHeld, digest
from sitewise.project1.derived_applicability_facts import (
    DerivedBooleanFact, context_spec, governed_record, validate_facts,
)
from sitewise.project1.routing_design_contract import (
    AdditionalObjective, BoundResponseSchema, DesignQuestion, FactSpec,
    validate_design_candidate,
)
from sitewise.project1.routing_design_context import (
    DesignContext, build_confirmed_pool_context,
)
from sitewise.project1.routing_design_prompt import (
    POOL_PROMPT_VERSION, POOL_ROLE, build_prompt as build_base_prompt,
    pool_instruction,
)
from sitewise.project1.targeted_adaptive_recovery import build_recovery_plan

CONTRACT = 'sitewise-application-adaptive-full-pool-ar/1'
POOL_CONTRACT = 'sitewise-confirmed-question-pool/1'
PROMPT_VERSION = 'AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-1'
STRICT_PROMPT_VERSION = 'AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-STRICTDEP-1'
# A pool with no governed applicability fact carries a different instruction, so
# it carries a different registered version. One version string must never cover
# two different prompt bodies.
INDEPENDENT_PROMPT_VERSION = (
    'AR-LT-PROMPT-4-POOL-2-ADAPTIVE-APPLICATION-STRICTDEP-INDEPENDENT-1')
MAX_PROPOSALS = 4

FULL_POOL_AMENDMENT = (
    '\nCOMPLETE-QUESTIONNAIRE ADAPTIVE DESIGN CONTEXT: Evaluate the entire confirmed '
    'pool as one questionnaire. Raw option-code facts are visible for measurement '
    'reading but are NOT executable conditions in this packet. The only executable '
    'conditions are the server-owned derived facts listed in derived_facts and '
    'condition_fact_ids. Use each allowed fact only with IS_TRUE, values [], and '
    'source_ref GOVERNED:<that exact fact id>. Return at most four proposals. Each '
    'proposal must name exactly one conditional follow-up target in routing_effects, '
    'the same question in related_questions, and its primary source in '
    'declared_dependencies. Do not create a fact, gate a different objective, treat '
    'UNRESOLVED as FALSE, route to a terminal, or claim actual exposure. Every '
    'substantive question must be named either by a proposal or by an '
    'INDEPENDENT_QUESTION abstention. Keep abstention_reason at or below 200 characters.'
)

STRICT_DEPENDENCY_AMENDMENT = (
    '\nSTRICT DEPENDENCY RULE: For every proposal, declared_dependencies must be '
    'an array of exactly one confirmed question id: the source_question_id of '
    'the derived fact used in cause_conditions, copied exactly. A proposal with '
    'an empty declared_dependencies array is invalid. If you cannot identify a '
    'source question for a derived fact, do not emit that proposal.'
)

# Applied only when the confirmed pool declares no governed applicability fact.
# A pool of independent measurements is a legitimate scientific result, not a
# contract failure, so the packet still has to be buildable and the only valid
# disposition for every question is a declared independence.
NO_CONDITIONAL_AMENDMENT = (
    '\nNO GOVERNED APPLICABILITY FACT: This confirmed pool declares no '
    'conditional follow-up, so derived_facts and condition_fact_ids are empty. '
    'There is therefore no executable condition in this packet and no proposal '
    'is possible. Return one ABSTAIN_NEEDS_REVIEW entry per substantive '
    'question, each with abstention_code INDEPENDENT_QUESTION and that exact '
    'question id. Do not invent a dependency, do not propose a rule, and do not '
    'treat a negative or non-substantive answer as a screening condition.'
)

_STOPWORDS = frozenset({
    'a', 'all', 'an', 'and', 'any', 'are', 'as', 'at', 'be', 'been', 'by',
    'cannot', 'did', 'do', 'does', 'eligible', 'for', 'from', 'had', 'has',
    'have', 'in', 'include', 'includes', 'including', 'is', 'its', 'of', 'on',
    'only', 'or', 'other', 'primary', 'question', 'reported', 'reporting',
    'respondent', 'respondents', 'said', 'selected', 'selects', 'so', 'than',
    'that', 'the', 'their', 'them', 'these', 'this', 'those', 'to', 'was',
    'were', 'when', 'which', 'who', 'whose', 'with', 'would', 'you', 'your',
})
_GENERIC_CODES = frozenset({
    'NONE', 'NO', 'NOTHING', 'NOT_APPLICABLE', 'NOT_SURE', 'UNSURE',
    'CANNOT_JUDGE', 'CANNOT_JUDGE_', 'DONT_KNOW', 'PREFER_NOT_TO_ANSWER',
    'REFUSED', 'SKIPPED',
})
_TOKEN_RE = re.compile(r'[a-z0-9]+')


def _text(value) -> str:
    return '' if value is None else str(value).strip()


def _tokens(text: str) -> tuple[str, ...]:
    raw = [token for token in _TOKEN_RE.findall(str(text or '').lower())
           if len(token) > 2 and token not in _STOPWORDS]
    out: list[str] = []
    for token in raw:
        if token.endswith('ies') and len(token) > 4:
            token = token[:-3] + 'y'
        elif token.endswith('s') and len(token) > 4 and not token.endswith('ss'):
            token = token[:-1]
        if token not in _STOPWORDS and token not in out:
            out.append(token)
    return tuple(out)


def _matches(target_tokens: set[str], option_tokens: tuple[str, ...]) -> bool:
    if not option_tokens:
        return False
    for token in option_tokens:
        found = any(
            candidate == token
            or (len(token) >= 5 and candidate.startswith(token))
            or (len(candidate) >= 5 and token.startswith(candidate))
            for candidate in target_tokens)
        if not found:
            return False
    return True


def _pool_fingerprint(pool: dict) -> str:
    try:
        return 'POOL:' + digest({
            'contract': pool['contract'],
            'assessment_id': pool['assessment_id'],
            'confirmation_id': pool['confirmation_id'],
            'revision': pool['assessment_revision'],
            'context': pool['context_packet_hash'],
            'questions': [
                {
                    'candidate_id': q.get('candidate_id'),
                    'objective_id': q.get('objective_id'),
                    'question': q.get('v7_question'),
                } for q in pool['questions']],
        })
    except (KeyError, TypeError) as exc:
        raise WorkflowHeld('AR_APPLICATION_POOL_INCOMPLETE') from exc


def _assert_pool(pool: dict) -> dict:
    if not isinstance(pool, dict) or pool.get('contract') != POOL_CONTRACT:
        raise WorkflowHeld('AR_APPLICATION_CONFIRMED_POOL_REQUIRED')
    if not pool.get('questions'):
        raise WorkflowHeld('AR_APPLICATION_CONFIRMED_POOL_EMPTY')
    return pool


def _rules(item: dict) -> dict:
    question = item.get('v7_question') or {}
    rules = question.get('measurement_rules') or {}
    if not isinstance(rules, dict):
        raise WorkflowHeld('AR_APPLICATION_MEASUREMENT_RULES_INVALID')
    plan = item.get('server_owned_plan')
    if isinstance(plan, dict) and plan.get('measurement_role'):
        # Server-owned planning metadata wins over nothing: the canonical v7
        # rule set has no field for a role, so the persisted planner row is the
        # only authority. Never synthesized from the question text.
        rules = {**rules,
                 'planned_measurement_role': plan['measurement_role'],
                 'target_population': rules.get('target_population')
                 or plan.get('target_population'),
                 'planned_construct': rules.get('planned_construct')
                 or plan.get('construct'),
                 'applicability': rules.get('applicability')
                 or plan.get('applicability'),
                 'evidence_tier': rules.get('evidence_tier')
                 or plan.get('evidence_tier'),
                 'planned_approval_ref': plan.get('approval_ref')}
        declared = plan.get('applicability_prerequisites')
        if declared and not rules.get('applicability_prerequisites'):
            # A declared prerequisite is the only way a follow-up becomes
            # applicable-conditional; it is never inferred here.
            rules['applicability_prerequisites'] = list(declared)
    return rules


def _option_codes(item: dict) -> list[str]:
    question = item.get('v7_question') or {}
    codes = [str(option.get('code')) for option in question.get('options', [])
             if isinstance(option, dict) and option.get('code')]
    if not codes:
        codes = [str(option.get('code')) for option in
                 (_rules(item).get('raw_measurement') or {}).get('options', [])
                 if isinstance(option, dict) and option.get('code')]
    if len(set(codes)) != len(codes):
        raise WorkflowHeld('AR_APPLICATION_CODEBOOK_INVALID')
    return codes


def _substantive_codes(item: dict) -> list[str]:
    rules = _rules(item)
    non_substantive = {str(v) for v in rules.get('non_substantive_codes') or []}
    codes = _option_codes(item)
    denominator = [str(v) for v in rules.get('denominator_codes') or []]
    if denominator:
        return [code for code in denominator
                if code in codes and code not in non_substantive]
    return [code for code in codes
            if code not in non_substantive and code.upper() not in _GENERIC_CODES]


def _role(item: dict) -> str:
    rules = _rules(item)
    declared = _text(rules.get('planned_measurement_role'))
    if not declared:
        # The canonical v7 question record carries the role at question level.
        declared = _text((item.get('v7_question') or {}).get('measurement_role'))
    return declared.upper()


def _follow_text(item: dict) -> str:
    """Only the declared target population is eligible as a trigger statement.

    Interpretations and limitations often mention unrelated option labels; using
    them would create false source matches. The target population is the
    server-owned declaration of *who* receives the follow-up.
    """
    return _text(_rules(item).get('target_population')
                 or _rules(item).get('population'))


def build_application_plan(pool: dict) -> dict:
    """Questionnaire-level plan for the whole current confirmed pool."""
    _assert_pool(pool)
    intents: list[dict] = []
    specs: list[dict] = []
    objectives: set[str] = set()
    for item in pool['questions']:
        rules = _rules(item)
        candidate_id = str(item.get('candidate_id') or '')
        objective = _text(item.get('objective_id'))
        if not candidate_id or not objective:
            raise WorkflowHeld('AR_APPLICATION_POOL_QUESTION_UNBOUND')
        objectives.add(objective)
        construct = _text(rules.get('planned_construct') or rules.get('construct'))
        population = _text(rules.get('target_population')
                           or rules.get('population'))
        if not construct or not population:
            raise WorkflowHeld('AR_APPLICATION_PLAN_GOVERNING_EVIDENCE_MISSING')
        row = {
            'intent_id': candidate_id,
            'measurement_id': candidate_id,
            'objective_id': objective,
            'purpose': _text((item.get('v7_question') or {}).get('question_purpose')
                             or rules.get('purpose')),
            'construct': construct,
            'target_population': population,
            'measurement_role': _role(item),
            'evidence_tier': _text(rules.get('evidence_tier')),
            'requested_format': _text(rules.get('requested_format')
                                      or (item.get('v7_question') or {}).get('response_format')),
            'qualification_requirements': list(rules.get('qualification_requirements') or []),
        }
        row = {key: value for key, value in row.items() if value not in (None, '', [])}
        intents.append(row)
        specs.append(dict(row))
    plan = build_automated_plan({
        'plan_id': 'AR-APP-PLAN:' + _pool_fingerprint(pool)[5:17].upper(),
        'approved_objectives': sorted(objectives),
        'measurement_intents': intents,
        'existing_measurement_specifications': specs,
        'source_bound_facts': {},
    })
    return plan.as_dict()


def _explicit_prerequisite(follow: dict, primaries: dict[str, dict]) -> dict | None:
    rules = _rules(follow)
    for source in (rules.get('applicability_prerequisites') or [],
                   rules.get('prerequisites') or []):
        for raw in source:
            if not isinstance(raw, dict):
                continue
            source_id = _text(raw.get('source_question_id') or raw.get('primary_measurement_id')
                              or raw.get('source_measurement_id') or raw.get('follow_of'))
            if source_id in primaries:
                hints = [str(v) for v in (raw.get('trigger_code_hints')
                                          or raw.get('code_hints') or [])]
                true_codes = [str(v) for v in raw.get('true_codes') or []]
                return {'source_id': source_id, 'hints': hints,
                        'true_codes': true_codes,
                        'basis': 'EXPLICIT_APPLICABILITY_PREREQUISITE'}
    source_id = _text(rules.get('follow_of') or rules.get('source_question_id'))
    if source_id in primaries:
        return {'source_id': source_id, 'hints': [], 'true_codes': [],
                'basis': 'EXPLICIT_SOURCE_QUESTION'}
    return None


def _semantic_prerequisite(follow: dict, primaries: dict[str, dict]) -> dict:
    """Resolve a follow-up to one primary using its real accepted option labels.

    Ambiguity is held, not guessed. The match is between the follow-up's governed
    target population text and a primary question's actual substantive option
    codes/labels; no assessment id, experiment key or hand-authored code list is
    used.
    """
    target = set(_tokens(_follow_text(follow)))
    scored: list[dict] = []
    for source_id, primary in primaries.items():
        # A follow-up may never be its own source. The guard used to test for
        # role == 'PRIMARY', but no pool item ever carries that role: the
        # declared vocabulary is INDEPENDENT / CONDITIONAL_FOLLOW_UP, and
        # ``primaries`` above is already built as "everything that is not a
        # follow-up". The condition therefore skipped every candidate it was
        # handed, ``scored`` stayed empty, and any pool containing a genuine
        # conditional follow-up failed with
        # AR_APPLICATION_PREREQUISITE_SOURCE_NOT_FOUND even though the matching
        # primary was present. Measured on fa3f8b7b-92df-45bb-9a38-e58e0764e40b:
        # O05 is a follow-up whose target population names "Dine-in, Takeaway"
        # and O04 is an INDEPENDENT question whose substantive codes are exactly
        # DINE_IN and TAKEAWAY.
        if _role(primary) == 'CONDITIONAL_FOLLOW_UP':
            continue
        question = primary.get('v7_question') or {}
        options = [option for option in question.get('options', [])
                   if isinstance(option, dict)]
        matched: list[str] = []
        score = 0
        for option in options:
            code = _text(option.get('code'))
            if (not code or code not in _substantive_codes(primary)
                    or code.upper() in _GENERIC_CODES):
                continue
            code_tokens = _tokens(code)
            label_tokens = _tokens(option.get('label'))
            if _matches(target, code_tokens) or _matches(target, label_tokens):
                matched.append(code)
                score += len(set(code_tokens + label_tokens)) + 1
        if matched:
            # Breadth of matched *values* outranks the length of any single hit.
            # Scoring by token length alone let a question whose option merely
            # repeats the follow-up's construct phrase beat the question that
            # actually offers the enumerated values. Measured on
            # fa3f8b7b-92df-45bb-9a38-e58e0764e40b: the follow-up reads
            # "Respondents who report any of the declared service format values:
            # Dine-in, Takeaway", O03 offers an option literally named
            # SERVICE_FORMAT, and O04 offers DINE_IN and TAKEAWAY. Token length
            # picked O03, so the derived fact became "answered SERVICE_FORMAT"
            # and the follow-up was AR_EGD_INAPPLICABLE for every respondent who
            # answered Dine-in -- an unsubmittable questionnaire. Counting
            # matched codes first makes the enumeration win, which is what the
            # governed text actually enumerates.
            scored.append({'source_id': source_id, 'hints': [],
                           'true_codes': matched,
                           'score': len(matched) * 1000 + sum(
                               len(set(_tokens(option.get('code'))
                                       + _tokens(option.get('label')))) + 1
                               for option in options
                               if _text(option.get('code')) in matched),
                           'basis': 'TARGET_POPULATION_OPTION_MATCH'})
    if not scored:
        raise WorkflowHeld('AR_APPLICATION_PREREQUISITE_SOURCE_NOT_FOUND')
    scored.sort(key=lambda row: (-row['score'], row['source_id']))
    if len(scored) > 1 and scored[0]['score'] == scored[1]['score']:
        raise WorkflowHeld('AR_APPLICATION_PREREQUISITE_AMBIGUOUS')
    return scored[0]


def derive_application_derived_facts(pool: dict) -> tuple[list[DerivedBooleanFact], list[dict]]:
    """Derive governed Boolean facts for answer-driven follow-ups in this pool."""
    _assert_pool(pool)
    fingerprint = _pool_fingerprint(pool)
    by_id = {str(item.get('candidate_id')): item for item in pool['questions']}
    primaries = {candidate: item for candidate, item in by_id.items()
                 if _role(item) != 'CONDITIONAL_FOLLOW_UP'}
    follow_ups = []
    for candidate, item in by_id.items():
        if _role(item) == 'CONDITIONAL_FOLLOW_UP':
            follow_ups.append((candidate, item))
    facts: list[DerivedBooleanFact] = []
    metadata: list[dict] = []
    for follow_id, follow in follow_ups:
        prerequisite = _explicit_prerequisite(follow, primaries)
        if prerequisite is None:
            prerequisite = _semantic_prerequisite(follow, primaries)
        source_id = prerequisite['source_id']
        source = primaries[source_id]
        resolution = _substantive_codes(source)
        true_codes = [str(code) for code in (prerequisite.get('true_codes') or [])]
        if not true_codes:
            hints = set()
            for hint in prerequisite.get('hints') or []:
                hints |= set(_tokens(hint))
            for code in resolution:
                option = next((option for option in
                               (source.get('v7_question') or {}).get('options', [])
                               if isinstance(option, dict) and option.get('code') == code), {})
                code_tokens = set(_tokens(code)) | set(_tokens(option.get('label')))
                if hints and hints <= code_tokens:
                    true_codes.append(code)
        true_codes = [code for code in dict.fromkeys(true_codes) if code in resolution]
        if not true_codes or set(true_codes) == set(resolution):
            # A condition that holds for every substantive answer is not a
            # condition. The question applies to everyone who answers its source,
            # so it is independent and there is no fact to derive. Raising here
            # blocked the entire Adaptive Design for such a pool, and the earlier
            # alternative -- matching a source whose option merely repeats the
            # construct phrase -- produced a fact that was FALSE for every real
            # respondent, so the follow-up was never shown and the questionnaire
            # could not be submitted (EV_O05 unresolved).
            #
            # The declaration is recorded rather than silently dropped: the owner
            # can see that the plan called this a follow-up and that the pool
            # gives it no discriminating condition.
            metadata.append({'follow_up': follow_id, 'source_id': source_id,
                              'status': 'NO_DISCRIMINATING_CONDITION',
                              'true_codes': true_codes,
                              'resolution_codes': resolution,
                              'treatment': 'INDEPENDENT',
                              'reason': ('The declared target population covers '
                                         'every substantive answer of its source, '
                                         'so the question is not conditional.')})
            continue
        fact_id = 'DERIVED_APPLICATION_' + digest({'pool': fingerprint,
                                                  'follow_up': follow_id})[:12].upper()
        fact = DerivedBooleanFact(
            fact_id=fact_id,
            source_question_id=source_id,
            true_codes=tuple(true_codes),
            resolution_codes=tuple(resolution),
            description=(_text(_rules(follow).get('construct'))
                         or 'Admit this governed follow-up when the primary answer state is TRUE.'),
            approval_ref='APPLICATION_CONFIRMED_POOL/' + fingerprint[5:21],
        )
        facts.append(fact)
        metadata.append({
            'fact_id': fact_id,
            'source_question_id': source_id,
            'follow_up_question_id': follow_id,
            'true_codes': true_codes,
            'resolution_codes': resolution,
            'basis': prerequisite['basis'],
            'governed': governed_record(fact, pool_fingerprint=fingerprint),
        })
    facts = list(validate_facts(facts, [
        {'question_id': item['candidate_id'], 'codes': _option_codes(item)}
        for item in pool['questions']]))
    return facts, metadata


def _attach_fact_blueprints(plan: dict, metadata: list[dict]) -> dict:
    """Bind derived facts into the application plan for targeted recovery."""
    rows = plan.get('plan', {}).get('measurements') or []
    blueprints = plan.get('plan', {}).get('derived_fact_blueprints') or []
    by_intent = {row.get('intent_id'): row for row in rows}
    for item in metadata:
        # A declaration that the pool offers no discriminating condition carries
        # no fact and no blueprint; it stays in the metadata for the owner.
        if 'fact_id' not in item or 'follow_up_question_id' not in item:
            continue
        follow_id = item['follow_up_question_id']
        row = by_intent.get(follow_id)
        blueprint = {
            'fact_id': item['fact_id'],
            'source_measurement_id': item['source_question_id'],
            'follow_up_intent_id': follow_id,
            'relationship': 'ANSWER_DRIVEN_FOLLOW_UP_FROM_PRIMARY_STATE',
            'trigger_selector': 'GOVERNED_DERIVED_BOOLEAN_FACT',
            'trigger_codes': list(item['true_codes']),
            'trigger_exclusion_hints': [],
            'approval_ref': item['governed']['approval_ref'],
            'nonresponse_rule': 'MISSING_REFUSAL_OR_CANNOT_JUDGE_IS_UNRESOLVED',
            'binding': 'AFTER_GENERATION_AGAINST_ACTUAL_OPTION_CODES',
        }
        blueprints.append(blueprint)
        if row is not None:
            row['applicability'] = 'ANSWER_DRIVEN_CONDITIONAL_FOLLOW_UP'
            row['applicability_prerequisites'] = [{
                'primary_measurement_id': item['source_question_id'],
                'relationship': blueprint['relationship'],
                'derived_fact_id': item['fact_id'],
                'nonresponse_rule': blueprint['nonresponse_rule'],
            }]
    plan['plan']['measurements'] = rows
    plan['plan']['derived_fact_blueprints'] = blueprints
    plan['summary']['derived_fact_blueprints'] = len(blueprints)
    return plan


def _compact_ar_context(context: dict) -> dict:
    """Provider-facing projection; validation still uses the canonical context."""
    compact = copy.deepcopy(context)
    rule_keys = (
        'construct', 'response_format', 'planned_measurement_role',
        'target_population', 'population', 'applicability', 'evidence_tier',
        'denominator_codes', 'non_substantive_codes', 'exclusive_codes',
        'authority', 'planned_objective_id', 'planned_construct',
        'planned_approval_ref',
    )
    questions = []
    for question in context.get('questions') or []:
        spec = question.get('measurement_specification') or {}
        rules = spec.get('rules') or {}
        options = [
            {key: option[key] for key in ('code', 'label', 'order') if key in option}
            for option in (spec.get('options') or [])
        ]
        questions.append({
            'question_id': question.get('question_id'),
            'question_version': question.get('question_version'),
            'origin': question.get('origin'),
            'response_format': question.get('response_format'),
            'stem': question.get('stem'),
            'codes': question.get('codes'),
            'objective_ids': question.get('objective_ids'),
            'measurement_specification': {
                'question_purpose': spec.get('question_purpose', ''),
                'obligation': spec.get('obligation', ''),
                'selection_limits': spec.get('selection_limits'),
                'rules': {key: rules[key] for key in rule_keys if key in rules},
                'options': options,
            },
        })
    compact['questions'] = questions
    return compact


def _strict_dependency_schema(schema: dict, question_ids: list[str]) -> dict:
    strict = copy.deepcopy(schema)
    proposal = strict['$defs']['ProposeCandidate']
    dependency = proposal['properties']['declared_dependencies']
    dependency['minItems'] = 1
    dependency['maxItems'] = 1
    dependency['items'] = {'type': 'string', 'enum': sorted(set(question_ids))}
    required = proposal.setdefault('required', [])
    if 'declared_dependencies' not in required:
        required.append('declared_dependencies')
    return strict


class ApplicationFullPoolSchema:
    """The verified routing schema with the application's bounded projection."""

    def __init__(self, context, *, strict_dependencies: bool = True):
        self._bound = BoundResponseSchema(context, executable_pool=True)
        self._strict = bool(strict_dependencies)
        self._context = context

    def model_json_schema(self) -> dict:
        schema = narrow_abstention_reason(self._bound.model_json_schema())
        schema['properties']['proposals']['maxItems'] = MAX_PROPOSALS
        if self._strict:
            schema = _strict_dependency_schema(
                schema, [question.question_id for question in self._context.questions])
        return schema

    def model_validate(self, parsed):
        return self._bound.model_validate(parsed)


def build_application_context(pool: dict) -> tuple[object, list[DerivedBooleanFact]]:
    """Build the canonical DesignContext with governed derived facts attached.

    Both the HTTP application path and the bounded CLI use this one projection,
    so the context accepted/validated on dispatch is the one the packet described.
    """
    _assert_pool(pool)
    facts, _ = derive_application_derived_facts(pool)
    return build_confirmed_pool_context(pool, facts), facts


def application_pool_context(pool: dict):
    """The exact ``DesignContext`` the adaptive packet is built from.

    The packet does not use the context as ``build_application_context`` returns
    it: raw option-code facts are not executable condition inputs, so the fact map
    is replaced by the server-owned derived facts. That replacement changes the
    context digest, and the digest is the identity every dispatched candidate is
    bound to. Building the context in this shape in one place means the dispatch
    side and the disposition side cannot disagree about which context a candidate
    belongs to — they previously did, so every candidate compared as stale.

    Returns ``(context, facts)`` where ``facts`` is the derived fact list.
    """
    facts, _metadata = derive_application_derived_facts(pool)
    context, _ = build_application_context(pool)
    context.facts = {}
    for fact in facts:
        spec = context_spec(fact)
        context.facts[fact.fact_id] = FactSpec(
            fact.fact_id, 'BOOLEAN', fact.source_question_id,
            tuple(spec['domain']), spec['description'])
    return context, facts


def build_application_full_pool_prompt(pool: dict, *,
                                       strict_dependencies: bool = True) -> dict:
    """Build one complete-pool AR packet from current application state."""
    _assert_pool(pool)
    facts, metadata = derive_application_derived_facts(pool)
    plan = _attach_fact_blueprints(build_application_plan(pool), metadata)
    # A confirmed pool whose measurements are all independent is a legitimate
    # scientific outcome, not a contract failure. Refusing here made the whole
    # adaptive path unreachable for such a pool, while the classifier already
    # carries LEGITIMATELY_INDEPENDENT for exactly this result. The packet is
    # still built, with an empty fact set, so validation has nothing to accept
    # and the only admissible disposition is a declared independence.
    no_conditional = not facts
    context, _facts = application_pool_context(pool)
    base = dict(build_base_prompt(context))
    canonical = base['context']
    provider = _compact_ar_context(canonical)
    instruction = pool_instruction(POOL_PROMPT_VERSION) + FULL_POOL_AMENDMENT
    if strict_dependencies:
        instruction += STRICT_DEPENDENCY_AMENDMENT
    if no_conditional:
        instruction += NO_CONDITIONAL_AMENDMENT
    schema = _strict_dependency_schema(
        narrow_abstention_reason(base['response_schema']),
        [question.question_id for question in context.questions]) if strict_dependencies \
        else narrow_abstention_reason(base['response_schema'])
    # With no executable condition a proposal is impossible by construction:
    # cap it at zero rather than trusting the instruction alone.
    schema['properties']['proposals']['maxItems'] = 0 if no_conditional else MAX_PROPOSALS
    if no_conditional:
        version = INDEPENDENT_PROMPT_VERSION
    else:
        version = STRICT_PROMPT_VERSION if strict_dependencies else PROMPT_VERSION
    body = {
        'prompt_version': version,
        'contract_version': base['contract_version'],
        'role': POOL_ROLE,
        'instruction': instruction,
        'context': provider,
        'response_schema': schema,
    }
    body['prompt_sha256'] = digest(body)
    messages = [
        {'role': 'system', 'content': POOL_ROLE},
        {'role': 'user', 'content': instruction + '\n\nCONFIGURATION\n'
         + json.dumps(provider, indent=1, ensure_ascii=False)},
    ]
    return {
        'contract': CONTRACT,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'prompt_version': version,
        'prompt_sha256': body['prompt_sha256'],
        'canonical_context_digest': canonical['context_digest'],
        'provider_context_sha256': digest(provider),
        'prompt_body': body,
        'messages': messages,
        'canonical_context': canonical,
        'provider_context': provider,
        'condition_fact_ids': canonical.get('condition_fact_ids') or [],
        'derived_facts': [fact.as_dict() for fact in facts],
        'derived_fact_metadata': metadata,
        'measurement_plan': plan,
        'pool_fingerprint': _pool_fingerprint(pool),
        'strict_dependencies': bool(strict_dependencies),
        'no_conditional_relationships': no_conditional,
    }


def classifier_view(ar_record: dict) -> dict:
    """Present an AR record in the one shape the classifier reads.

    Two dispatchers can produce the same contract. The application dispatcher
    returns ``outcome`` plus ``parsed.proposals`` already carrying ``validation``;
    the confirmed-pool dispatcher returns ``parsed_response`` plus a separate
    per-candidate ``structural_validation`` list. The classifier speaks the first
    vocabulary only, so the translation belongs here rather than in the
    classifier, which must stay the single place that decides a category.

    Reading a dispatcher record without this translation made a correct pair of
    accepted conditional proposals look like an empty response, and the pool was
    classified MISSING_CONDITIONAL_MEASUREMENT with a targeted-regeneration
    recovery that would have discarded valid routing.
    """
    if not isinstance(ar_record, dict) or ar_record.get('parsed') is not None:
        return ar_record or {}
    parsed_response = ar_record.get('parsed_response')
    validation = ar_record.get('validation') or {}
    if not isinstance(parsed_response, dict):
        # A dispatch that never produced a parsed answer is a failure, not an empty
        # response. Without this, a transport or schema failure was classified as a
        # missing measurement and routed into regeneration of a valid pool.
        if validation.get('result') == 'FAIL':
            return {**ar_record,
                    'outcome': validation.get('code') or 'AR_DISPATCH_FAILED',
                    'reason': ar_record.get('reason') or str(validation.get('detail') or ''),
                    'parsed': {'proposals': [], 'abstentions': []}}
        return ar_record
    verdicts = {row.get('candidate_id'): row
                for row in (ar_record.get('structural_validation') or [])}
    proposals = []
    for raw in parsed_response.get('proposals') or []:
        verdict = verdicts.get(raw.get('candidate_id')) or {}
        proposals.append({**raw,
                          'validation': verdict.get('outcome') or 'UNREVIEWED',
                          'compiler_defects': list(verdict.get('defects') or [])})
    complete = validation.get('result') == 'PARSED'
    return {**ar_record,
            'outcome': 'COMPLETE' if complete else (validation.get('code') or 'INCOMPLETE'),
            'parsed': {'proposals': proposals,
                       'abstentions': list(parsed_response.get('abstentions') or [])}}


def evaluate_application_full_pool_ar(packet: dict, ar_record: dict) -> dict:
    """Classify an application AR record and derive its bounded recovery path."""
    facts = packet.get('derived_facts') or []
    evaluation = classify_adaptive_evaluation(classifier_view(ar_record),
                                              expects_conditional=bool(facts))
    recovery = build_recovery_plan(
        evaluation.as_dict(),
        automated_plan=packet.get('measurement_plan') or {},
        confirmed_pool={'questions': packet.get('canonical_context', {}).get('questions', [])},
    )
    return {'evaluation': evaluation.as_dict(), 'recovery': recovery}


def dispatch_application_full_pool_ar(packet: dict, adapter, *, authorization_receipt: str,
                                       evidence_path, timeout_seconds: int | None = None) -> dict:
    """One genuine provider attempt through the application path.

    This does not retry, adopt, persist or publish. A timeout remains an unknown
    outcome; callers must classify it as an AR provider failure, never success.
    """
    receipt = _text(authorization_receipt)
    if not receipt:
        raise WorkflowHeld('AR_APPLICATION_AUTHORIZATION_RECEIPT_REQUIRED')
    if not getattr(adapter, 'enabled', False):
        raise WorkflowHeld('AR_APPLICATION_PROVIDER_DISABLED')
    if timeout_seconds is not None:
        if not isinstance(timeout_seconds, int) or timeout_seconds < 1:
            raise WorkflowHeld('AR_APPLICATION_TIMEOUT_INVALID')
        adapter.timeout = timeout_seconds
    from pathlib import Path
    evidence = Path(evidence_path)
    evidence.parent.mkdir(parents=True, exist_ok=True)
    adapter.evidence_path = evidence
    # Rebuild the deterministic context from the packet so validation uses
    # exactly the fact and question vocabulary the provider saw.
    canonical = packet['canonical_context']
    context = DesignContext(
        configuration_id=canonical['configuration_id'],
        fixed_objectives=tuple(canonical['fixed_objectives']),
        additional_objectives=tuple(AdditionalObjective(
            row['objective_id'], row['objective_text'], row['basis'], row['construct'])
            for row in canonical.get('additional_objectives') or []),
        questions=tuple(DesignQuestion(
            row['question_id'], row['origin'], row['response_format'], row['stem'],
            tuple(row['codes']), tuple(row.get('objective_ids') or ()),
            row.get('gate_token'), row.get('question_version'),
            row.get('measurement_specification')) for row in canonical['questions']),
        facts={key: FactSpec(value['fact_id'], value['kind'], value['question_id'],
                             tuple(value.get('domain') or ()), value.get('description') or '')
               for key, value in (canonical.get('facts') or {}).items()},
    )
    schema = ApplicationFullPoolSchema(context, strict_dependencies=packet['strict_dependencies'])
    started = datetime.now(timezone.utc)
    record = {
        'contract': CONTRACT,
        'outcome': 'NOT_DISPATCHED',
        'authorization_receipt': receipt,
        'prompt_version': packet['prompt_version'],
        'prompt_sha256': packet['prompt_sha256'],
        'context_digest': packet['canonical_context_digest'],
        'provider_context_sha256': packet['provider_context_sha256'],
        'started_at': started.isoformat(),
        'timeout_seconds': getattr(adapter, 'timeout', None),
    }
    try:
        raw = adapter.complete(packet['messages'], schema)
        parsed = schema.model_validate(raw)
        proposals = []
        for candidate in parsed.proposals:
            payload = candidate.model_dump()
            verdict = 'ACCEPTED'
            try:
                validate_design_candidate(payload, context)
            except Exception as exc:  # noqa: BLE001
                verdict = str(exc)
            proposals.append({
                'candidate_id': payload.get('candidate_id'),
                'related_questions': payload.get('related_questions') or [],
                'declared_dependencies': payload.get('declared_dependencies') or [],
                'cause_conditions': payload.get('cause_conditions') or [],
                'validation': verdict,
            })
        record.update({
            'outcome': 'COMPLETE',
            'parsed': {
                'proposals': proposals,
                'abstentions': [item.model_dump() for item in parsed.abstentions],
            },
            'provider_execution': dict(getattr(adapter, 'last_execution', None) or {}),
        })
    except Exception as exc:  # noqa: BLE001
        record.update({
            'outcome': 'E_APPLICATION_AR_DISPATCH_FAILURE',
            'reason': str(exc),
            'unknown_outcome': 'TIMEOUT' in str(exc).upper()
            or 'UNKNOWN' in str(exc).upper(),
            'provider_execution': dict(getattr(adapter, 'last_execution', None) or {}),
        })
    record['finished_at'] = datetime.now(timezone.utc).isoformat()
    return record


__all__ = [
    'CONTRACT', 'FULL_POOL_AMENDMENT', 'MAX_PROPOSALS', 'POOL_CONTRACT',
    'PROMPT_VERSION', 'STRICT_DEPENDENCY_AMENDMENT', 'STRICT_PROMPT_VERSION',
    'ApplicationFullPoolSchema', 'build_application_context',
    'build_application_full_pool_prompt', 'build_application_plan',
    'derive_application_derived_facts', 'dispatch_application_full_pool_ar',
    'evaluate_application_full_pool_ar',
]
