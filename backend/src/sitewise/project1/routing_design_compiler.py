"""Compile an adopted routing rule into a gate the existing runtime executes.

Why this module exists
----------------------
``cq_runtime.route()`` already decides whether a question is shown: it looks up
a gate token for the question in ``policy['item_show_gate']``, resolves that
token to a predicate in ``policy['gate']['token_predicates']``, and evaluates it
with the sealed A2 interpreter. Respondent progression is ``route()``'s
``next_slot_id``.

A Section B (additional) question had no entry in ``item_show_gate``, so the
builder gave every one of them the same static token ``Q01_ELIGIBLE``: shown to
every screened-in respondent, never adaptively routed. A persisted, adopted
routing rule therefore had no path into the instrument at all -- the rule was
displayed in the report and evaluated by the design engine, and the questionnaire
never consulted it. That is the defect this module closes, and it closes it by
*supplying the policy the runtime already reads* rather than by adding a second
routing path.

What it may and may not do
--------------------------
The A2 interpreter implements three clause ops: ``const`` (true only), ``eq`` and
``is_true``, over the ten facts in :data:`sitewise.domain.cq_runtime.FACTS`. It
has no negation and no disjunction. So this compiler is deliberately partial:

* ``effect`` must be ``ADMIT``. An ``EXCLUDE`` rule would need ``not``, which the
  interpreter cannot express; compiling it as its own conjunction would silently
  invert the rule's meaning.
* ``logical_operator`` must be ``ALL``. ``ANY`` would need ``or``.
* Every condition must name a fact the runtime computes, with a single value.

Each refusal is a named code, because "the rule could not be compiled" is not a
diagnosis and an operator cannot act on it.

The fixed core is never touched
-------------------------------
A compiled gate is a conjunction: the base screen clause
(``Q01_SCREEN eq ELIGIBLE``) *and* the rule's own clauses. Conjunction can only
narrow. A rule can therefore withhold an additional question from a respondent
who would otherwise have been shown it, and can never show one to a respondent
the screen excluded -- which is what "an additional rule may not overwrite the
governed fixed questionnaire" means in code.

Nothing here calls a model
--------------------------
No network client, provider adapter or prompt is imported. Compilation is a pure
function of the persisted rule, so the same rule compiles to the same token and
the same predicate on every call, in every process, for the life of the release.
"""
from __future__ import annotations

import copy
import hashlib
import json
from typing import Any, Mapping, NamedTuple

from sitewise.domain.cq_runtime import FACTS

COMPILER_VERSION = 'rd-gate-compiler/1'

#: Prefix for a compiled token. Namespaced so a compiled token can never be
#: confused with a hand-authored policy token, and so a release's policy can be
#: audited for which of its tokens came from a persisted rule.
TOKEN_PREFIX = 'RD_'

#: Rule effect this compiler can express. See the module docstring.
ADMITTING_EFFECT = 'ADMIT'

#: Combination this compiler can express. See the module docstring.
SUPPORTED_OPERATOR = 'ALL'

#: Rule condition operator -> A2 clause op. Both are conjunctions of facts, so the
#: mapping is a renaming rather than a reinterpretation.
_CLAUSE_OP = {'IS_TRUE': 'is_true', 'EQ': 'eq'}

#: The clause every additional question already carried before compilation. It is
#: kept as the first clause of every compiled predicate, so compilation narrows
#: the inherited behaviour instead of replacing it.
BASE_CLAUSE = {'op': 'eq', 'lhs': 'Q01_SCREEN', 'rhs': 'ELIGIBLE'}

# Refusal codes. Each names the rule and the reason, so an operator can tell a
# scientifically inexpressible design from a stale record.
EFFECT_NOT_COMPILABLE = 'RD_RULE_EFFECT_NOT_COMPILABLE'
OPERATOR_NOT_COMPILABLE = 'RD_RULE_OPERATOR_NOT_COMPILABLE'
CONDITION_UNKNOWN_FACT = 'RD_RULE_CONDITION_FACT_NOT_A_RUNTIME_FACT'
CONDITION_UNSUPPORTED_OPERATOR = 'RD_RULE_CONDITION_OPERATOR_NOT_COMPILABLE'
CONDITION_VALUE_INVALID = 'RD_RULE_CONDITION_VALUE_INVALID'
CONDITION_SET_EMPTY = 'RD_RULE_HAS_NO_CONDITIONS'
TOKEN_COLLISION = 'RD_GATE_TOKEN_COLLIDES_WITH_A_DIFFERENT_PREDICATE'
FIXED_CORE_NOT_ROUTABLE = 'RD_FIXED_CORE_QUESTION_NOT_ROUTABLE'
RULE_NOT_ADOPTED = 'RD_RULE_NOT_ADOPTED'
RULE_NOT_ACTIVE = 'RD_RULE_NOT_ACTIVE'
RULE_REVISION_STALE = 'RD_RULE_ASSESSMENT_REVISION_STALE'
RULE_FINGERPRINT_MISMATCH = 'RD_RULE_BINDING_FINGERPRINT_MISMATCH'
RULE_QUESTION_VERSION_STALE = 'RD_RULE_QUESTION_VERSION_STALE'


