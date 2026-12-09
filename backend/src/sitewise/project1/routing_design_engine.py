"""Project a routing decision into the eight execution states, without changing it.

Why a projection and not more keys
----------------------------------
``cq_runtime.route()`` returns a decision object whose shape is fixed: adding a
key changes every recorded trace and every scenario expectation, and the retest's
R-10 determinism oracle compares those decisions byte for byte. More importantly,
a status *inside* the decision would be a second source of truth about whether a
question applies, sitting next to the verdict that actually decides it.

So this module derives. It reads the decision the runtime produced — plus the
manifest, the exposure set and the adopted rules — and says which of eight states
the question is in. Nothing here writes to a decision and nothing here changes a
verdict: :func:`project` is a pure function of its inputs.

The eight states
----------------
=====================================  =========================================
``APPLICABLE``                         the gate showed it, nothing outstanding
``NOT_APPLICABLE``                     the gate withheld it for a definite reason
``REQUIRED_INPUT_UNDECIDED``           an answer the gate needs has not been given
``REQUIRED_STIMULUS_UNAVAILABLE``      the manifest has no such stimulus at all
``REQUIRED_STIMULUS_NOT_DELIVERED``    the stimulus exists but this respondent was
                                       not shown it, or was shown another version
``QUESTION_AUTHORITY_ABSENT``          the release does not authorise the question
``ROUTING_DESIGN_STALE``               an adopted rule exists but no longer
                                       describes this assessment
``COMPLETION_OBLIGATIONS_UNRESOLVED``  shown and required, but not yet answered
=====================================  =========================================

The distinction that matters most
---------------------------------
**Missing input is not a negative answer.** A gate predicate reading
``Q04_ANSWER eq ZERO`` evaluates to ``False`` when Q04 has not been answered — and
``False`` is exactly what it evaluates to when the respondent answered "nothing".
Those are different facts about the respondent, and collapsing them would silently
drop a question for everyone who had not reached Q04 yet.

So before a withheld verdict is reported as ``NOT_APPLICABLE``, this module finds
the facts that made the predicate false and asks why each was false. A fact false
*because the input is missing* produces ``REQUIRED_INPUT_UNDECIDED``; only a fact
false because of a substantive answer produces ``NOT_APPLICABLE``. The same
reasoning covers refusals: a respondent who declined Q04 has not said their spend
was zero, and reading a refusal as ``ZERO`` would be inventing an answer.

Fixed-core authority is never overridden
----------------------------------------
An adopted rule can only *narrow*. The fixed-core gate decides whether a question
may be shown; an adopted rule may withhold it further, never show it where the
fixed core withheld it. That is what "do not overwrite existing fixed-core routing
policies" means in code: the combination is a conjunction, and there is no flag to
make it otherwise.

No provider is reachable from here
----------------------------------
Nothing in this module imports a network client, a provider adapter or a prompt.
Respondent execution is deterministic: the same answers, manifest and rules
produce the same states, and no model is consulted.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import json
from typing import Any

from sitewise.project1.routing_design_comparison import _admits, _holds, _normalise

APPLICABLE = 'APPLICABLE'
NOT_APPLICABLE = 'NOT_APPLICABLE'
REQUIRED_INPUT_UNDECIDED = 'REQUIRED_INPUT_UNDECIDED'
REQUIRED_STIMULUS_UNAVAILABLE = 'REQUIRED_STIMULUS_UNAVAILABLE'
REQUIRED_STIMULUS_NOT_DELIVERED = 'REQUIRED_STIMULUS_NOT_DELIVERED'
QUESTION_AUTHORITY_ABSENT = 'QUESTION_AUTHORITY_ABSENT'
ROUTING_DESIGN_STALE = 'ROUTING_DESIGN_STALE'
COMPLETION_OBLIGATIONS_UNRESOLVED = 'COMPLETION_OBLIGATIONS_UNRESOLVED'

STATES = (APPLICABLE, NOT_APPLICABLE, REQUIRED_INPUT_UNDECIDED,
          REQUIRED_STIMULUS_UNAVAILABLE, REQUIRED_STIMULUS_NOT_DELIVERED,
          QUESTION_AUTHORITY_ABSENT, ROUTING_DESIGN_STALE,
          COMPLETION_OBLIGATIONS_UNRESOLVED)

#: States in which the question is not put to the respondent. ``APPLICABLE`` and
#: ``COMPLETION_OBLIGATIONS_UNRESOLVED`` are shown; the latter is shown *and*
#: still owed an answer. ``ROUTING_DESIGN_STALE`` belongs here: the design that
#: would decide the question no longer describes the assessment, so nothing may be
#: shown on its authority.
NOT_SHOWN_STATES = frozenset({NOT_APPLICABLE, REQUIRED_STIMULUS_UNAVAILABLE,
                              REQUIRED_STIMULUS_NOT_DELIVERED,
                              QUESTION_AUTHORITY_ABSENT, ROUTING_DESIGN_STALE})

#: Fact -> stimulus kind, matching the mapping ``cq_runtime`` uses to build facts.
FACT_TO_STIMULUS = {
    'CONCEPT_READY': 'concept',
    'MENU_READY': 'menu',
    'OCCASION_READY': 'occasion',
    'FEATURE_BANK_READY': 'features',
    'APPROVED_EXACT_OFFER_STIMULUS': 'offer',
}

#: Answer states that carry no information about the underlying quantity.
UNDECIDED_ANSWER_STATES = frozenset({
    'SKIPPED', 'REFUSED', 'INVALID', 'ANSWERED_NON_SUBSTANTIVE',
    'NOT_ANSWERED', 'PENDING',
})

#: Q01 screen values that are undecided rather than a definite exclusion.
UNDECIDED_SCREENS = frozenset({'AREA_UNKNOWN', 'SCREEN_INVALID'})


def _clauses(policy: dict, token: str) -> list[dict]:
    predicate = (policy.get('gate', {}).get('token_predicates', {}).get(token) or {})
    return list(predicate.get('clauses') or [])


def _false_facts(policy: dict, token: str, facts: dict) -> list[str]:
    """The ``lhs`` of each non-const clause that evaluates false in this state.

    These are the only facts that can have caused a withheld verdict, so they are
    the only ones worth explaining. A ``const`` clause is skipped: it is the
    release's own literal, not a fact about the respondent.
    """
    out: list[str] = []
    for clause in _clauses(policy, token):
        op = clause.get('op')
        lhs = clause.get('lhs')
        if op == 'const' or lhs is None or lhs not in facts:
            continue
        value = facts[lhs]
        if op == 'is_true' and value is not True:
            out.append(lhs)
        elif op == 'eq' and value != clause.get('rhs'):
            out.append(lhs)
    return out


def _why_undecided(fact: str, facts: dict) -> str | None:
    """The undecided-input state for a false fact, or ``None`` if it is definite."""
    value = facts.get(fact)
    if fact == 'Q01_SCREEN':
        return REQUIRED_INPUT_UNDECIDED if value in UNDECIDED_SCREENS else None
    if fact == 'Q01_COMPLETED':
        # False here means Q01 has no recorded answer at all.
        return REQUIRED_INPUT_UNDECIDED
    if fact == 'Q04_ANSWER':
        return REQUIRED_INPUT_UNDECIDED if value in UNDECIDED_ANSWER_STATES else None
    if fact == 'Q02_VISIBLE':
        return REQUIRED_INPUT_UNDECIDED if value is False else None
    return None


def _stimulus_state(fact: str, manifest: dict, exposures: dict) -> str | None:
    """Whether a stimulus fact is false because it is absent or undelivered.

    ``None`` when the fact is not a stimulus fact. The distinction is the
    difference between "this questionnaire has no menu" — an authoring decision —
    and "this respondent was not shown the menu" — an execution fact. They call
    for different repairs, so they are different states.
    """
    kind = FACT_TO_STIMULUS.get(fact)
    if kind is None:
        return None
    if kind not in (manifest.get('stimuli') or {}):
        return REQUIRED_STIMULUS_UNAVAILABLE
    return REQUIRED_STIMULUS_NOT_DELIVERED


def _question_item(manifest: dict, question_id: str) -> dict:
    for item in manifest.get('questions') or []:
        if item.get('id') == question_id:
            return item
    return {}


def _explain_withheld(false_facts, facts, manifest, exposures, reason):
    for fact in false_facts:
        stimulus = _stimulus_state(fact, manifest, exposures)
        if stimulus is not None:
            return stimulus, fact
    for fact in false_facts:
        undecided = _why_undecided(fact, facts)
        if undecided is not None:
            return undecided, fact
    return NOT_APPLICABLE, (false_facts[0] if false_facts else reason)


def _stored_conditions(rule) -> tuple:
    """A stored rule's conditions as ``(fact, operator, values)`` triples.

    A rule row keeps its conditions as jsonb, so they arrive as dicts, while the
    evaluator is written against triples and contract objects. Converting here
    means the engine evaluates exactly what the comparison module evaluates, with
    no second interpretation of the stored shape.
    """
    out = []
    for condition in rule.get('conditions') or []:
        if isinstance(condition, dict):
            out.append((condition.get('fact'),
                        condition.get('operator'),
                        tuple(condition.get('values') or ())))
        else:
            out.append(condition)
    return tuple(out)


def _rule_narrows(rule, facts: dict) -> tuple[bool | None, str]:
    """Whether an adopted rule still admits the question in this state.

    ``True`` when there is no rule. ``None`` when the rule's conditions cannot be
    decided from the available facts — not the same as withholding, and reported
    as undecided input so the respondent is asked rather than skipped.
    """
    if rule is None:
        return True, 'NO_ADOPTED_RULE'
    conditions = _normalise(_stored_conditions(rule))
    operator = rule.get('logical_operator') or 'ALL'
    verdict = _admits(conditions, operator, facts)
    if verdict is False:
        # The evaluator is three-valued only about facts that are *absent*. A fact
        # that is present but holds an undecided answer — Q04 refused, Q01 unknown
        # — compares as a definite False, and reading that as "the rule withholds
        # it" would turn a refusal into a substantive answer. The same reasoning
        # that governs the gate governs the adopted rule.
        for fact, op, values in conditions:
            if _why_undecided(fact, facts) is not None and not _holds(fact, op, values, facts):
                return None, 'ADOPTED_RULE_UNDECIDED'
    if verdict is True:
        return True, 'ADOPTED_RULE_ADMITS'
    if verdict is False:
        return False, 'ADOPTED_RULE_WITHHOLDS'
    return None, 'ADOPTED_RULE_UNDECIDED'


def project(decisions, *, manifest: dict, policy: dict, exposures: dict,
            authorized, rules: dict | None = None,
            rule_current: dict | None = None) -> list[dict[str, Any]]:
    """One state per decision. Pure: the decisions are read, never written.

    ``exposures`` is required rather than read from the decision. The decision
    object carries ``facts`` but not the exposure digests, and attaching them
    would change the object the retest hashes — so they are passed alongside.

    ``rules`` maps ``question_id`` to an adopted rule row and ``rule_current``
    maps the same key to whether its binding fingerprint still matches. A rule
    present but not current is ``ROUTING_DESIGN_STALE``: the question is not shown,
    because guessing which rule to apply is exactly what the fingerprint prevents.
    """
    rules = rules or {}
    rule_current = rule_current or {}
    authorized = set(authorized or ())
    out: list[dict[str, Any]] = []

    for decision in decisions:
        question_id = decision['question_id']
        facts = decision.get('facts') or {}
        verdict = decision.get('verdict')
        reason = decision.get('reason')
        item = _question_item(manifest, question_id)
        rule = rules.get(question_id)
        applied = str(rule.get('id')) if rule else None

        # 1. Authority first. A question the release does not authorise is not
        #    shown, and calling it "not applicable" would blame the respondent for
        #    a release defect.
        if reason == 'QUESTION_AUTHORITY_UNVERIFIED' or question_id not in authorized:
            state, detail = QUESTION_AUTHORITY_ABSENT, 'QUESTION_AUTHORITY_UNVERIFIED'

        # 2. A stale adopted rule, checked before the verdict: the verdict was
        #    computed without it, and reporting "applicable" would present a design
        #    the system is not entitled to apply.
        elif rule is not None and not rule_current.get(question_id, False):
            state, detail = ROUTING_DESIGN_STALE, 'RULE_BINDING_MISMATCH'

        elif verdict == 'SHOWN':
            narrowed, why = _rule_narrows(rule, facts)
            if narrowed is False:
                state, detail = NOT_APPLICABLE, why
            elif narrowed is None:
                state, detail = REQUIRED_INPUT_UNDECIDED, why
            elif (item.get('required_for_answer')
                  and decision.get('state') != 'ANSWERED_SUBSTANTIVE'):
                state, detail = (COMPLETION_OBLIGATIONS_UNRESOLVED,
                                 'REQUIRED_QUESTION_UNANSWERED')
            else:
                state, detail = APPLICABLE, 'GATE_SHOWN'

        else:
            # 3. Withheld. "The gate said no" is not an explanation, and three of
            #    the eight states are indistinguishable without one.
            state, detail = _explain_withheld(
                _false_facts(policy, decision.get('gate'), facts),
                facts, manifest, exposures, reason)

        out.append({
            'slot_id': decision['slot_id'],
            'question_id': question_id,
            'state': state,
            'detail': detail,
            'shown': state not in NOT_SHOWN_STATES,
            'fixed_core_verdict': verdict,
            'fixed_core_reason': reason,
            'adopted_rule_id': applied,
            # An answer already recorded is reported as recorded. Nothing here
            # infers a value from the absence of one.
            'answered': decision.get('state') == 'ANSWERED_SUBSTANTIVE',
        })
    return out


def completion(projection) -> dict:
    """Whether the questionnaire's own completion obligations are met.

    Separate from the per-question states because "every question has a state" and
    "the questionnaire is complete" are different claims: a questionnaire can be
    fully decided and still owe a required answer.
    """
    outstanding = [row['question_id'] for row in projection
                   if row['state'] == COMPLETION_OBLIGATIONS_UNRESOLVED]
    blocked = [row['question_id'] for row in projection
               if row['state'] in (REQUIRED_INPUT_UNDECIDED,
                                   REQUIRED_STIMULUS_UNAVAILABLE,
                                   REQUIRED_STIMULUS_NOT_DELIVERED,
                                   QUESTION_AUTHORITY_ABSENT,
                                   ROUTING_DESIGN_STALE)]
    return {
        'complete': not outstanding,
        'unanswered_required': outstanding,
        'blocked': blocked,
    }


# Internal execution foundation, deliberately absent from publication and HTTP
# dispatch. These types are not the future LLM/public contract. A trusted adapter
# must eventually bind persisted approvals, answer events and actor ownership.
TRANSITION_VERSION = 'ar-transition-test/1'


class TransitionRefused(ValueError):
    """Controlled design/execution failure; never a completion outcome."""


@dataclass(frozen=True)
class AnswerCondition:
    question_id: str
    operator: str
    code: str


@dataclass(frozen=True)
class TransitionQuestion:
    question_id: str
    codes: tuple[str, ...]
    required: bool = True
    applicability: tuple[AnswerCondition, ...] = ()
    resolution_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class QuestionTransition:
    source: str
    destination: str
    conditions: tuple[AnswerCondition, ...] = ()


@dataclass(frozen=True)
class TransitionTerminal:
    terminal_id: str
    kind: str
    reason: str
    policy_id: str = ''


@dataclass(frozen=True)
class TransitionDesign:
    configuration_id: str
    revision: int
    start: str
    questions: tuple[TransitionQuestion, ...]
    transitions: tuple[QuestionTransition, ...]
    terminals: tuple[TransitionTerminal, ...]
    version: str = TRANSITION_VERSION


# New fields live on a versioned extension, so asdict()/hashes of historical
# TransitionDesign objects remain byte-for-byte unchanged.
EGD_TRANSITION_VERSION = 'ar-transition-egd/1'
EGD_EXECUTION_MODE = 'EGD_CS_READY_SET/1'

#: Internal governed facts are nodes in the execution DAG, never respondent
#: questions. The prefix makes accidental presentation fail closed.
DERIVED_INTERNAL_PREFIX = 'DERIVED:'
DERIVED_FACT_VERSION = 'AR-DERIVED-BOOLEAN-FACT/1'
DERIVED_TRUE_STATE = 'TRUE'
DERIVED_FALSE_STATE = 'FALSE'
DERIVED_UNRESOLVED_STATE = 'UNRESOLVED'

# CP-01: `scope` on an authority is the authorization class ('PRODUCTION' for a
# release authority, 'INTERNAL_TEST_ONLY' for the test harness). The execution
# scope that a respondent actually ran under is a separate, re-derived fact and
# is reported as `execution_scope`. The execution digest continues to seal the
# authorization class, so every digest issued before this separation is still
# byte-identical and historical receipts remain verifiable.
def transition_digest_input(body, authority):
    """Digest input for one transition execution (authorization class sealed)."""
    return {**body, 'scope': authority.scope}


@dataclass(frozen=True)
class EvidenceRequirement:
    requirement_id: str
    construct: str
    population: str
    mandatory: bool
    applicability: tuple[AnswerCondition, ...] = ()
    unavailable_reason: str = ''
    evidence_role: str = 'RESEARCH'


@dataclass(frozen=True)
class EvidenceMapping:
    question_id: str
    requirement_id: str
    substantive_codes: tuple[str, ...]
    approval_ref: str


@dataclass(frozen=True)
class ReadyQuestionRule:
    question_id: str
    item_obligation: str
    priority: int | None
    stimulus_versions: tuple[tuple[str, str], ...] = ()
    availability: str = 'AVAILABLE'
    unavailable_reason: str = ''


@dataclass(frozen=True)
class ReadySetPolicy:
    version: str
    selection_policy_id: str
    stopping_policy_id: str
    catalogue_id: str
    catalogue_version: str
    catalogue_digest: str
    catalogue_approval_ref: str
    requirements: tuple[EvidenceRequirement, ...]
    mappings: tuple[EvidenceMapping, ...]
    question_rules: tuple[ReadyQuestionRule, ...]
    hard_dependencies: tuple[tuple[str, str], ...]
    priority_mode: str
    equivalence_approval_refs: tuple[tuple[str, str], ...] = ()
    alternative_attempt_policy_refs: tuple[tuple[str, str], ...] = ()
    evidence_completion_policy_id: str = ''
    allow_supplementary_omission: bool = False
    allow_incomplete_submission: bool = False
    group_policy_id: str = ''
    burden_policy_id: str = ''


@dataclass(frozen=True)
class ReadySetTransitionDesign(TransitionDesign):
    execution_mode: str = EGD_EXECUTION_MODE
    ready_set_policy: ReadySetPolicy | None = None
    #: Server-owned governed Boolean facts. Every entry is a versioned record
    #: bound to a source question and the confirmed-pool fingerprint. Entries
    #: are evaluated internally; a fact id can never be a respondent answer.
    derived_facts: tuple[dict, ...] = ()
    version: str = EGD_TRANSITION_VERSION


def internal_fact_ids(design) -> frozenset[str]:
    """The non-respondent node ids of a compiled ready-set design."""
    if not isinstance(design, ReadySetTransitionDesign):
        return frozenset()
    return frozenset(DERIVED_INTERNAL_PREFIX + str(r['fact_id'])
                     for r in design.derived_facts)


def derived_fact_state(record: dict, source_codes) -> str:
    """Three-valued projection of an accepted source answer; no coercion."""
    codes = tuple(dict.fromkeys(str(code) for code in (source_codes or ())))
    resolution = tuple(dict.fromkeys(str(c) for c in record['resolution_codes']))
    true_codes = tuple(dict.fromkeys(str(c) for c in record['true_codes']))
    substantive = [code for code in codes if code in resolution]
    if not substantive:
        return DERIVED_UNRESOLVED_STATE
    if any(code in true_codes for code in substantive):
        return DERIVED_TRUE_STATE
    if all(code in set(resolution) - set(true_codes) for code in substantive):
        return DERIVED_FALSE_STATE
    return DERIVED_UNRESOLVED_STATE


@dataclass(frozen=True)
class RecordedTransitionAnswer:
    question_id: str
    codes: tuple[str, ...]
    event_id: str


@dataclass(frozen=True)
class AuthorizedTerminalPolicy:
    policy_id: str
    kind: str
    conditions: tuple[AnswerCondition, ...]


@dataclass(frozen=True)
class TransitionTestAuthority:
    """Trusted test-harness input, never accepted from an HTTP/LLM payload.

    Not an authentication mechanism. There is deliberately no production scope;
    future integration requires a separately approved server-side authority port.
    """
    design_digest: str
    configuration_id: str
    revision: int
    receipt: str
    policies: tuple[AuthorizedTerminalPolicy, ...] = ()
    scope: str = 'INTERNAL_TEST_ONLY'


@dataclass(frozen=True)
class TransitionReleaseAuthority:
    """Server-created only after normal release and fielding authorization."""
    design_digest: str
    configuration_id: str
    revision: int
    receipt: str
    policies: tuple[AuthorizedTerminalPolicy, ...] = ()
    scope: str = 'PRODUCTION'
    # Admitted execution scope of the underlying grant. `scope` above answers
    # "is this a release authority?"; this answers "what did the respondent
    # actually run under?". CP-01 keeps them distinct so an ISOLATED_TEST grant
    # no longer reports `adaptive_execution.scope=PRODUCTION`.
    execution_scope: str = 'PRODUCTION'


def transition_digest(value) -> str:
    payload = asdict(value) if hasattr(value, '__dataclass_fields__') else value
    # Historical adopted designs predate governed derived facts. An empty new
    # field must not change their digest or invalidate a release.
    if (isinstance(payload, dict) and payload.get('version') == EGD_TRANSITION_VERSION
            and not payload.get('derived_facts')):
        payload = {k: v for k, v in payload.items() if k != 'derived_facts'}
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False,
    ).encode('utf-8')).hexdigest()


def validate_transition_design(design: TransitionDesign) -> None:
    """Validate the bounded internal representation, without I/O or authority."""
    def refuse(code):
        raise TransitionRefused(code)

    if not isinstance(design, TransitionDesign):
        refuse('AR_DESIGN_MALFORMED')
    expected_version=EGD_TRANSITION_VERSION if isinstance(design,ReadySetTransitionDesign) else TRANSITION_VERSION
    if (design.version != expected_version or not isinstance(design.configuration_id, str)
            or not design.configuration_id
            or type(design.revision) is not int or design.revision < 0):
        refuse('AR_DESIGN_VERSION_OR_BINDING_INVALID')
    if (not isinstance(design.questions, tuple) or not design.questions
            or len(design.questions) > 256 or not isinstance(design.transitions, tuple)
            or len(design.transitions) > 2048 or not isinstance(design.terminals, tuple)
            or not design.terminals or len(design.terminals) > 256):
        refuse('AR_DESIGN_MALFORMED')
    if (any(not isinstance(q, TransitionQuestion) for q in design.questions)
            or any(not isinstance(t, TransitionTerminal) for t in design.terminals)
            or any(not isinstance(e, QuestionTransition) for e in design.transitions)):
        refuse('AR_DESIGN_MALFORMED')
    if (any(not isinstance(q.question_id, str) or not q.question_id for q in design.questions)
            or any(not isinstance(t.terminal_id, str) or not t.terminal_id for t in design.terminals)
            or not isinstance(design.start, str)):
        refuse('AR_NODE_INVALID_OR_DUPLICATE')
    questions = {q.question_id: q for q in design.questions}
    terminals = {t.terminal_id: t for t in design.terminals}
    nodes = set(questions) | set(terminals)
    if (len(nodes) != len(design.questions) + len(design.terminals)
            or any(not isinstance(n, str) or not n for n in nodes)
            or design.start not in questions):
        refuse('AR_NODE_INVALID_OR_DUPLICATE')

    def conditions_valid(conditions):
        if not isinstance(conditions, tuple) or len(conditions) > 32:
            refuse('AR_CONDITIONS_MALFORMED')
        for condition in conditions:
            if not isinstance(condition, AnswerCondition):
                refuse('AR_CONDITIONS_MALFORMED')
            if not isinstance(condition.question_id, str) or condition.question_id not in questions:
                refuse('AR_UNKNOWN_QUESTION')
            if not isinstance(condition.operator, str) or condition.operator not in {'EQ', 'CONTAINS'}:
                refuse('AR_UNSUPPORTED_OPERATOR')
            if condition.code not in questions[condition.question_id].codes:
                refuse('AR_INVALID_ANSWER_CODE')

        equalities={}
        for condition in conditions:
            if condition.operator=='EQ':
                prior=equalities.setdefault(condition.question_id,condition.code)
                if prior!=condition.code: refuse('AR_CONTRADICTORY_CONDITIONS')
        for condition in conditions:
            if condition.operator=='CONTAINS' and condition.question_id in equalities and equalities[condition.question_id]!=condition.code:
                refuse('AR_CONTRADICTORY_CONDITIONS')

    for q in design.questions:
        if (not isinstance(q.codes, tuple) or not q.codes or len(q.codes) > 256
                or any(not isinstance(code, str) or not code for code in q.codes)
                or len(set(q.codes)) != len(q.codes) or type(q.required) is not bool):
            refuse('AR_QUESTION_MALFORMED')
        if (not isinstance(q.resolution_codes, tuple)
                or any(code not in q.codes for code in q.resolution_codes)
                or (q.required and not q.resolution_codes)):
            refuse('AR_MEASUREMENT_RESOLUTION_POLICY_REQUIRED')
    # Validate every codebook before conditions may dereference another question.
    # A later malformed node must produce a controlled refusal, not TypeError.
    for q in design.questions:
        conditions_valid(q.applicability)
        if any(c.question_id == q.question_id for c in q.applicability):
            refuse('AR_SELF_APPLICABILITY')
    for t in design.terminals:
        if (not isinstance(t.kind, str)
                or t.kind not in {'SCREEN_OUT', 'EARLY_COMPLETE', 'NORMAL_COMPLETE'}
                or not isinstance(t.reason, str) or not t.reason
                or not isinstance(t.policy_id, str)):
            refuse('AR_TERMINAL_INVALID')
    edges = {q: [] for q in questions}
    for e in design.transitions:
        if (not isinstance(e.source, str) or not isinstance(e.destination, str)
                or e.source not in questions or e.destination not in nodes):
            refuse('AR_UNKNOWN_QUESTION')
        conditions_valid(e.conditions)
        edges[e.source].append(e.destination)
    visiting, visited = set(), set()

    def walk(node):
        if node in visiting:
            refuse('AR_CIRCULAR_GRAPH')
        if node in visited:
            return
        visiting.add(node)
        for destination in edges.get(node, ()):
            walk(destination)
        visiting.remove(node)
        visited.add(node)

    walk(design.start)
    optional_terminals=({t.terminal_id for t in design.terminals if t.kind in {'SCREEN_OUT','EARLY_COMPLETE'}}
        if isinstance(design,ReadySetTransitionDesign) else set())
    if visited|optional_terminals != nodes:
        refuse('AR_UNREACHABLE_NODE')
    if any(not edges[q] for q in questions):
        refuse('AR_NONTERMINATING_QUESTION')
    def descendants(node):
        out=set();pending=list(edges.get(node,()))
        while pending:
            current=pending.pop()
            if current in out: continue
            out.add(current);pending.extend(edges.get(current,()))
        return out
    for q in design.questions:
        if any(c.question_id in descendants(q.question_id) for c in q.applicability):
            refuse('AR_FORWARD_DEPENDENCY')
    for edge in design.transitions:
        if any(c.question_id!=edge.source and c.question_id in descendants(edge.source) for c in edge.conditions):
            refuse('AR_FORWARD_DEPENDENCY')
    # Applicability is also a dependency DAG, not just a transition-edge graph.
    dependencies={q.question_id:{c.question_id for c in q.applicability} for q in design.questions}
    for edge in design.transitions:
        dependencies[edge.source].update(c.question_id for c in edge.conditions if c.question_id!=edge.source)
    visiting.clear();visited.clear()
    transition_edges=edges
    edges=dependencies
    for q in questions: walk(q)
    edges=transition_edges
    if isinstance(design,ReadySetTransitionDesign) and design.ready_set_policy is not None:
        try:_validate_ready_set_policy(design)
        except (TypeError,AttributeError):
            raise TransitionRefused('AR_EGD_POLICY_INCOMPLETE_OR_UNSUPPORTED') from None
        _validate_derived_facts(design)


def _validate_derived_facts(design) -> None:
    """Governed facts are internal, versioned and source-bound, or refused."""
    records = design.derived_facts
    if not isinstance(records, tuple):
        raise TransitionRefused('AR_DERIVED_FACT_RECORD_INVALID')
    if not records:
        return
    questions={q.question_id:q for q in design.questions}
    rules={r.question_id:r for r in design.ready_set_policy.question_rules}
    seen=set()
    for record in records:
        if (not isinstance(record,dict) or any(not isinstance(record.get(k),str) or not record.get(k)
            for k in ('fact_id','source_question_id','approval_ref','definition_digest','pool_fingerprint'))
            or record.get('version')!=DERIVED_FACT_VERSION
            or record.get('authority')!='SERVER_OWNED_DERIVED_FACT'):
            raise TransitionRefused('AR_DERIVED_FACT_RECORD_INVALID')
        fact_id=record['fact_id']
        if fact_id in seen or ':' in fact_id:
            raise TransitionRefused('AR_DERIVED_FACT_ID_INVALID')
        seen.add(fact_id)
        node_id=DERIVED_INTERNAL_PREFIX+fact_id
        node,rule=questions.get(node_id),rules.get(node_id)
        if node is None or rule is None or node.required is not False:
            raise TransitionRefused('AR_DERIVED_FACT_NODE_INVALID')
        if (node.codes!=(DERIVED_TRUE_STATE,DERIVED_FALSE_STATE)
                or node.resolution_codes!=(DERIVED_TRUE_STATE,DERIVED_FALSE_STATE)
                or node.applicability
                or rule.item_obligation!='EVIDENCE_ONLY'):
            raise TransitionRefused('AR_DERIVED_FACT_NODE_INVALID')
        source=questions.get(record['source_question_id'])
        if source is None or source.question_id==node_id:
            raise TransitionRefused('AR_DERIVED_FACT_SOURCE_UNKNOWN')
        true_codes=set(record.get('true_codes') or ())
        resolution=set(record.get('resolution_codes') or ())
        if (not true_codes or not resolution or not true_codes<=resolution
                or true_codes==resolution or not resolution<=set(source.resolution_codes)):
            raise TransitionRefused('AR_DERIVED_FACT_CODEBOOK_INVALID')


def evidence_catalogue_digest(policy: ReadySetPolicy) -> str:
    return transition_digest({'catalogue_id':policy.catalogue_id,'catalogue_version':policy.catalogue_version,
        'requirements':[asdict(r) for r in policy.requirements],
        'mappings':[asdict(m) for m in policy.mappings],
        'equivalence_approval_refs':list(policy.equivalence_approval_refs),
        'alternative_attempt_policy_refs':list(policy.alternative_attempt_policy_refs)})


def ready_set_dependencies(design):
    """Hard edges and evidence/framing sources, never traversal-only wiring."""
    parents={q.question_id:{c.question_id for c in q.applicability} for q in design.questions}
    for source,target in design.ready_set_policy.hard_dependencies:parents[target].add(source)
    requirements={r.requirement_id:r for r in design.ready_set_policy.requirements}
    for mapping in design.ready_set_policy.mappings:
        parents[mapping.question_id].update(c.question_id for c in requirements[mapping.requirement_id].applicability
            if c.question_id!=mapping.question_id)
    return parents


def _validate_ready_set_policy(design):
    """Configuration integrity, not scientific approval of supplied mappings.

    The normal release/adoption port must resolve the catalogue approval; neither
    an LLM response nor an HTTP answer can supply this server-owned policy.
    """
    p=design.ready_set_policy;questions={q.question_id:q for q in design.questions}
    def refuse():raise TransitionRefused('AR_EGD_POLICY_INCOMPLETE_OR_UNSUPPORTED')
    if (design.execution_mode!=EGD_EXECUTION_MODE or not isinstance(p,ReadySetPolicy)
        or p.version!='egd-cs-policy/1' or p.priority_mode not in {'DISABLED','ORDINAL_ASCENDING'}
        or p.group_policy_id or p.burden_policy_id
        or any(type(v) is not bool for v in (p.allow_supplementary_omission,p.allow_incomplete_submission))
        or any(not isinstance(v,str) or not v.strip() for v in
            (p.selection_policy_id,p.stopping_policy_id,p.catalogue_id,p.catalogue_version,p.catalogue_approval_ref))
        or not isinstance(p.requirements,tuple) or not p.requirements
        or not isinstance(p.mappings,tuple) or not isinstance(p.question_rules,tuple)
        or not isinstance(p.hard_dependencies,tuple) or not isinstance(p.equivalence_approval_refs,tuple)
        or not isinstance(p.alternative_attempt_policy_refs,tuple)):
        refuse()
    if (any(not isinstance(r,EvidenceRequirement) for r in p.requirements)
        or any(not isinstance(m,EvidenceMapping) for m in p.mappings)
        or any(not isinstance(r,ReadyQuestionRule) for r in p.question_rules)):refuse()
    reqs={r.requirement_id:r for r in p.requirements};rules={r.question_id:r for r in p.question_rules}
    if len(reqs)!=len(p.requirements) or len(rules)!=len(p.question_rules) or set(rules)!=set(questions):refuse()
    for r in p.requirements:
        if (any(not isinstance(v,str) or not v.strip() for v in (r.requirement_id,r.construct,r.population))
            or type(r.mandatory) is not bool or not isinstance(r.applicability,tuple)
            or not isinstance(r.unavailable_reason,str)
            or r.evidence_role not in {'RESEARCH','RESPONDENT_QUALIFICATION'}):refuse()
        for c in r.applicability:
            if (not isinstance(c,AnswerCondition) or c.question_id not in questions
                or c.operator not in {'EQ','CONTAINS'} or c.code not in questions[c.question_id].codes):refuse()
    pairs=set()
    for m in p.mappings:
        if (m.question_id not in questions or m.requirement_id not in reqs
            or not isinstance(m.approval_ref,str) or not m.approval_ref.strip()
            or not isinstance(m.substantive_codes,tuple) or not m.substantive_codes
            or len(set(m.substantive_codes))!=len(m.substantive_codes)
            or any(c not in questions[m.question_id].resolution_codes for c in m.substantive_codes)
            or (m.question_id,m.requirement_id) in pairs):refuse()
        pairs.add((m.question_id,m.requirement_id))
    if {m.question_id for m in p.mappings}!=set(questions):refuse()
    for r in p.requirements:
        if not any(m.requirement_id==r.requirement_id for m in p.mappings) and not r.unavailable_reason:refuse()
    equivalence={}
    for entry in p.equivalence_approval_refs:
        if (not isinstance(entry,tuple) or len(entry)!=2 or entry[0] not in reqs
            or not isinstance(entry[1],str) or not entry[1].strip() or entry[0] in equivalence):refuse()
        equivalence[entry[0]]=entry[1]
    for r in p.requirements:
        if sum(m.requirement_id==r.requirement_id for m in p.mappings)>1 and r.requirement_id not in equivalence:
            raise TransitionRefused('AR_EGD_EQUIVALENCE_AUTHORITY_REQUIRED')
    for entry in p.alternative_attempt_policy_refs:
        if (not isinstance(entry,tuple) or len(entry)!=2 or entry[0] not in reqs
            or not isinstance(entry[1],str) or not entry[1].strip()):refuse()
    if len(dict(p.alternative_attempt_policy_refs))!=len(p.alternative_attempt_policy_refs):refuse()
    if (sum(t.kind=='NORMAL_COMPLETE' for t in design.terminals)!=1
        or (p.evidence_completion_policy_id and not any(t.kind=='EARLY_COMPLETE'
            and t.policy_id==p.evidence_completion_policy_id for t in design.terminals))):refuse()
    for rule in p.question_rules:
        if (rule.item_obligation not in {'ASK_WHEN_APPLICABLE','EVIDENCE_ONLY'}
            or (questions[rule.question_id].required and rule.item_obligation!='ASK_WHEN_APPLICABLE')
            or (p.priority_mode=='DISABLED' and rule.priority is not None)
            or (p.priority_mode=='ORDINAL_ASCENDING' and (type(rule.priority) is not int or rule.priority<0))
            or rule.availability not in {'AVAILABLE','UNAVAILABLE'}
            or (rule.availability=='UNAVAILABLE' and not rule.unavailable_reason)
            or not isinstance(rule.stimulus_versions,tuple)):refuse()
        if (any(not isinstance(v,tuple) or len(v)!=2 or any(not isinstance(x,str) or not x for x in v)
                for v in rule.stimulus_versions)
            or len({v[0] for v in rule.stimulus_versions})!=len(rule.stimulus_versions)):refuse()
    for edge in p.hard_dependencies:
        if (not isinstance(edge,tuple) or len(edge)!=2 or any(q not in questions for q in edge)
            or edge[0]==edge[1]):refuse()
    if len(set(p.hard_dependencies))!=len(p.hard_dependencies):refuse()
    parents=ready_set_dependencies(design);remaining=set(questions);done=set()
    while remaining:
        ready={q for q in remaining if parents[q]<=done}
        if not ready:raise TransitionRefused('AR_CIRCULAR_DEPENDENCY')
        remaining-=ready;done|=ready
    if p.catalogue_digest!=evidence_catalogue_digest(p):
        raise TransitionRefused('AR_EGD_CATALOGUE_BINDING_INVALID')


def _ready_condition_state(conditions, answers, questions, skipped):
    values=[]
    for condition in conditions:
        answer=answers.get(condition.question_id)
        if answer is None:
            values.append(False if condition.question_id in skipped else None);continue
        if not answer.codes or any(c not in questions[condition.question_id].resolution_codes for c in answer.codes):
            values.append(None);continue
        values.append(answer.codes==(condition.code,) if condition.operator=='EQ' else condition.code in answer.codes)
    return None if None in values else all(values)


def ready_set_answer_context(design,manifest,question_id,latest):
    """Dependency event identity prevents A→B→A resurrection; unrelated events
    deliberately do not participate. This is a new-mode context contract only.
    """
    if question_id in internal_fact_ids(design):
        raise TransitionRefused('AR_INTERNAL_FACT_NOT_A_RESPONDENT_QUESTION')
    dependencies=ready_set_dependencies(design);closure=set();pending=list(dependencies[question_id])
    while pending:
        source=pending.pop()
        if source not in closure:closure.add(source);pending.extend(dependencies[source])
    rule=next(r for r in design.ready_set_policy.question_rules if r.question_id==question_id)
    question=next(q for q in manifest['questions'] if q['id']==question_id)
    return transition_digest({'version':'egd-answer-context/1','manifest':manifest['version'],
        'policy':manifest['policy_version'],'design':transition_digest(design),
        'question_id':question_id,'question_version':question['version'],
        'stimulus_versions':list(rule.stimulus_versions),
        'source_events':[(q,str(latest[q]['id']) if q in latest else None) for q in sorted(closure)]})


def _execute_ready_set(design, *, authority, answers, fingerprint,blocked_questions=()):
    """Versioned ready-set branch of the existing TransitionDesign interpreter."""
    p=design.ready_set_policy;questions={q.question_id:q for q in design.questions}
    internal=internal_fact_ids(design)
    if any(a.question_id in internal for a in answers) or any(q in internal for q in blocked_questions):
        raise TransitionRefused('AR_INTERNAL_FACT_ANSWER_FORBIDDEN')
    recorded={a.question_id:a for a in answers}
    derived_states={};derived_answers=[]
    for record in design.derived_facts:
        fact_id=str(record['fact_id']);node_id=DERIVED_INTERNAL_PREFIX+fact_id
        source=recorded.get(record['source_question_id'])
        state=derived_fact_state(record,source.codes if source else ())
        derived_states[node_id]=state
        if state in (DERIVED_TRUE_STATE,DERIVED_FALSE_STATE):
            event_id=transition_digest({'internal_fact':fact_id,'state':state,
                'definition_digest':record['definition_digest'],'pool_fingerprint':record['pool_fingerprint'],
                'source_event':source.event_id if source else None})
            derived_answers.append(RecordedTransitionAnswer(node_id,(state,),event_id))
    recorded.update({a.question_id:a for a in derived_answers})
    answers=tuple(answers)+tuple(derived_answers)
    rules={r.question_id:r for r in p.question_rules}
    parents=ready_set_dependencies(design);skipped=set();applicability={}
    # Propagate definite inapplicability, never interpreting a missing answer as NO.
    for _ in range(len(questions)+1):
        changed=False
        for qid in sorted(questions):
            state=_ready_condition_state(questions[qid].applicability,recorded,questions,skipped)
            applicability[qid]=state
            if state is False and qid not in skipped:skipped.add(qid);changed=True
        if not changed:break
    for qid in recorded:
        if (rules[qid].availability!='AVAILABLE' or applicability[qid] is not True
            or not parents[qid]<=set(recorded)|skipped):
            raise TransitionRefused('AR_ANSWER_CONTEXT_UNVERIFIED')
    # A gate no further answer can resolve: the derived fact is UNRESOLVED and the
    # answer that would have settled it has already been given. Defined before the
    # requirement loop because a requirement gated on such a fact is withheld too.
    node_source={DERIVED_INTERNAL_PREFIX+str(r['fact_id']):str(r['source_question_id'])
        for r in design.derived_facts}
    def _permanently_unresolved(dependency):
        return (dependency in internal and derived_states.get(dependency)==DERIVED_UNRESOLVED_STATE
            and node_source.get(dependency) in recorded)
    def _permanently_unresolved_gate(conditions):
        gates={c.question_id for c in conditions
            if c.question_id not in recorded and c.question_id not in skipped}
        return bool(gates) and all(_permanently_unresolved(g) for g in gates)
    evidence=[];unresolved=set();mandatory=set()
    for requirement in sorted(p.requirements,key=lambda r:r.requirement_id):
        applicable=_ready_condition_state(requirement.applicability,recorded,questions,skipped)
        proof=[]
        if applicable is True:
            for mapping in p.mappings:
                a=recorded.get(mapping.question_id)
                if (mapping.requirement_id==requirement.requirement_id and a and a.codes
                    and all(c in mapping.substantive_codes for c in a.codes)):
                    proof.append({'question_id':a.question_id,'event_id':a.event_id,'mapping_approval_ref':mapping.approval_ref})
        # A requirement whose applicability the respondent permanently withheld is
        # not an unmet obligation: it is not known to apply. Counting it as
        # mandatory-unresolved made declining to judge an unfillable demand.
        withheld_gate=applicable is None and _permanently_unresolved_gate(requirement.applicability)
        state=('INAPPLICABLE' if applicable is False else 'RESOLVED' if proof else
            'APPLICABILITY_WITHHELD' if withheld_gate else
            'APPLICABILITY_UNRESOLVED' if applicable is None else
            'UNAVAILABLE' if requirement.unavailable_reason else 'UNRESOLVED')
        if state not in {'INAPPLICABLE','RESOLVED','APPLICABILITY_WITHHELD'}:
            unresolved.add(requirement.requirement_id)
            if requirement.mandatory:mandatory.add(requirement.requirement_id)
        evidence.append({'requirement_id':requirement.requirement_id,'state':state,'mandatory':requirement.mandatory,
            'proof':sorted(proof,key=lambda v:v['question_id']),'reason':requirement.unavailable_reason or None})
    necessary=set();mandatory_targets=set()
    for qid in questions:
        mapped={m.requirement_id for m in p.mappings if m.question_id==qid}
        if mapped&mandatory:mandatory_targets.add(qid)
        if rules[qid].item_obligation=='ASK_WHEN_APPLICABLE' or mapped&unresolved:necessary.add(qid)
    # Necessary prerequisite questions inherit the mandatory tier, never a score.
    mandatory_paths=set(mandatory_targets)
    pending=list(mandatory_targets)
    while pending:
        for source in parents[pending.pop()]:
            if source not in mandatory_paths:mandatory_paths.add(source);pending.append(source)
    necessary|=mandatory_paths
    pending=list(necessary)
    while pending:
        for source in parents[pending.pop()]:
            if source not in necessary:necessary.add(source);pending.append(source)
    # Withheld applicability is permanent, and must not be an obligation.
    #
    # A conditional follow-up is gated on a derived fact whose only source is one
    # partition question. When that source has already been answered with a
    # non-substantive code (CANNOT_JUDGE, PREFER_NOT_TO_ANSWER, NEITHER), the
    # derived fact is UNRESOLVED and no future answer can change it: the
    # respondent declined to state the fact, and the engine is forbidden to
    # manufacture it. Counting such a follow-up as an outstanding
    # ASK_WHEN_APPLICABLE item made completion unreachable -- the run reached
    # EVIDENCE_INSUFFICIENT with can_submit=false and no actionable question
    # left, so declining to judge was a dead end rather than an outcome.
    #
    # The applicability stays unresolved and is reported as withheld, with the
    # deciding code, rather than being coerced to inapplicable. Uncertainty
    # (CANNOT_JUDGE) and refusal (PREFER_NOT_TO_ANSWER) therefore remain distinct
    # from a definite "does not apply", and neither is turned into evidence.
    withheld={}
    for qid in sorted(questions):
        if (rules[qid].item_obligation!='ASK_WHEN_APPLICABLE' or qid in recorded or qid in skipped
            or (applicability[qid] is not None and parents[qid]<=set(recorded)|skipped)):
            continue
        gates={p for p in parents[qid] if p not in recorded and p not in skipped}
        gates|={c.question_id for c in questions[qid].applicability
            if c.question_id not in recorded and c.question_id not in skipped}
        if not gates or not all(_permanently_unresolved(g) for g in gates):
            continue
        sources=sorted({node_source[g] for g in gates})
        withheld[qid]={'source_question_ids':sources,
            'deciding_codes':{s:list(recorded[s].codes) for s in sources}}
    eligibility={};ready=[]
    for qid in sorted(questions):
        mapped={m.requirement_id for m in p.mappings if m.question_id==qid}&unresolved
        refusal_alternatives={m.requirement_id for m in p.mappings if m.requirement_id in mapped
            and m.question_id!=qid and m.question_id in recorded and (not recorded[m.question_id].codes
                or any(c not in m.substantive_codes for c in recorded[m.question_id].codes))}
        if derived_states.get(qid)==DERIVED_UNRESOLVED_STATE:state='APPLICABILITY_UNRESOLVED'
        elif qid in recorded:state='ATTEMPT_RESOLVED'
        elif qid in skipped:state='INAPPLICABLE'
        elif qid in withheld:state='APPLICABILITY_UNRESOLVED'
        elif rules[qid].availability=='UNAVAILABLE':state='UNAVAILABLE'
        elif qid in blocked_questions:state='TEMPORARILY_BLOCKED'
        elif applicability[qid] is None or not parents[qid]<=set(recorded)|skipped:state='TEMPORARILY_BLOCKED'
        elif (rules[qid].item_obligation=='EVIDENCE_ONLY' and refusal_alternatives
            and not refusal_alternatives<=set(dict(p.alternative_attempt_policy_refs))):state='ALTERNATIVE_ATTEMPT_NOT_AUTHORIZED'
        elif qid not in necessary:state='EVIDENCE_ALREADY_RESOLVED'
        else:state='ELIGIBLE';ready.append(qid)
        eligibility[qid]=state
    def ranking(qid):
        return (0 if qid in mandatory_paths else 1,)+((rules[qid].priority,) if p.priority_mode=='ORDINAL_ASCENDING' else ())+ (qid,)
    ready.sort(key=ranking)
    trace=[{'question_id':q,'state':'SKIP_NOT_APPLICABLE' if state=='INAPPLICABLE' else state,
        **({'event_id':recorded[q].event_id} if q in recorded else {}),
        **({'reason':rules[q].unavailable_reason} if state=='UNAVAILABLE' else {})}
        for q,state in eligibility.items()]
    def result(status,next_id=None,reason=None,policy_id=None):
        if next_id in internal:
            raise TransitionRefused('AR_INTERNAL_FACT_EXPOSED')
        body={'version':design.version,'execution_mode':design.execution_mode,'design_digest':fingerprint,
            'configuration_id':design.configuration_id,'revision':design.revision,
            'authority_receipt':authority.receipt,'scope':getattr(authority,'execution_scope',authority.scope),
            'answer_digest':transition_digest([asdict(a) for a in sorted(answers,key=lambda a:a.question_id)]),
            'status':status,'next_question_id':next_id,'reason':reason,'policy_id':policy_id,
            'can_submit':status in {'NORMAL_COMPLETE','EARLY_COMPLETE','SCREEN_OUT'} or
                (status=='EVIDENCE_INSUFFICIENT' and p.allow_incomplete_submission),
            'ready_set':ready,'ranking':[{'question_id':q,'rank':list(ranking(q))} for q in ready],
            'eligibility':eligibility,'evidence':evidence,'unresolved_mandatory':sorted(mandatory),
            'derived_fact_states':dict(sorted(derived_states.items())),
            'catalogue_digest':p.catalogue_digest,'selection_policy_id':p.selection_policy_id,
            'stopping_policy_id':p.stopping_policy_id,'trace':trace}
        # Only present when a respondent actually withheld applicability, so the
        # execution digest of every ordinary completion is unchanged.
        if withheld:
            body['unresolved_applicability']=[{'question_id':q,**withheld[q]} for q in sorted(withheld)]
        return {**body,'execution_digest':transition_digest(transition_digest_input(body,authority))}
    permitted={t.policy_id:t for t in design.terminals if t.policy_id}
    for policy in authority.policies:
        if policy.kind=='SCREEN_OUT' and policy.policy_id in permitted and permitted[policy.policy_id].kind=='SCREEN_OUT':
            if _ready_condition_state(policy.conditions,recorded,questions,skipped) is True:
                return result('SCREEN_OUT',reason='INDEPENDENT_QUALIFICATION_POLICY',policy_id=policy.policy_id)
    outstanding_items={q for q in questions if rules[q].item_obligation=='ASK_WHEN_APPLICABLE'
        and q not in recorded and q not in skipped and q not in withheld}
    if not mandatory and not outstanding_items and p.allow_supplementary_omission and p.evidence_completion_policy_id:
        authorized=next((a for a in authority.policies if a.kind=='EARLY_COMPLETE'
            and a.policy_id==p.evidence_completion_policy_id and a.policy_id in permitted),None)
        if authorized and _ready_condition_state(authorized.conditions,recorded,questions,skipped) is True:
            return result('EARLY_COMPLETE',reason='ADOPTED_EVIDENCE_SUFFICIENCY',policy_id=authorized.policy_id)
    if ready:return result('AWAITING_ANSWER',ready[0],reason='GOVERNED_READY_SET')
    blocked={q for q,s in eligibility.items() if s=='TEMPORARILY_BLOCKED'}
    # Unanswered sources can still be supplied. A refused source cannot be
    # manufactured or coerced into substantive evidence.
    # A blocked descendant cannot turn a definitely unavailable ancestor into a
    # recoverable blocker. Only the trusted runtime can identify a temporary
    # external gate (e.g. stimulus not yet presented).
    recoverable=any(q in necessary and q not in recorded and q not in skipped
        and rules[q].availability=='AVAILABLE' for q in blocked_questions)
    if recoverable:return result('HOLD_BLOCKED',reason='UNRESOLVED_HARD_PREREQUISITE')
    # An internal governed fact is never an outstanding respondent question: it is
    # computed from an answer the respondent already gave. Leaving it in this set
    # made an UNRESOLVED derived fact an unfillable obligation in its own right.
    unfinished={q for q in necessary if q not in recorded and q not in skipped
        and q not in withheld and q not in internal}
    if mandatory or outstanding_items or unfinished:
        return result('EVIDENCE_INSUFFICIENT',reason='NO_ACTIONABLE_QUESTION_FOR_OUTSTANDING_OBLIGATIONS')
    if blocked:return result('HOLD_BLOCKED',reason='UNRESOLVED_APPLICABILITY')
    if withheld:
        # Complete for everything the respondent could answer. The withheld
        # applicability is carried in `unresolved_applicability`, so the
        # completion is not reported as if the whole scope had been measured.
        return result('NORMAL_COMPLETE',
            reason='DECLARED_COLLECTION_SCOPE_COMPLETE_WITH_WITHHELD_APPLICABILITY')
    return result('NORMAL_COMPLETE',reason='DECLARED_COLLECTION_SCOPE_COMPLETE')


def _transition_conditions(conditions, answers,not_applicable=frozenset()):
    """Conjunction with unresolved dominance: never guess a missing prerequisite."""
    values = []
    for condition in conditions:
        answer = answers.get(condition.question_id)
        if answer is None:
            if condition.question_id in not_applicable:
                # A withheld prerequisite cannot supply the requested response.
                # This is an explicit routing state, not an invented NO answer.
                values.append(False)
                continue
            raise TransitionRefused('AR_PREREQUISITE_UNRESOLVED')
        values.append(answer.codes == (condition.code,) if condition.operator == 'EQ'
                      else condition.code in answer.codes)
    return all(values)


def execute_test_transitions(design: TransitionDesign, *, authority: TransitionTestAuthority,
                             configuration_id: str, revision: int,
                             answers: tuple[RecordedTransitionAnswer, ...] = (),blocked_questions=()) -> dict:
    """Replay recorded answers from the start; return one next question or terminal.

    No persistence, provider calls, selector fallback, public endpoint or ordinary
    release activation. Answers must come from a trusted event adapter in future;
    test records here prove mechanics, never respondent/measurement authority.
    """
    if not isinstance(authority,TransitionTestAuthority):
        raise TransitionRefused('AR_DESIGN_UNAUTHORIZED')
    return _execute_transitions(design,authority=authority,configuration_id=configuration_id,
                                revision=revision,answers=answers,blocked_questions=blocked_questions)


def validate_terminal_policies(design,policies):
    questions={q.question_id:q for q in design.questions}
    if not isinstance(policies,tuple) or any(not isinstance(p,AuthorizedTerminalPolicy) for p in policies):
        raise TransitionRefused('AR_POLICY_INVALID')
    for p in policies:
        if (not isinstance(p.policy_id,str) or not p.policy_id or not isinstance(p.kind,str)
            or p.kind not in {'SCREEN_OUT','EARLY_COMPLETE'}
            or not isinstance(p.conditions,tuple) or (not p.conditions and not (
                isinstance(design,ReadySetTransitionDesign) and p.kind=='EARLY_COMPLETE'
                and p.policy_id==design.ready_set_policy.evidence_completion_policy_id))):
            raise TransitionRefused('AR_POLICY_INVALID')
        for c in p.conditions:
            if (not isinstance(c,AnswerCondition) or not isinstance(c.question_id,str)
                or c.question_id not in questions or not isinstance(c.operator,str) or c.operator not in {'EQ','CONTAINS'}
                or c.code not in questions[c.question_id].codes):raise TransitionRefused('AR_POLICY_INVALID')
        if isinstance(design,ReadySetTransitionDesign) and p.kind=='SCREEN_OUT':
            qualification_ids={r.requirement_id for r in design.ready_set_policy.requirements
                if r.evidence_role=='RESPONDENT_QUALIFICATION'}
            qualification_questions={m.question_id for m in design.ready_set_policy.mappings
                if m.requirement_id in qualification_ids}
            if any(c.question_id not in qualification_questions for c in p.conditions):
                raise TransitionRefused('AR_INDEPENDENT_QUALIFICATION_AUTHORITY_REQUIRED')
    by_id={p.policy_id:p for p in policies}
    if len(by_id)!=len(policies):raise TransitionRefused('AR_POLICY_INVALID')
    if isinstance(design,ReadySetTransitionDesign) and any(not any(t.policy_id==p.policy_id and t.kind==p.kind
        for t in design.terminals) for p in policies):raise TransitionRefused('AR_TERMINATION_UNAUTHORIZED')
    return by_id


def _execute_transitions(design, *, authority,configuration_id,revision,answers=(),blocked_questions=()):
    if isinstance(design,ReadySetTransitionDesign) and design.ready_set_policy is None:
        raise TransitionRefused('AR_EGD_POLICY_INCOMPLETE_OR_UNSUPPORTED')
    validate_transition_design(design)
    fingerprint = transition_digest(design)
    authorized_type=((isinstance(authority,TransitionTestAuthority) and authority.scope=='INTERNAL_TEST_ONLY')
        or (isinstance(authority,TransitionReleaseAuthority) and authority.scope=='PRODUCTION'))
    if (not authorized_type or not isinstance(authority.receipt, str)
            or not authority.receipt.strip()
            or authority.design_digest != fingerprint):
        raise TransitionRefused('AR_DESIGN_UNAUTHORIZED')
    if (configuration_id != design.configuration_id or type(revision) is not int
            or type(authority.revision) is not int or revision != design.revision
            or authority.configuration_id != configuration_id or authority.revision != revision):
        raise TransitionRefused('AR_CONFIGURATION_STALE')
    questions = {q.question_id: q for q in design.questions}
    if (not isinstance(blocked_questions,tuple) or any(not isinstance(q,str) for q in blocked_questions)
        or len(set(blocked_questions))!=len(blocked_questions)
        or any(q not in questions for q in blocked_questions)
        or (blocked_questions and not isinstance(design,ReadySetTransitionDesign))):
        raise TransitionRefused('AR_EGD_RUNTIME_ELIGIBILITY_INVALID')
    terminals = {t.terminal_id: t for t in design.terminals}
    policies=validate_terminal_policies(design,authority.policies)
    if not isinstance(answers, tuple):
        raise TransitionRefused('AR_ANSWER_MALFORMED')
    event_ids, answer_ids = set(), set()
    for a in answers:
        if (not isinstance(a, RecordedTransitionAnswer) or not isinstance(a.question_id, str)
                or a.question_id not in questions):
            raise TransitionRefused('AR_UNKNOWN_QUESTION')
        if (a.question_id in answer_ids or not isinstance(a.event_id, str)
                or not a.event_id or a.event_id in event_ids):
            raise TransitionRefused('AR_DUPLICATE_ANSWER_OR_PRESENTATION')
        if (not isinstance(a.codes, tuple) or (not a.codes and questions[a.question_id].required)
                or any(code not in questions[a.question_id].codes for code in a.codes)
                or len(set(a.codes)) != len(a.codes)):
            raise TransitionRefused('AR_INVALID_ANSWER_CODE')
        answer_ids.add(a.question_id)
        event_ids.add(a.event_id)
    if isinstance(design,ReadySetTransitionDesign):
        return _execute_ready_set(design,authority=authority,answers=answers,fingerprint=fingerprint,
            blocked_questions=blocked_questions)
    resolved, visited, trace = {}, set(), []
    not_applicable=set()
    current, index = design.start, 0

    def result(kind, next_question=None, reason=None):
        evidence = {'version': TRANSITION_VERSION, 'design_digest': fingerprint,
                    'configuration_id': configuration_id, 'revision': revision,
                    'authority_receipt': authority.receipt,
                    'scope': getattr(authority,'execution_scope',authority.scope),
                    'answer_digest': transition_digest([asdict(a) for a in answers]),
                    'status': kind, 'next_question_id': next_question,
                    'reason': reason, 'trace': trace}
        return {**evidence, 'execution_digest': transition_digest(transition_digest_input(evidence,authority))}

    while current in questions:
        if current in visited:
            raise TransitionRefused('AR_DUPLICATE_ANSWER_OR_PRESENTATION')
        visited.add(current)
        q = questions[current]
        applicable = _transition_conditions(q.applicability, resolved,not_applicable)
        if not applicable:
            not_applicable.add(current)
            trace.append({'question_id': current, 'state': 'SKIP_NOT_APPLICABLE'})
        else:
            if index == len(answers):
                return result('AWAITING_ANSWER', current)
            a = answers[index]
            if a.question_id != current:
                raise TransitionRefused('AR_ANSWER_SEQUENCE_INVALID')
            resolved[current] = a
            index += 1
            trace.append({'question_id': current, 'state': 'RESOLVED', 'event_id': a.event_id})
        matching = [e for e in design.transitions if e.source == current
                    and _transition_conditions(e.conditions, resolved,not_applicable)]
        if len(matching) != 1:
            raise TransitionRefused('AR_TRANSITION_MISSING' if not matching
                                    else 'AR_TRANSITION_AMBIGUOUS')
        edge = matching[0]
        trace.append({'source': current, 'destination': edge.destination})
        current = edge.destination
    if index != len(answers):
        raise TransitionRefused('AR_ANSWER_SEQUENCE_INVALID')
    terminal = terminals[current]
    if terminal.kind in {'SCREEN_OUT', 'EARLY_COMPLETE'}:
        policy = policies.get(terminal.policy_id)
        if (policy is None or policy.kind != terminal.kind
                or not _transition_conditions(policy.conditions, resolved)):
            raise TransitionRefused('AR_TERMINATION_UNAUTHORIZED')
    if terminal.kind != 'SCREEN_OUT':
        # Check the whole instrument, including required nodes bypassed by edges.
        # Missing prerequisites fail closed, even if that node was never visited.
        for q in design.questions:
            if q.required and _transition_conditions(q.applicability, resolved,not_applicable):
                if (q.question_id not in resolved or any(
                        code not in q.resolution_codes for code in resolved[q.question_id].codes)):
                    raise TransitionRefused('AR_MEASUREMENT_OBLIGATIONS_UNRESOLVED')
    trace.append({'terminal_id': current, 'kind': terminal.kind, 'reason': terminal.reason,
                  'policy_id': terminal.policy_id})
    return result(terminal.kind, reason=terminal.reason)


def transition_design_from_dict(body):
    """Decode the pinned server-side representation, then validate the full DAG."""
    try:
        condition=lambda c:AnswerCondition(**c)
        extras={}
        cls=TransitionDesign
        if body.get('version')==EGD_TRANSITION_VERSION:
            if body.get('execution_mode')!=EGD_EXECUTION_MODE:raise ValueError('mode')
            cls=ReadySetTransitionDesign
            raw_policy=body.get('ready_set_policy')
            extras={'execution_mode':body['execution_mode'],
                'ready_set_policy':(ready_set_policy_from_dict(raw_policy) if raw_policy is not None else None),
                'derived_facts':tuple(body.get('derived_facts') or ())}
        elif 'execution_mode' in body or 'ready_set_policy' in body:
            raise ValueError('unsupported mode')
        if set(body)-set(cls.__dataclass_fields__):raise ValueError('unknown design field')
        design=cls(configuration_id=body['configuration_id'],revision=body['revision'],
            start=body['start'],version=body['version'],
            questions=tuple(TransitionQuestion(**{**q,'codes':tuple(q['codes']),
                'resolution_codes':tuple(q['resolution_codes']),
                'applicability':tuple(condition(c) for c in q['applicability'])}) for q in body['questions']),
            transitions=tuple(QuestionTransition(**{**e,'conditions':tuple(condition(c) for c in e['conditions'])}) for e in body['transitions']),
            terminals=tuple(TransitionTerminal(**t) for t in body['terminals']),**extras)
    except (KeyError,TypeError,ValueError):
        raise TransitionRefused('AR_DESIGN_MALFORMED') from None
    validate_transition_design(design)
    return design


def ready_set_policy_from_dict(body):
    try:
        return ReadySetPolicy(**{**body,
            'requirements':tuple(EvidenceRequirement(**{**r,'applicability':tuple(AnswerCondition(**c)
                for c in r.get('applicability',[]))}) for r in body['requirements']),
            'mappings':tuple(EvidenceMapping(**{**m,'substantive_codes':tuple(m['substantive_codes'])}) for m in body['mappings']),
            'question_rules':tuple(ReadyQuestionRule(**{**r,'stimulus_versions':tuple(tuple(v) for v in r.get('stimulus_versions',[]))}) for r in body['question_rules']),
            'hard_dependencies':tuple(tuple(e) for e in body['hard_dependencies']),
            'alternative_attempt_policy_refs':tuple(tuple(e) for e in body.get('alternative_attempt_policy_refs',[])),
            'equivalence_approval_refs':tuple(tuple(e) for e in body.get('equivalence_approval_refs',[]))})
    except (KeyError,TypeError,ValueError):
        raise TransitionRefused('AR_EGD_POLICY_INCOMPLETE_OR_UNSUPPORTED') from None


def _governed_derived_record(context,fact_id,questions) -> dict:
    """Read a governed fact from the server context; never from model output."""
    row=(getattr(context,'derived_facts',None) or {}).get(fact_id)
    if (not isinstance(row,dict) or row.get('authority')!='SERVER_OWNED_DERIVED_FACT'
            or row.get('version')!=DERIVED_FACT_VERSION
            or any(not isinstance(row.get(k),str) or not row.get(k)
                   for k in ('fact_id','source_question_id','approval_ref',
                             'definition_digest','pool_fingerprint'))
            or row.get('fact_id')!=fact_id):
        raise TransitionRefused('AR_DERIVED_FACT_CONTEXT_REQUIRED')
    source=questions.get(row['source_question_id'])
    if source is None:
        raise TransitionRefused('AR_DERIVED_FACT_SOURCE_UNKNOWN')
    true_codes=set(row.get('true_codes') or ());resolution=set(row.get('resolution_codes') or ())
    if (not true_codes or not resolution or not true_codes<=resolution
            or true_codes==resolution or not resolution<=set(source.codes)):
        raise TransitionRefused('AR_DERIVED_FACT_CODEBOOK_INVALID')
    return dict(row)


def compile_confirmed_pool_design(context,candidates,*,revision,ready_set_policy=None,terminal_policies=()):
    """Compile admitted classifications to the existing DAG; grants no adoption."""
    questions={q.question_id:q for q in context.questions}
    if not questions or any(q.origin!='CONFIRMED' for q in questions.values()):
        raise TransitionRefused('AR_CONFIRMED_POOL_REQUIRED')
    dispositions={};conditions={};derived_records={}
    for candidate in candidates:
        targets=list(candidate.related_questions) if candidate.decision=='ABSTAIN_NEEDS_REVIEW' else [e.question_id for e in candidate.routing_effects]
        if len(targets)!=1 or targets[0] not in questions or targets[0] in dispositions:
            raise TransitionRefused('AR_QUESTION_DISPOSITION_CONFLICT')
        target=targets[0];resolved=[]
        if candidate.decision=='ABSTAIN_NEEDS_REVIEW':
            if candidate.abstention_code!='INDEPENDENT_QUESTION':
                raise TransitionRefused('AR_QUESTION_DESIGN_UNRESOLVED')
        else:
            if candidate.logical_operator!='ALL' or any(e.effect!='ADMIT' for e in candidate.routing_effects):
                raise TransitionRefused('AR_CONDITION_NOT_COMPILABLE')
            from sitewise.project1.routing_design_contract import pool_compiler_defects
            if pool_compiler_defects(candidate.model_dump(),context):
                raise TransitionRefused('AR_CONDITION_NOT_COMPILABLE')
            for c in candidate.cause_conditions:
                spec=context.facts.get(c.fact)
                if not spec or c.operator!='IS_TRUE':
                    raise TransitionRefused('AR_CONDITION_NOT_COMPILABLE')
                if '_C' in c.fact:
                    parent=spec.question_id
                    try: index=int(c.fact.rsplit('_C',1)[1]);code=questions[parent].codes[index]
                    except (ValueError,KeyError,IndexError): raise TransitionRefused('AR_CONDITION_NOT_COMPILABLE') from None
                    resolved.append(AnswerCondition(parent,'CONTAINS',code))
                else:
                    row=_governed_derived_record(context,c.fact,questions)
                    derived_records[c.fact]=row
                    resolved.append(AnswerCondition(DERIVED_INTERNAL_PREFIX+c.fact,'EQ',DERIVED_TRUE_STATE))
            for parent in {c.question_id for c in resolved}:
                if parent not in questions:  # governed internal fact node
                    continue
                parent_codes={c.code for c in resolved if c.question_id==parent}
                if questions[parent].response_format!='MULTIPLE_CHOICE' and len(parent_codes)>1:
                    raise TransitionRefused('AR_CONTRADICTORY_CONDITIONS')
        dispositions[target]=candidate.candidate_id;conditions[target]=tuple(resolved)
    if set(dispositions)!=set(questions): raise TransitionRefused('AR_POOL_DISPOSITIONS_INCOMPLETE')
    internal_ids={DERIVED_INTERNAL_PREFIX+fid for fid in derived_records}
    for node_id in internal_ids:
        conditions.setdefault(node_id,())
    ordered=[];pending=sorted(set(questions)|internal_ids) if ready_set_policy is not None or internal_ids else list(questions)
    while pending:
        ready=[qid for qid in pending if all(c.question_id in ordered for c in conditions[qid])]
        if not ready: raise TransitionRefused('AR_CIRCULAR_DEPENDENCY')
        for qid in ready: ordered.append(qid);pending.remove(qid)
    terminal='POOL_COMPLETE'
    nodes=[]
    for qid in ordered:
        if qid in internal_ids:
            nodes.append(TransitionQuestion(qid,(DERIVED_TRUE_STATE,DERIVED_FALSE_STATE),False,
                conditions[qid],(DERIVED_TRUE_STATE,DERIVED_FALSE_STATE)))
        else:
            nodes.append(TransitionQuestion(qid,questions[qid].codes,
                (questions[qid].measurement_specification or {}).get('obligation')!='OPTIONAL',
                conditions[qid],questions[qid].codes))
    edges=tuple(QuestionTransition(qid,ordered[i+1] if i+1<len(ordered) else terminal) for i,qid in enumerate(ordered))
    design=TransitionDesign(context.configuration_id,revision,ordered[0],tuple(nodes),edges,
        (TransitionTerminal(terminal,'NORMAL_COMPLETE','All applicable confirmed-pool questions resolved.'),))
    if derived_records:
        design=ReadySetTransitionDesign(context.configuration_id,revision,ordered[0],tuple(nodes),edges,
            design.terminals,execution_mode=EGD_EXECUTION_MODE,
            derived_facts=tuple(derived_records[k] for k in sorted(derived_records)))
    if ready_set_policy is not None:
        design=bind_ready_set_policy(design,context,ready_set_policy,terminal_policies)
    if not derived_records or ready_set_policy is not None:
        validate_transition_design(design)
    return design


def bind_ready_set_policy(design,context,policy,terminal_policies=()):
    """Compile a reviewed policy onto the same confirmed graph, not a new engine."""
    if not isinstance(policy,ReadySetPolicy):raise TransitionRefused('AR_EGD_POLICY_INCOMPLETE_OR_UNSUPPORTED')
    from dataclasses import replace
    derived_records=tuple(getattr(design,'derived_facts',()) or ())
    internal_ids={DERIVED_INTERNAL_PREFIX+str(r['fact_id']) for r in derived_records}
    expected={q.question_id for q in context.questions}|internal_ids
    if {q.question_id for q in design.questions}!=expected:
        raise TransitionRefused('AR_RELEASE_QUESTION_SET_MISMATCH')
    derived_edges=tuple((r['source_question_id'],DERIVED_INTERNAL_PREFIX+str(r['fact_id']))
        for r in derived_records)
    policy=replace(policy,hard_dependencies=tuple(dict.fromkeys(
        tuple(policy.hard_dependencies)+derived_edges)))
    canonical_codes={}
    for question in context.questions:
        rules=(question.measurement_specification or {}).get('rules') or {}
        substantive=rules.get('denominator_codes');non=rules.get('non_substantive_codes')
        if (not isinstance(substantive,list) or not isinstance(non,list)
            or set(substantive)&set(non) or set(substantive)|set(non)!=set(question.codes)):
            raise TransitionRefused('AR_EGD_MEASUREMENT_BINDING_REQUIRED')
        canonical_codes[question.question_id]=tuple(c for c in question.codes if c in substantive)
    for node_id in internal_ids:
        canonical_codes[node_id]=(DERIVED_TRUE_STATE,DERIVED_FALSE_STATE)
    nodes=tuple(replace(q,resolution_codes=canonical_codes[q.question_id]) for q in design.questions)
    extra=tuple(TransitionTerminal('POLICY_'+str(i),p.kind,'Explicitly adopted terminal policy',p.policy_id)
        for i,p in enumerate(terminal_policies))
    bound=ReadySetTransitionDesign(context.configuration_id,design.revision,design.start,nodes,design.transitions,
        tuple(t for t in design.terminals if t.kind=='NORMAL_COMPLETE')+extra,
        ready_set_policy=policy,derived_facts=derived_records)
    validate_transition_design(bound)
    validate_terminal_policies(bound,terminal_policies)
    if any(e.conditions for e in design.transitions):
        raise TransitionRefused('AR_EGD_TYPED_EDGE_REVIEW_REQUIRED')
    parents=ready_set_dependencies(bound);ordered=[];pending=set(parents)
    while pending:
        ready=sorted(q for q in pending if parents[q]<=set(ordered))
        if not ready:raise TransitionRefused('AR_CIRCULAR_DEPENDENCY')
        ordered.extend(ready);pending-=set(ready)
    terminal=next(t.terminal_id for t in bound.terminals if t.kind=='NORMAL_COMPLETE')
    by_id={q.question_id:q for q in nodes}
    bound=replace(bound,start=ordered[0],questions=tuple(by_id[q] for q in ordered),
        transitions=tuple(QuestionTransition(q,ordered[i+1] if i+1<len(ordered) else terminal) for i,q in enumerate(ordered)))
    validate_transition_design(bound)
    return bound


def execute_release_transitions(design, *, grant,release,answers=(),blocked_questions=()):
    """Reuse the same interpreter after the actual CQ release authority passes."""
    from sitewise.services.ports.cq_store_port import CqGrant
    production=(isinstance(grant,CqGrant) and grant.scope=='PRODUCTION' and grant.receipt
        and grant.production_fielding_authorized is True and release.get('source_class')=='ADOPTED')
    synthetic=(isinstance(grant,CqGrant) and grant.scope=='ISOLATED_TEST' and grant.receipt
        and not grant.production_fielding_authorized and release.get('source_class')=='SYNTHETIC_FIXTURE'
        and (grant.measurement_context or {}).get('synthetic_execution_run_id')
            ==(release.get('manifest_json',{}).get('synthetic_test') or {}).get('run_id')
        and bool((grant.measurement_context or {}).get('synthetic_execution_run_id')))
    if not (production or synthetic):
        raise TransitionRefused('AR_PRODUCTION_RELEASE_UNAUTHORIZED')
    bundle=release['policy_json'].get('confirmed_pool_transitions') or {}
    if (bundle.get('design_digest')!=transition_digest(design) or not bundle.get('adoption_ids')
        or transition_digest(bundle.get('design'))!=transition_digest(design)):
        raise TransitionRefused('AR_ADOPTED_DESIGN_BINDING_MISMATCH')
    policies=()
    if isinstance(design,ReadySetTransitionDesign):
        try:
            policies=tuple(AuthorizedTerminalPolicy(p['policy_id'],p['kind'],tuple(AnswerCondition(**c)
                for c in p['conditions'])) for p in bundle.get('terminal_policies',[]))
        except (KeyError,TypeError):raise TransitionRefused('AR_POLICY_INVALID') from None
        if not bundle.get('evidence_catalogue_adoption_ids'):
            raise TransitionRefused('AR_EGD_CATALOGUE_AUTHORITY_REQUIRED')
    authority=TransitionReleaseAuthority(transition_digest(design),design.configuration_id,
        design.revision,grant.receipt,policies,
        execution_scope='PRODUCTION' if production else 'ISOLATED_TEST')
    return _execute_transitions(design,authority=authority,configuration_id=design.configuration_id,
        revision=design.revision,answers=answers,blocked_questions=blocked_questions)