class CompileRefused(ValueError):
    """A rule that cannot be expressed by the runtime's own interpreter."""

    def __init__(self, code: str, detail: str = ''):
        self.code, self.detail = code, detail
        super().__init__(f'{code}: {detail}' if detail else code)


class CompiledGate(NamedTuple):
    """One rule, expressed as something ``cq_runtime.route()`` will evaluate."""

    question_id: str
    token: str
    predicate: dict[str, Any]
    rule_id: str
    candidate_id: str
    rule_fingerprint: str
    binding_fingerprint: str
    question_version: str | None
    is_test_only: bool
    conditions: tuple[dict[str, Any], ...]
    logical_operator: str
    effect: str

    def binding(self) -> dict[str, Any]:
        """What the release policy records about where this gate came from.

        The report and the release both need to say *which* rule produced a gate,
        not merely that one did. Kept next to the token so a later reader does not
        have to join back to the rules table to find out.
        """
        return {
            'compiler_version': COMPILER_VERSION,
            'question_id': self.question_id,
            'token': self.token,
            'rule_id': self.rule_id,
            'candidate_id': self.candidate_id,
            'rule_fingerprint': self.rule_fingerprint,
            'binding_fingerprint': self.binding_fingerprint,
            'question_version': self.question_version,
            'is_test_only': self.is_test_only,
            'effect': self.effect,
            'logical_operator': self.logical_operator,
        }


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def compiled_token(question_id: str, binding_fingerprint: str) -> str:
    """A token that identifies *this rule bound to this assessment*.

    Derived rather than random so that the same rule compiles to the same token
    across processes and restarts: a release rebuilt from identical records gets
    an identical policy, and therefore an identical ``policy_hash``. A random
    token would make every rebuild look like a different instrument.
    """
    body = f'{question_id}\x1f{binding_fingerprint}'
    return TOKEN_PREFIX + hashlib.sha256(body.encode('utf-8')).hexdigest()[:16]


def _clause(condition: Mapping[str, Any]) -> dict[str, Any]:
    """One rule condition as an A2 clause. Raises on anything inexpressible."""
    fact = str(condition.get('fact') or '')
    operator = str(condition.get('operator') or '')
    values = tuple(condition.get('values') or ())

    if fact not in FACTS:
        raise CompileRefused(
            CONDITION_UNKNOWN_FACT,
            f'{fact!r} is not one of the facts the runtime computes '
            f'({", ".join(sorted(FACTS))})')
    if operator not in _CLAUSE_OP:
        raise CompileRefused(
            CONDITION_UNSUPPORTED_OPERATOR,
            f'{operator!r} cannot be expressed; the interpreter implements '
            f'{", ".join(sorted(_CLAUSE_OP))}')

    op = _CLAUSE_OP[operator]
    if op == 'is_true':
        if values:
            # `is_true` takes no operand. A rule that named one meant something
            # else, and dropping the value would silently change its meaning.
            raise CompileRefused(
                CONDITION_VALUE_INVALID,
                f'IS_TRUE on {fact} carries values {values!r}; it takes none')
        return {'op': 'is_true', 'lhs': fact}

    if len(values) != 1:
        # `eq` compares to a single value. A multi-valued EQ is a membership test,
        # which the interpreter has no op for; compiling the first value would
        # narrow the rule beyond what was adopted.
        raise CompileRefused(
            CONDITION_VALUE_INVALID,
            f'EQ on {fact} needs exactly one value, got {values!r}')
    value = values[0]
    if not isinstance(value, str) or not value:
        raise CompileRefused(
            CONDITION_VALUE_INVALID, f'EQ on {fact} has a non-string value {value!r}')
    return {'op': 'eq', 'lhs': fact, 'rhs': value}


def compile_gate(rule: Mapping[str, Any]) -> CompiledGate:
    """A persisted rule row as a gate token and predicate. Pure.

    ``rule`` is a mapping of the ``project1.routing_design_rules`` columns. It is
    not re-read here: the caller has already established that the row is ACTIVE,
    adopted and current, and this function refuses only what is *structurally*
    inexpressible. Mixing the two would make a compile error indistinguishable
    from a stale record.
    """
    question_id = str(rule.get('question_id') or '')
    if not question_id:
        raise CompileRefused(CONDITION_VALUE_INVALID, 'rule names no question')

    effect = str(rule.get('effect') or '')
    if effect != ADMITTING_EFFECT:
        raise CompileRefused(
            EFFECT_NOT_COMPILABLE,
            f'effect {effect!r} needs negation, which the interpreter does not '
            f'implement; only {ADMITTING_EFFECT} is expressible')

    operator = str(rule.get('logical_operator') or '')
    if operator != SUPPORTED_OPERATOR:
        raise CompileRefused(
            OPERATOR_NOT_COMPILABLE,
            f'combination {operator!r} needs disjunction, which the interpreter '
            f'does not implement; only {SUPPORTED_OPERATOR} is expressible')

    conditions = list(rule.get('conditions') or [])
    if not conditions:
        # An unconditional rule adds nothing to the inherited screen clause, and a
        # token that duplicates another token is a second name for one behaviour.
        raise CompileRefused(
            CONDITION_SET_EMPTY,
            'a rule with no conditions cannot narrow anything and would be '
            'indistinguishable from the inherited screen gate')

    clauses = [_clause(c) for c in conditions]
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for clause in [BASE_CLAUSE] + clauses:
        key = _canonical(clause)
        if key in seen:
            continue
        seen.add(key)
        unique.append(dict(clause))

    fingerprint = str(rule.get('binding_fingerprint') or '')
    token = compiled_token(question_id, fingerprint)
    return CompiledGate(
        question_id=question_id,
        token=token,
        predicate={'clauses': unique},
        rule_id=str(rule.get('id') or ''),
        candidate_id=str(rule.get('candidate_id') or ''),
        rule_fingerprint=str(rule.get('rule_fingerprint') or ''),
        binding_fingerprint=fingerprint,
        question_version=(str(rule['question_version'])
                          if rule.get('question_version') else None),
        is_test_only=bool(rule.get('is_test_only')),
        conditions=tuple(dict(c) for c in conditions),
        logical_operator=operator,
        effect=effect,
    )


def derive_policy(policy: Mapping[str, Any],
                  gates: Mapping[str, CompiledGate]) -> dict[str, Any]:
    """A copy of ``policy`` with the compiled gates added. Pure.

    The input is never mutated: it is the frozen candidate policy that
    ``load_sources()`` hash-checks on every request, and editing it in place would
    change the meaning of every release built from it afterwards.

    ``item_show_gate`` is what ``route()`` reads first, so writing the token there
    is the entire integration. ``token_predicates`` gains exactly one entry per
    gate, and a collision with an existing token is a refusal rather than an
    overwrite -- silently redefining ``Q01_ELIGIBLE`` would move every fixed-core
    question that uses it.
    """
    derived = copy.deepcopy(dict(policy))
    derived.setdefault('item_show_gate', {})
    gate_block = derived.setdefault('gate', {})
    predicates = gate_block.setdefault('token_predicates', {})

    bindings: list[dict[str, Any]] = []
    for question_id in sorted(gates):
        gate = gates[question_id]
        if question_id in _GOVERNED_FIXED_CORE:
            raise CompileRefused(
                FIXED_CORE_NOT_ROUTABLE,
                f'{question_id} is a governed fixed-core question; its routing is '
                f'the contract\'s, not an adaptive decision')
        existing = predicates.get(gate.token)
        if existing is not None and _canonical(existing) != _canonical(gate.predicate):
            raise CompileRefused(
                TOKEN_COLLISION,
                f'token {gate.token} already means something else in this policy')
        predicates[gate.token] = copy.deepcopy(gate.predicate)
        derived['item_show_gate'][question_id] = gate.token
        bindings.append(gate.binding())

    if bindings:
        # Recorded on the policy itself so a release can be audited without the
        # rules table: which rules shaped this instrument, and from what.
        derived['compiled_gates'] = sorted(bindings, key=lambda b: b['question_id'])
    return derived


# Imported late to avoid a cycle: the store imports this module's neighbours.
from sitewise.project1.routing_design_store import (  # noqa: E402
    GOVERNED_FIXED_CORE_QUESTION_IDS as _GOVERNED_FIXED_CORE,
)


def resolve_rules(session, *, assessment_id: str, revision: int,
                  question_ids: list[str]) -> tuple[dict[str, CompiledGate], list[dict[str, str]]]:
    """The ACTIVE, adopted, current rules for these additional questions.

    Returns ``(gates, skipped)``. ``skipped`` is not an error log: it is the
    honest record of a rule that exists but may not be applied, with the reason,
    so the release can say why an additional question is not adaptively routed
    instead of presenting it as if no design had been adopted.

    Read as the application principal. The publication principal holds no
    privilege on ``project1`` at all, which is why compilation happens before the
    publication transaction opens rather than inside it.
    """
    from sqlalchemy import text

    wanted = [q for q in question_ids if q]
    if not wanted:
        return {}, []
    # ``rule_fingerprint`` lives on the candidate (it is a property of what the
    # rule *means*, which the candidate recorded first); the rule carries the
    # binding fingerprint. Both are reported so a reader can tell a re-bound rule
    # from a re-worded one.
    rows = session.execute(text("""
        SELECT r.id, r.candidate_id, r.assessment_id, r.assessment_revision,
               r.business_context_id, r.objective_id, r.question_id,
               r.question_version, r.stimulus_versions, r.conditions,
               r.logical_operator, r.effect, r.binding_fingerprint, r.status,
               r.adopted_by, r.adopted_at, r.adoption_receipt, r.is_test_only,
               c.rule_fingerprint, c.payload
          FROM project1.routing_design_rules r
          LEFT JOIN project1.routing_design_candidates c ON c.id = r.candidate_id
         WHERE r.assessment_id = CAST(:assessment_id AS uuid)
           AND r.question_id = ANY(:question_ids)
           AND r.status = 'ACTIVE'
         ORDER BY r.question_id, r.created_at
    """), {'assessment_id': assessment_id,
           'question_ids': wanted}).mappings().all()

    from sitewise.project1.routing_design_store import (
        MIN_RECEIPT_LENGTH, binding_fingerprint as fingerprint_of)

    gates: dict[str, CompiledGate] = {}
    skipped: list[dict[str, str]] = []
    for row in rows:
        rule = dict(row)
        qid = rule['question_id']

        receipt = rule.get('adoption_receipt')
        if (not rule.get('adopted_by') or rule.get('adopted_at') is None
                or not isinstance(receipt, str)
                or len(receipt.strip()) < MIN_RECEIPT_LENGTH):
            skipped.append({'question_id': qid, 'rule_id': str(rule['id']),
                            'reason': RULE_NOT_ADOPTED})
            continue

        # Recomputed from the row's own stored binding, with UUIDs rendered as
        # text exactly as the resolver did when it first hashed them. A uuid.UUID
        # reaching json.dumps raises rather than hashing differently, which is the
        # behaviour worth keeping: a silent mismatch would read as "stale rule".
        binding = {
            'assessment_id': str(rule['assessment_id']),
            'assessment_revision': rule['assessment_revision'],
            'business_context_id': rule['business_context_id'],
            'objective_id': rule['objective_id'],
            'question_id': rule['question_id'],
            'question_version': rule['question_version'],
        }
        # ``adopt()`` hashed the candidate's *routing_effects* list, not the
        # single ``effect`` column, so the same input is reconstructed here. Using
        # ``[rule['effect']]`` instead would produce a different digest for an
        # untouched rule and report every rule as stale.
        payload = rule.get('payload') or {}
        expected = fingerprint_of(
            conditions=rule['conditions'],
            operator=rule['logical_operator'],
            effects=payload.get('routing_effects') or [],
            binding=binding,
            stimulus_versions=rule.get('stimulus_versions') or {})
        if expected != rule['binding_fingerprint']:
            # The row no longer describes what it says it describes. Applying it
            # would route on a rule whose own record is inconsistent.
            skipped.append({'question_id': qid, 'rule_id': str(rule['id']),
                            'reason': RULE_FINGERPRINT_MISMATCH})
            continue

        if int(rule['assessment_revision']) != int(revision):
            skipped.append({'question_id': qid, 'rule_id': str(rule['id']),
                            'reason': RULE_REVISION_STALE})
            continue

        try:
            gates[qid] = compile_gate(rule)
        except CompileRefused as exc:
            skipped.append({'question_id': qid, 'rule_id': str(rule['id']),
                            'reason': exc.code})
    return gates, skipped


def resolve_and_derive(policy: Mapping[str, Any], *, session, assessment_id: str,
                       revision: int, question_ids: list[str],
                       expected_versions: Mapping[str, str] | None = None
                       ) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, str]]]:
    """Resolve, verify question versions, compile and derive. The one entry point.

    ``expected_versions`` maps question id to the version the release will carry.
    A rule adopted against a different version of the question is stale even when
    its own fingerprint is intact, because the wording it was reasoned about is
    not the wording the respondent will see.
    """
    gates, skipped = resolve_rules(session, assessment_id=assessment_id,
                                   revision=revision, question_ids=question_ids)
    expected_versions = expected_versions or {}
    for qid in list(gates):
        want = expected_versions.get(qid)
        if want is not None and gates[qid].question_version != want:
            skipped.append({'question_id': qid, 'rule_id': gates[qid].rule_id,
                            'reason': RULE_QUESTION_VERSION_STALE})
            del gates[qid]
    derived = derive_policy(policy, gates)
    bindings = [g.binding() for _q, g in sorted(gates.items())]
    return derived, bindings, skipped


__all__ = [
    'CompiledGate', 'CompileRefused', 'COMPILER_VERSION', 'TOKEN_PREFIX',
    'compile_gate', 'compiled_token', 'derive_policy', 'resolve_rules',
    'resolve_and_derive',
]
