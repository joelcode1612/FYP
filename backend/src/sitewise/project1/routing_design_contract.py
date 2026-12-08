"""Routing-design contract: what an LLM may propose, and what refuses it.

Why this module exists
----------------------
The directive allows a cloud model to *propose* adaptive routing relationships.
It does not allow a model to decide that a proposal is acceptable, and it does
not allow a proposal to reach the deterministic engine unexamined. So the
model's output is given a shape here, and every claim in that shape is checked
against a context the model did not write:

* the questions actually in this configuration, and their real answer formats;
* the facts the *governed* gates already read, derived from the published
  manifest rather than typed in by hand;
* the answer domain of every fact, so ``EQ`` with a value outside it is a
  refusal and not a silent never-true rule;
* the objectives this configuration is allowed to serve, so a rule cannot bind
  an objective the configuration does not carry.

The separation is the point: ``expected_outcome`` for any scenario comes from
``sitewise.project1.routing_design_reference``, which is authored independently
of this contract and never reads model output. A candidate is *scored against*
that reference; it never supplies it.

What this deliberately does not do
----------------------------------
* It does not dispatch anything. There is no provider import here.
* It does not adopt, approve or persist a rule. ``adoptable`` in the evaluation
  result is a statement about this configuration's evidence, not authority.
* It does not invent a second routing engine. A ``PROPOSE`` candidate is
  expressed in the same vocabulary the deterministic engine already consumes
  (fact, operator, value), so adopting one is a manifest change, not new logic.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import Field, model_validator

from sitewise.project1.contracts import StrictModel, WorkflowHeld, digest

#: Version of the structured output contract. A model answer names it, so a
#: stored answer can be re-read against the shape it was produced under.
#:
#: 1.1 added the ``RoutingDesignResponse`` envelope. 1.0 admitted exactly one
#: candidate per response, which made the prompt's own instruction ("one
#: candidate per additional question") unsatisfiable in configurations C and D —
#: a two- or three-objective configuration could never be covered by one call.
#: No cloud attempt was ever spent under 1.0, so there is no evidence bound to
#: the older shape; the change is recorded as defect D-9 in the checkpoint
#: register and was found by inspection, not by a paid call.
#:
#: 1.2 separates the two answers instead of describing them in one shape.
#: Under 1.1 ``DesignCandidate`` carried ``decision`` plus every field of both
#: answers, and the three report fields defaulted to ``''``. Because a default
#: was present they were absent from the schema's ``required`` list, so the
#: provider was free to omit them, and five of five real PROPOSE candidates came
#: back with two of them empty (defect D-11). An instruction saying "mandatory"
#: cannot override a machine-readable schema that says optional.
#:
#: 1.2 therefore has no ``default`` on those three fields at all — a field with
#: no default is required, which is the only thing the provider actually
#: enforces — and an abstention is a different type that cannot carry a rule.
#: The response is two lists rather than one, so the answer's kind is structural
#: instead of a string the validator has to trust.
CONTRACT_VERSION = 'p1-routing-design/1.2'

#: The version 1.1 evidence was produced under. Kept so a stored answer can
#: still be re-read against the shape it was written for, and so the difference
#: between "this response is wrong" and "this response is from an older
#: contract" stays visible.
SUPERSEDED_CONTRACT_VERSIONS = ('p1-routing-design/1.0', 'p1-routing-design/1.1')

#: Version of the prompt that asks for this shape. Kept separate from the
#: contract because a prompt can be reworded without changing the shape, and
#: that difference has to be visible in the evidence.
#:
#: 2 corrected a defect the first round of real calls exposed: v1 asked for a
#: ``source_ref`` "the declaration or governed fact it rests on" without saying
#: that the field is a closed token vocabulary bounded at 64 characters, so the
#: model wrote readable citations (``Q11 service format (TAKEAWAY)``) and one
#: response was refused by the schema before anything read it. v2 states the
#: form. The shape is unchanged, which is why the contract version did not move.
#:
#: 3 accompanies contract 1.2 and must never be separated from it: the answer is
#: two arrays, the report fields are required by the schema, and a citation must
#: name a fact in the packet. Bumping this constant without changing the text is
#: defect D-13, which is why the two now live in one edit.
PROMPT_VERSION = 'AR-LT-PROMPT-4'

#: The five formats the directive requires the fixtures to cover. This is the
#: same vocabulary ``qg_fixed_options`` validates, so a synthetic question is
#: admitted by the production validator rather than by a test double.
ANSWER_FORMATS = frozenset({
    'SINGLE_CHOICE', 'BINARY_CHOICE', 'MULTIPLE_CHOICE',
    'ORDERED_SCALE', 'NUMERIC_RANGE_OPTIONS',
})

#: Operators a cause condition may use. Deliberately closed: a proposal that
#: needs an operator this engine cannot evaluate is not implementable, so it
#: must be refused here rather than translated later by guesswork.
OPERATORS = frozenset({'EQ', 'NE', 'IN', 'NOT_IN', 'IS_TRUE', 'IS_FALSE'})

#: ``ADMIT`` / ``WITHHOLD`` only. ``TERMINATE`` is not offered because the
#: deterministic engine has no end-of-instrument effect; offering it would let a
#: model propose something no adopter could implement.
EFFECTS = frozenset({'ADMIT', 'WITHHOLD'})

#: A source reference must be a declaration key this repository actually uses,
#: a governed fact, or the explicit test-only marker. Free text here would make
#: "grounded output" unverifiable.
_SOURCE_REF = re.compile(
    r'^(?:M2-(?:\d{2}|O-0[12])|M2V1-(?:0[1-9]|1[01])|M2V2-(?:0[1-9]|1[0-9])'
    r'|GOVERNED:[A-Z0-9_-]+'
    r'|TEST-ONLY:[A-Z0-9_-]+)$')

_OBJECTIVE_ID = re.compile(
    r'^(?:O0?[1-6]|AO0?[1-7]|proposal:[0-9a-f-]{36}|TEST-OBJ-[A-Z0-9-]+)$')

_QUESTION_ID = re.compile(r'^(?:Q(?:0[1-9]|1[0-3])|v7:[0-9a-f-]{36}|TESTQ-[A-Z0-9-]+)$')


# ---------------------------------------------------------------------------
# Context: what the model is allowed to talk about
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FactSpec:
    """One fact a gate may read, with the domain it can actually take.

    ``domain`` is not decoration. Without it, ``Q04_ANSWER EQ 'NEVER_BUYS'``
    validates as a well-formed condition that can never be true, which is the
    most expensive kind of defect: it looks correct, it is never satisfiable,
    and the question it gates is silently unreachable.
    """
    fact_id: str
    kind: Literal['BOOLEAN', 'ENUM']
    question_id: str | None
    domain: tuple[str, ...] = ()
    description: str = ''

    def as_dict(self) -> dict:
        return {'fact_id': self.fact_id, 'kind': self.kind,
                'question_id': self.question_id, 'domain': list(self.domain),
                'description': self.description}


@dataclass(frozen=True)
class DesignQuestion:
    """A question in one configuration: governed fixed core or test-only."""
    question_id: str
    origin: Literal['FIXED', 'TEST_ONLY', 'CONFIRMED']
    response_format: str
    stem: str
    codes: tuple[str, ...]
    objective_ids: tuple[str, ...] = ()
    #: The gate token the published manifest binds to this question, when it has
    #: one. Fixed questions do; test-only questions are proposed, not published.
    gate_token: str | None = None
    question_version: str | None = None
    measurement_specification: dict | None = None

    def as_dict(self) -> dict:
        return {'question_id': self.question_id, 'origin': self.origin,
                'response_format': self.response_format, 'stem': self.stem,
                'codes': list(self.codes), 'objective_ids': list(self.objective_ids),
                'gate_token': self.gate_token,
                **({'question_version':self.question_version,'measurement_specification':self.measurement_specification}
                   if self.question_version is not None else {})}


@dataclass(frozen=True)
class AdditionalObjective:
    objective_id: str
    objective_text: str
    #: Why this objective is admissible at all. A test-only objective carries
    #: ``TEST-ONLY`` and is never counted as coverage of O1..O6.
    basis: str
    construct: str


@dataclass
class DesignContext:
    """Everything a candidate may refer to, and nothing it may redefine."""
    configuration_id: str
    fixed_objectives: tuple[str, ...]
    additional_objectives: tuple[AdditionalObjective, ...]
    questions: tuple[DesignQuestion, ...]
    facts: dict[str, FactSpec]
    #: ``(question_id, fact_id)`` pairs the published manifest already gates on.
    #: Derived from the manifest's gate tokens, never typed in.
    governed_dependencies: frozenset[tuple[str, str]] = frozenset()
    #: Facts whose value is fixed for this configuration (e.g. a policy flag held
    #: off). A rule conditioned only on a fixed fact cannot change anything, so
    #: it is refused as having no meaningful dependency.
    constant_facts: frozenset[str] = frozenset()
    #: Declaration keys the packet actually supplied. A ``source_ref`` citing a
    #: declaration that is not here is unverifiable, and an unverifiable citation
    #: is what defect D-12 was: the regex checked the *shape* of ``GOVERNED:Q11``
    #: while ``Q11`` was not a fact in the packet. Empty by default because these
    #: packets carry governed facts and no entrepreneur declaration.
    declaration_keys: frozenset[str] = frozenset()
    #: Test-only stimulus identifiers that exist in this configuration, so a
    #: ``TEST-ONLY:<id>`` citation can be checked against something real.
    test_stimulus_ids: frozenset[str] = frozenset()
    #: Server-owned governed Boolean facts. Empty in ordinary contexts; populated
    #: only by the adaptive full-pool path from validated definitions. A value is
    #: a FactSpec-shaped governed record and never originates in model output.
    derived_facts: dict[str, dict] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    # -- lookups -----------------------------------------------------------
    def question(self, question_id: str) -> DesignQuestion:
        for q in self.questions:
            if q.question_id == question_id:
                return q
        raise WorkflowHeld('RD_UNKNOWN_QUESTION')

    def has_question(self, question_id: str) -> bool:
        return any(q.question_id == question_id for q in self.questions)

    def has_objective(self, objective_id: str) -> bool:
        if objective_id in self.fixed_objectives:
            return True
        return any(o.objective_id == objective_id for o in self.additional_objectives)

    def fact(self, fact_id: str) -> FactSpec:
        try:
            return self.facts[fact_id]
        except KeyError:
            raise WorkflowHeld('RD_UNKNOWN_FACT') from None

    def digest(self) -> str:
        return digest({
            'configuration_id': self.configuration_id,
            'fixed_objectives': list(self.fixed_objectives),
            'additional_objectives': [o.objective_id for o in self.additional_objectives],
            'questions': [q.as_dict() for q in self.questions],
            'facts': {k: v.as_dict() for k, v in sorted(self.facts.items())},
            'governed_dependencies': sorted([list(p) for p in self.governed_dependencies]),
            'constant_facts': sorted(self.constant_facts),
            'declaration_keys': sorted(self.declaration_keys),
            'test_stimulus_ids': sorted(self.test_stimulus_ids),
            'derived_facts': {k: dict(v) for k, v in sorted(self.derived_facts.items())},
        })

    def as_dict(self) -> dict:
        return {
            'configuration_id': self.configuration_id,
            'context_digest': self.digest(),
            'contract_version': CONTRACT_VERSION,
            'fixed_objectives': list(self.fixed_objectives),
            'additional_objectives': [
                {'objective_id': o.objective_id, 'objective_text': o.objective_text,
                 'basis': o.basis, 'construct': o.construct}
                for o in self.additional_objectives],
            'questions': [q.as_dict() for q in self.questions],
            'facts': {k: v.as_dict() for k, v in sorted(self.facts.items())},
            'governed_dependencies': [list(p) for p in sorted(self.governed_dependencies)],
            'constant_facts': sorted(self.constant_facts),
            'derived_facts': {k: dict(v) for k, v in sorted(self.derived_facts.items())},
        }


# ---------------------------------------------------------------------------
# The shape the model returns
# ---------------------------------------------------------------------------

class CauseCondition(StrictModel):
    """One condition over one fact.

    ``values`` is always a list so the five operators share one shape: ``EQ`` and
    ``NE`` carry exactly one value, ``IN``/``NOT_IN`` at least two, and the two
    boolean operators carry none. A single optional scalar field would let a
    model put a value on ``IS_TRUE`` and leave the reader to decide what it meant.
    """
    fact: str = Field(min_length=1, max_length=64)
    operator: Literal['EQ', 'NE', 'IN', 'NOT_IN', 'IS_TRUE', 'IS_FALSE']
    values: list[str] = Field(default_factory=list, max_length=12)
    source_ref: str = Field(min_length=1, max_length=64)


class RoutingEffect(StrictModel):
    question_id: str = Field(min_length=1, max_length=64)
    effect: Literal['ADMIT', 'WITHHOLD']


class ProposeCandidate(StrictModel):
    """A proposal. It cannot exist without the fields a reader needs.

    Why there is no ``decision`` field
    ----------------------------------
    The kind of answer is which list it arrives in (``proposals`` or
    ``abstentions``), so it is structural rather than a string the validator
    trusts. A model cannot return a proposal that claims to be an abstention, or
    the reverse, because the two types do not share a shape.

    Why ``design_title``, ``research_contribution`` and ``research_limitation``
    have no default
    ----------------
    Under 1.1 these were ``Field(default='', max_length=...)``. A default keeps a
    field out of the schema's ``required`` list, and the provider enforces
    ``required`` — not prose in the instruction. Five of five real candidates
    came back with two of them empty. Removing the default is the whole fix; a
    ``min_length=1`` alongside a default would have changed nothing, because
    pydantic does not validate a default unless told to, and the field would
    still be omittable.
    """
    candidate_id: str = Field(pattern=r'^[A-Z0-9][A-Z0-9_-]{2,63}$')
    contract_version: Literal['p1-routing-design/1.2'] = CONTRACT_VERSION
    # -- the report fields, all required and all non-empty ------------------
    design_title: str = Field(min_length=1, max_length=200)
    related_objectives: list[str] = Field(min_length=1, max_length=12)
    related_questions: list[str] = Field(min_length=1, max_length=16)
    research_contribution: str = Field(min_length=1, max_length=1000)
    research_limitation: str = Field(min_length=1, max_length=1000)
    # -- the technical proposal -------------------------------------------
    cause_conditions: list[CauseCondition] = Field(min_length=1, max_length=8)
    logical_operator: Literal['ALL', 'ANY'] = 'ALL'
    declared_dependencies: list[str] = Field(default_factory=list, max_length=16)
    routing_effects: list[RoutingEffect] = Field(min_length=1, max_length=8)
    source_references: list[str] = Field(default_factory=list, max_length=12)
    measurement_implications: str = Field(min_length=1, max_length=1000)
    scientific_uncertainties: str = Field(min_length=1, max_length=1000)

    @property
    def decision(self) -> str:
        """Derived, never stored. Keeps downstream code readable."""
        return 'PROPOSE'


class AbstainCandidate(StrictModel):
    """A reasoned abstention, and structurally nothing else.

    It has no ``cause_conditions``, no ``routing_effects`` and no
    ``declared_dependencies``. Under 1.1 an abstention that carried rules was
    refused at validation time (``RD_ABSTENTION_CARRIES_RULES``), which meant a
    reviewer could read the reason as a caveat on rules that were still present
    in the record. A type that cannot hold them makes that impossible rather
    than merely refused.
    """
    candidate_id: str = Field(pattern=r'^[A-Z0-9][A-Z0-9_-]{2,63}$')
    contract_version: Literal['p1-routing-design/1.2'] = CONTRACT_VERSION
    abstention_code: str = Field(pattern=r'^[A-Z][A-Z0-9_]{2,63}$')
    abstention_reason: str = Field(min_length=1, max_length=1000)
    related_objectives: list[str] = Field(default_factory=list, max_length=12)
    related_questions: list[str] = Field(default_factory=list, max_length=16)

    @property
    def decision(self) -> str:
        return 'ABSTAIN_NEEDS_REVIEW'

    # Empty by construction, so a caller may read them uniformly without the
    # type having to admit them in its schema.
    @property
    def cause_conditions(self) -> list:
        return []

    @property
    def routing_effects(self) -> list:
        return []

    @property
    def declared_dependencies(self) -> list:
        return []

    @property
    def design_title(self) -> str:
        return ''

    @property
    def research_contribution(self) -> str:
        return ''

    @property
    def research_limitation(self) -> str:
        return ''


#: Either answer. Used only as a type annotation; ``isinstance`` on the two
#: classes is what a caller should do when the distinction matters.
DesignCandidate = ProposeCandidate | AbstainCandidate


class RoutingDesignResponse(StrictModel):
    """The answer envelope: two lists, because the two answers differ in kind.

    Why two lists and not a discriminated union
    -------------------------------------------
    A union would express the same distinction, but it reaches the provider as
    ``anyOf``, and the gateway this evaluation uses has only been observed to
    enforce flat object schemas. A shape change that the transport might refuse
    would cost one of four remaining attempts to discover. Two lists keep the
    schema flat and put the distinction in the field name, which the model reads
    just as clearly.

    ``max_length=1`` on abstentions is deliberate: one reason covers a whole
    configuration. Several abstentions with different reasons is a proposal
    that has not decided what it is.
    """
    contract_version: Literal['p1-routing-design/1.2'] = CONTRACT_VERSION
    proposals: list[ProposeCandidate] = Field(default_factory=list, max_length=8)
    abstentions: list[AbstainCandidate] = Field(default_factory=list, max_length=1)

    @model_validator(mode='after')
    def _not_empty(self):
        """An answer must be one thing or the other.

        Only the empty case is refused. Both lists being populated is *not*
        refused here, because refusing at parse time would discard two readable
        answers in order to report one disagreement; the executor records that
        as a set-level defect and still inspects both. An empty envelope has
        nothing to inspect, so there is no reason to accept it.
        """
        if not self.proposals and not self.abstentions:
            raise ValueError('an answer must carry at least one proposal or one abstention')
        return self


#: The model's own schema is context-free: ``CauseCondition.fact`` is a string,
#: because the set of legal facts differs per configuration and a class is
#: defined once. That leaves the provider free to emit a fact id that does not
#: exist, which the backend then has to refuse after the call is paid for.
#:
#: ``BoundResponseSchema`` closes that gap at the transport instead of after it:
#: it hands the provider a copy of the same schema with ``fact`` narrowed to the
#: exact identifiers this packet supplied. Parsing still goes through the static
#: model, so nothing about validation depends on the binding having worked.
class ConfirmedPoolRoutingResponse(RoutingDesignResponse):
    """Whole-pool envelope; independent items need independent dispositions."""
    proposals: list[ProposeCandidate] = Field(default_factory=list, max_length=100)
    abstentions: list[AbstainCandidate] = Field(default_factory=list, max_length=100)


def confirmed_code_facts(context: DesignContext) -> dict:
    """Facts the pool compiler accepts: exact option codes and governed derivations.

    Derived facts are accepted only when an explicitly versioned context carries
    them in both ``derived_facts`` and ``facts``. No ordinary production context
    does; they never originate in model output.
    """
    supported={}
    for q in context.questions:
        token='Q_'+q.question_id.replace('v7:','').replace('-','').upper()
        for index,_code in enumerate(q.codes):
            fid=token+'_C'+str(index);spec=context.facts.get(fid)
            if (spec and spec.fact_id==fid and spec.kind=='BOOLEAN'
                    and spec.question_id==q.question_id):supported[fid]=spec
    for fid,row in sorted((getattr(context,'derived_facts',None) or {}).items()):
        spec=context.facts.get(fid)
        if (row.get('authority')=='SERVER_OWNED_DERIVED_FACT'
                and row.get('approval_ref')
                and spec and spec.fact_id==fid and spec.kind=='BOOLEAN'
                and spec.question_id==(row.get('question_id') or row.get('source_question_id'))):
            supported[fid]=spec
    return supported


def pool_compiler_defects(raw: dict, context: DesignContext) -> list[dict]:
    """Same supported subset at provider parsing, admission and compilation."""
    defects=[]
    def add(field):defects.append({'code':'AR_CONDITION_NOT_COMPILABLE','field':field,
        'detail':'Whole-pool execution supports ALL / ADMIT / IS_TRUE on exact option facts only',
        'kind':'SEMANTIC'})
    if not isinstance(raw,dict):
        add('candidate');return defects
    if raw.get('logical_operator','ALL')!='ALL':add('logical_operator')
    facts=confirmed_code_facts(context)
    for c in raw.get('cause_conditions') or []:
        if (not isinstance(c,dict) or c.get('fact') not in facts or c.get('operator')!='IS_TRUE'
            or c.get('values',[])!=[] or c.get('source_ref')!='GOVERNED:'+str(c.get('fact'))):add('cause_conditions')
    effects=raw.get('routing_effects') or []
    if len(effects)!=1 or any(not isinstance(e,dict) or e.get('effect')!='ADMIT' for e in effects):add('routing_effects')
    if len(raw.get('related_questions') or [])!=1:add('related_questions')
    elif len(effects)==1 and isinstance(effects[0],dict) and effects[0].get('question_id')!=raw['related_questions'][0]:
        add('routing_effects')
    return defects


class BoundResponseSchema:
    """A per-context view of ``RoutingDesignResponse`` for the provider payload.

    Deliberately not a new pydantic model. Building one with ``create_model``
    would duplicate every field and could drift from the class it mirrors; this
    narrows one property of the schema that is already generated from that
    class, and delegates validation straight back to it.
    """

    __name__ = 'RoutingDesignResponse'

    def __init__(self, context: DesignContext, *, executable_pool: bool = True):
        self._context=context
        self._executable_pool=executable_pool and any(q.origin=='CONFIRMED' for q in context.questions)
        self._model = (ConfirmedPoolRoutingResponse
                       if any(q.origin == 'CONFIRMED' for q in context.questions)
                       else RoutingDesignResponse)
        self._schema = _bind_fact_vocabulary(
            self._model.model_json_schema(), context)
        self._schema = _bind_compiler_scope(self._schema)
        if any(q.origin == 'CONFIRMED' for q in context.questions):
            ids=sorted(q.question_id for q in context.questions)
            for definition in self._schema.get('$defs',{}).values():
                props=definition.get('properties',{})
                if 'question_id' in props:props['question_id']['enum']=ids
                if 'related_questions' in props:
                    props['related_questions']['items']={'type':'string','enum':ids}
                    if 'abstention_code' in props:
                        props['related_questions'].update(minItems=1,maxItems=1)
        if self._executable_pool:
            allowed=sorted(confirmed_code_facts(context))
            for definition in self._schema.get('$defs',{}).values():
                props=definition.get('properties',{})
                if 'fact' in props:
                    props['fact']['enum']=allowed
                    props['operator']={'type':'string','const':'IS_TRUE'}
                    props['values'].update(maxItems=0)
                    props['source_ref']['enum']=['GOVERNED:'+f for f in allowed]
                if 'logical_operator' in props:
                    props['logical_operator']={'type':'string','const':'ALL','default':'ALL'}
                    props['related_questions'].update(minItems=1,maxItems=1)
                    props['routing_effects'].update(minItems=1,maxItems=1)
                if 'effect' in props:props['effect']={'type':'string','const':'ADMIT'}
            if not allowed:self._schema['properties']['proposals']['maxItems']=0
        self.fact_ids = tuple(sorted(confirmed_code_facts(context) if self._executable_pool else context.facts))

    def model_json_schema(self) -> dict:
        return copy.deepcopy(self._schema)

    def model_validate(self, parsed):
        result=self._model.model_validate(parsed)
        if self._executable_pool:
            for proposal in result.proposals:
                defects=pool_compiler_defects(proposal.model_dump(),self._context)
                if defects:raise WorkflowHeld(defects[0]['code'])
        return result


def _bind_compiler_scope(schema: dict) -> dict:
    """Narrow `effect` and `logical_operator` to what the compiler implements.

    The contract model admits `ADMIT`/`WITHHOLD` and `ALL`/`ANY`, which is the
    right general vocabulary for a routing design. `routing_design_compiler` only
    implements `ADMIT` and `ALL`, so a proposal using either alternative was
    structurally valid and then refused at compile time. That gap cost a real
    attempt: an answer that parses and validates should not be one the pipeline is
    guaranteed to reject.

    Narrowing the provider schema makes the unsupported values unemittable rather
    than merely inadmissible, which is the honest way to state a scope limit. The
    narrowing is applied only where the enum actually intersects the supported
    set, so a schema that does not carry these properties is left alone instead of
    being given an empty enum.
    """
    # Imported here rather than at module scope: the compiler is the authority for
    # what it can express, and a second copy of these two strings is exactly the
    # kind of duplicate that drifts.
    from sitewise.project1.routing_design_compiler import (
        ADMITTING_EFFECT, SUPPORTED_OPERATOR,
    )
    effects = (ADMITTING_EFFECT,)
    operators = (SUPPORTED_OPERATOR,)

    def narrow(props: dict, key: str, allowed: tuple[str, ...]) -> None:
        node = props.get(key)
        if not isinstance(node, dict):
            return
        values = node.get('enum')
        if not isinstance(values, list):
            return
        kept = [value for value in values if value in allowed]
        if kept:
            node['enum'] = kept

    targets = [schema.get('properties') or {}]
    targets.extend((definition or {}).get('properties') or {}
                   for definition in (schema.get('$defs') or {}).values())
    for props in targets:
        narrow(props, 'effect', effects)
        narrow(props, 'logical_operator', operators)
    return schema


def _bind_fact_vocabulary(schema: dict, context: DesignContext) -> dict:
    """Narrow ``CauseCondition.fact`` to the ids this context actually supplies.

    Walks ``$defs`` rather than assuming a key, because pydantic renames the
    definition when two classes share a name. A schema that does not contain the
    condition object is returned unchanged rather than silently half-bound — a
    binding that quietly does nothing is worse than none.
    """
    defs = schema.get('$defs') or {}
    for name, definition in defs.items():
        props = (definition or {}).get('properties') or {}
        fact = props.get('fact')
        if isinstance(fact, dict) and fact.get('type') == 'string':
            fact['enum'] = list(sorted(context.facts))
            return schema
    return schema


def response_schema_for(context: DesignContext) -> dict:
    """The bound schema as data, for a document or a test to inspect."""
    return BoundResponseSchema(context).model_json_schema()


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

def _check_values(condition: CauseCondition, spec: FactSpec) -> None:
    """An operator/value pair that cannot be satisfied is a refusal."""
    op, values = condition.operator, condition.values
    if spec.kind == 'BOOLEAN':
        if op not in ('IS_TRUE', 'IS_FALSE'):
            raise WorkflowHeld('RD_OPERATOR_VALUE_MISMATCH')
        if values:
            # ``IS_TRUE ['true']`` reads as a value test and would be compared as
            # the string 'true', which is not the boolean the fact carries.
            raise WorkflowHeld('RD_OPERATOR_VALUE_MISMATCH')
        return
    if op in ('IS_TRUE', 'IS_FALSE'):
        raise WorkflowHeld('RD_OPERATOR_VALUE_MISMATCH')
    if op in ('EQ', 'NE') and len(values) != 1:
        raise WorkflowHeld('RD_OPERATOR_VALUE_MISMATCH')
    if op in ('IN', 'NOT_IN') and len(values) < 1:
        # A set operator with no set is not a condition. One value is allowed:
        # ``IN ['X']`` is how a model naturally says "this one of the possible
        # answers", and refusing it would force a rewrite that changes nothing.
        raise WorkflowHeld('RD_OPERATOR_VALUE_MISMATCH')
    unknown = [v for v in values if v not in spec.domain]
    if unknown:
        raise WorkflowHeld('RD_VALUE_NOT_IN_DOMAIN')
    if op == 'IN' and set(values) >= set(spec.domain):
        # Every value the fact can take satisfies the condition, so it cannot
        # withhold anything. See ``RD_NO_MEANINGFUL_DEPENDENCY``.
        raise WorkflowHeld('RD_NO_MEANINGFUL_DEPENDENCY')


def _dependencies_of(conditions: list, context: DesignContext) -> set[str]:
    """The questions whose answers these conditions actually read.

    Derived from the facts, not from ``declared_dependencies``. The declaration
    is then compared against this set, which is what makes an under-declared
    dependency (a rule that secretly reads a question it never names) visible.
    """
    out = set()
    for condition in conditions:
        fact_id = getattr(condition, 'fact', None) or (
            condition.get('fact') if isinstance(condition, dict) else None)
        if fact_id is None:
            continue
        spec = context.facts.get(str(fact_id))
        if spec is not None and spec.question_id:
            out.add(spec.question_id)
    return out


# ---------------------------------------------------------------------------
# Reading a candidate without judging it
# ---------------------------------------------------------------------------

@dataclass
class _Read:
    """A candidate as it was actually written, with nothing filled in.

    Deliberately not a pydantic model. A strict model refuses the whole object
    when one field is empty, and that refusal is what hid five candidates'
    routing conditions behind a presentation error in round 1 and round 3. This
    reads what is present and leaves the judgement to ``inspect_candidate``.
    """
    candidate_id: str = ''
    kind: str = 'PROPOSE'
    design_title: str = ''
    related_objectives: list = field(default_factory=list)
    related_questions: list = field(default_factory=list)
    research_contribution: str = ''
    research_limitation: str = ''
    measurement_implications: str = ''
    scientific_uncertainties: str = ''
    cause_conditions: list = field(default_factory=list)
    logical_operator: str = 'ALL'
    declared_dependencies: list = field(default_factory=list)
    routing_effects: list = field(default_factory=list)
    source_references: list = field(default_factory=list)
    abstention_code: str = ''
    abstention_reason: str = ''


def _as_text(value) -> str:
    if value is None:
        return ''
    return value if isinstance(value, str) else str(value)


def _as_list(value) -> list:
    return list(value) if isinstance(value, (list, tuple)) else []


def read_candidate(raw: dict, kind: str | None = None) -> _Read:
    """Project a raw answer onto the fields it actually carries.

    ``kind`` is normally supplied by the caller, because the 1.2 envelope puts
    proposals and abstentions in different lists. It is inferred when absent, so
    a recorded 1.1 answer — which carried ``decision`` inline — can be replayed
    without being rewritten. Nothing is added: a field the answer omitted stays
    empty and is reported as a defect rather than filled in.
    """
    if not isinstance(raw, dict):
        return _Read(kind=kind or 'PROPOSE')
    if kind is None:
        if _as_text(raw.get('decision')).upper().startswith('ABSTAIN') or raw.get('abstention_code'):
            kind = 'ABSTAIN_NEEDS_REVIEW'
        else:
            kind = 'PROPOSE'
    return _Read(
        candidate_id=_as_text(raw.get('candidate_id')),
        kind=kind,
        design_title=_as_text(raw.get('design_title')),
        related_objectives=_as_list(raw.get('related_objectives')),
        related_questions=_as_list(raw.get('related_questions')),
        research_contribution=_as_text(raw.get('research_contribution')),
        research_limitation=_as_text(raw.get('research_limitation')),
        measurement_implications=_as_text(raw.get('measurement_implications')),
        scientific_uncertainties=_as_text(raw.get('scientific_uncertainties')),
        cause_conditions=_as_list(raw.get('cause_conditions')),
        logical_operator=_as_text(raw.get('logical_operator')) or 'ALL',
        declared_dependencies=[_as_text(x) for x in _as_list(raw.get('declared_dependencies'))],
        routing_effects=_as_list(raw.get('routing_effects')),
        source_references=[_as_text(x) for x in _as_list(raw.get('source_references'))],
        abstention_code=_as_text(raw.get('abstention_code')),
        abstention_reason=_as_text(raw.get('abstention_reason')),
    )


def source_ref_defect(ref: str, context: DesignContext) -> str | None:
    """Whether a citation names something the packet actually supplied.

    This is the fix for defect D-12. The old check was a regex, so
    ``GOVERNED:Q11`` passed the pattern while ``Q11`` was not a fact in the
    packet — the citation looked grounded and referred to nothing. A citation is
    now checked against the register it claims to cite:

    * ``GOVERNED:<FACT_ID>`` must be a key of ``context.facts``.
    * ``TEST-ONLY:<ID>`` must be a question or objective id in the context.
    * ``M2-…`` must be a declaration key the packet supplied. These packets
      carry no entrepreneur declaration, so this set is empty and every such
      citation is refused — which is correct: the model may only cite what it
      was given.
    """
    if not isinstance(ref, str) or not _SOURCE_REF.fullmatch(ref):
        return 'RD_SOURCE_REF_INVALID'
    if ref.startswith('GOVERNED:'):
        return None if ref.split(':', 1)[1] in context.facts else 'RD_SOURCE_REF_UNKNOWN'
    if ref.startswith('TEST-ONLY:'):
        token = ref.split(':', 1)[1]
        known = (context.test_stimulus_ids
                 or {q.question_id for q in context.questions}
                 | {o.objective_id for o in context.additional_objectives})
        return None if token in known else 'RD_SOURCE_REF_UNKNOWN'
    return None if ref in context.declaration_keys else 'RD_SOURCE_REF_UNKNOWN'


def _condition_defects(condition: dict, index: int, context: DesignContext) -> list[dict]:
    """Every problem with one condition, not just the first.

    A condition can be wrong in several independent ways at once — an unknown
    fact, a value outside its domain and an unresolvable citation — and
    reporting one of them would let the other two survive a repair.
    """
    out: list[dict] = []
    if not isinstance(condition, dict):
        return [{'code': 'RD_CONTRACT_INVALID', 'field': f'cause_conditions[{index}]',
                 'detail': 'condition is not an object', 'kind': 'STRUCTURAL'}]
    fact_id = _as_text(condition.get('fact'))
    operator = _as_text(condition.get('operator'))
    values = [_as_text(v) for v in _as_list(condition.get('values'))]
    ref = _as_text(condition.get('source_ref'))
    where = f'cause_conditions[{index}]'

    spec = context.facts.get(fact_id)
    if spec is None:
        out.append({'code': 'RD_UNKNOWN_FACT', 'field': f'{where}.fact',
                    'detail': f'{fact_id!r} is not a fact in this packet',
                    'kind': 'SEMANTIC'})
    if operator not in OPERATORS:
        out.append({'code': 'RD_OPERATOR_UNKNOWN', 'field': f'{where}.operator',
                    'detail': f'{operator!r} is not an operator this engine evaluates',
                    'kind': 'STRUCTURAL'})
    ref_code = source_ref_defect(ref, context)
    if ref_code:
        out.append({'code': ref_code, 'field': f'{where}.source_ref',
                    'detail': f'{ref!r} does not name something the packet supplied',
                    'kind': 'SEMANTIC'})
    if spec is not None and operator in OPERATORS:
        try:
            _check_values(CauseCondition(fact=fact_id, operator=operator,
                                         values=values, source_ref=ref or 'GOVERNED:X'),
                          spec)
        except WorkflowHeld as exc:
            out.append({'code': str(exc), 'field': where,
                        'detail': f'{fact_id} {operator} {values}',
                        'kind': 'SEMANTIC'})
        except ValueError:
            out.append({'code': 'RD_CONTRACT_INVALID', 'field': where,
                        'detail': 'condition does not fit the condition shape',
                        'kind': 'STRUCTURAL'})
    if spec is not None and fact_id in context.constant_facts:
        out.append({'code': 'RD_NO_MEANINGFUL_DEPENDENCY', 'field': f'{where}.fact',
                    'detail': f'{fact_id} cannot vary in this configuration',
                    'kind': 'SEMANTIC'})
    return out


def inspect_candidate(raw: dict, context: DesignContext,
                      kind: str | None = None) -> dict:
    """Every defect in one candidate, in one pass.

    The directive is explicit that an incomplete presentation must stay
    inadmissible *and* must not conceal the rest: "Do not let the first
    presentation-field refusal conceal unsupported dependencies, conflicting
    rules or incorrect measurement assumptions." So this returns a list, and
    ``admissible`` is true only when the list is empty.

    ``semantics`` is reported separately from ``defects`` because a reviewer
    needs to see what the rule *would* have done even when it may not be
    admitted. It is not a softer verdict — it is the same analysis, published.
    """
    read = read_candidate(raw, kind)
    defects: list[dict] = []

    if not read.candidate_id or not re.fullmatch(r'[A-Z0-9][A-Z0-9_-]{2,63}',
                                                 read.candidate_id):
        defects.append({'code': 'RD_CANDIDATE_ID_INVALID', 'field': 'candidate_id',
                        'detail': read.candidate_id, 'kind': 'STRUCTURAL'})

    # -- abstention: documented, and structurally incapable of carrying rules --
    if read.kind == 'ABSTAIN_NEEDS_REVIEW':
        if not read.abstention_code:
            defects.append({'code': 'RD_ABSTENTION_UNDOCUMENTED',
                            'field': 'abstention_code', 'detail': 'missing',
                            'kind': 'STRUCTURAL'})
        if not read.abstention_reason.strip():
            defects.append({'code': 'RD_ABSTENTION_UNDOCUMENTED',
                            'field': 'abstention_reason', 'detail': 'empty',
                            'kind': 'STRUCTURAL'})
        if read.cause_conditions or read.routing_effects:
            defects.append({'code': 'RD_ABSTENTION_CARRIES_RULES',
                            'field': 'cause_conditions',
                            'detail': 'an abstention must not carry a rule',
                            'kind': 'STRUCTURAL'})
        # Abstentions used to return before the question identity checks below.
        # They carry routing dispositions too and must name authoritative IDs.
        for question_id in read.related_questions:
            if not context.has_question(question_id):
                defects.append({'code':'RD_UNKNOWN_QUESTION','field':'related_questions',
                    'detail':question_id,'kind':'SEMANTIC'})
        if (any(q.origin=='CONFIRMED' for q in context.questions)
            and len(read.related_questions)!=1):
            defects.append({'code':'AR_QUESTION_DISPOSITION_CONFLICT','field':'related_questions',
                'detail':'Exactly one confirmed question per abstention is required','kind':'SEMANTIC'})
        return {'candidate_id': read.candidate_id, 'decision': read.kind,
                'defects': defects, 'admissible': not defects,
                'semantics': None, 'read': read}

    if any(q.origin=='CONFIRMED' for q in context.questions):
        defects.extend(pool_compiler_defects(raw,context))

    # -- presentation -------------------------------------------------------
    for name in ('design_title', 'research_contribution', 'research_limitation'):
        if not _as_text(getattr(read, name)).strip():
            defects.append({'code': 'RD_PRESENTATION_FIELDS_REQUIRED', 'field': name,
                            'detail': 'empty', 'kind': 'PRESENTATION'})
    for name in ('measurement_implications', 'scientific_uncertainties'):
        if not _as_text(getattr(read, name)).strip():
            defects.append({'code': 'RD_PRESENTATION_FIELDS_REQUIRED', 'field': name,
                            'detail': 'empty', 'kind': 'PRESENTATION'})

    # -- objectives and questions ------------------------------------------
    for objective_id in read.related_objectives:
        if not _OBJECTIVE_ID.fullmatch(objective_id):
            defects.append({'code': 'RD_UNKNOWN_OBJECTIVE', 'field': 'related_objectives',
                            'detail': objective_id, 'kind': 'SEMANTIC'})
        elif not context.has_objective(objective_id):
            defects.append({'code': 'RD_OBJECTIVE_NOT_ELIGIBLE',
                            'field': 'related_objectives', 'detail': objective_id,
                            'kind': 'SEMANTIC'})
    for question_id in read.related_questions:
        if not _QUESTION_ID.fullmatch(question_id) or not context.has_question(question_id):
            defects.append({'code': 'RD_UNKNOWN_QUESTION', 'field': 'related_questions',
                            'detail': question_id, 'kind': 'SEMANTIC'})

    # -- conditions ---------------------------------------------------------
    if not read.cause_conditions:
        defects.append({'code': 'RD_NO_MEANINGFUL_DEPENDENCY', 'field': 'cause_conditions',
                        'detail': 'a proposal needs at least one condition',
                        'kind': 'SEMANTIC'})
    for index, condition in enumerate(read.cause_conditions):
        defects.extend(_condition_defects(condition, index, context))
    if not read.routing_effects:
        defects.append({'code': 'RD_NO_MEANINGFUL_DEPENDENCY', 'field': 'routing_effects',
                        'detail': 'a proposal needs at least one effect',
                        'kind': 'SEMANTIC'})

    # -- dependency declarations -------------------------------------------
    derived = _dependencies_of(read.cause_conditions, context)
    declared = set(read.declared_dependencies)
    if derived - declared:
        defects.append({'code': 'RD_DEPENDENCY_UNDECLARED',
                        'field': 'declared_dependencies',
                        'detail': f'reads {sorted(derived - declared)} without declaring it',
                        'kind': 'SEMANTIC'})
    if declared - derived:
        defects.append({'code': 'RD_DEPENDENCY_OVERDECLARED',
                        'field': 'declared_dependencies',
                        'detail': f'declares {sorted(declared - derived)} without reading it',
                        'kind': 'SEMANTIC'})

    # -- effects ------------------------------------------------------------
    facts_read = {_as_text(c.get('fact')) for c in read.cause_conditions
                  if isinstance(c, dict)}
    for effect in read.routing_effects:
        if not isinstance(effect, dict):
            defects.append({'code': 'RD_CONTRACT_INVALID', 'field': 'routing_effects',
                            'detail': 'effect is not an object', 'kind': 'STRUCTURAL'})
            continue
        question_id = _as_text(effect.get('question_id'))
        if effect.get('effect') not in EFFECTS:
            defects.append({'code': 'RD_EFFECT_UNKNOWN', 'field': 'routing_effects',
                            'detail': _as_text(effect.get('effect')),
                            'kind': 'STRUCTURAL'})
        if not _QUESTION_ID.fullmatch(question_id) or not context.has_question(question_id):
            defects.append({'code': 'RD_UNKNOWN_QUESTION', 'field': 'routing_effects',
                            'detail': question_id, 'kind': 'SEMANTIC'})
            continue
        if question_id in declared:
            defects.append({'code': 'RD_SELF_DEPENDENCY', 'field': 'routing_effects',
                            'detail': question_id, 'kind': 'SEMANTIC'})
        if any(q == question_id and f in facts_read
               for (q, f) in context.governed_dependencies):
            defects.append({'code': 'RD_DUPLICATES_GOVERNED_RULE',
                            'field': 'routing_effects', 'detail': question_id,
                            'kind': 'SEMANTIC'})

    # -- free-standing citations -------------------------------------------
    for ref in read.source_references:
        code = source_ref_defect(ref, context)
        if code:
            defects.append({'code': code, 'field': 'source_references', 'detail': ref,
                            'kind': 'SEMANTIC'})

    return {'candidate_id': read.candidate_id, 'decision': read.kind,
            'defects': defects, 'admissible': not defects,
            'semantics': _semantics(read, context), 'read': read}


def _semantics(read: _Read, context: DesignContext) -> dict:
    """What the rule would do, independent of whether it may be admitted.

    Reported so a reviewer can see that a candidate refused on presentation is
    also semantically wrong, instead of assuming the presentation error was its
    only fault. It never influences ``admissible``.
    """
    facts = []
    for condition in read.cause_conditions:
        if isinstance(condition, dict):
            facts.append(_as_text(condition.get('fact')))
    unconditional = not facts
    return {
        'facts_read': facts,
        'logical_operator': read.logical_operator,
        'declared_dependencies': list(read.declared_dependencies),
        'derived_dependencies': sorted(_dependencies_of(read.cause_conditions, context)),
        'effects': [{'question_id': _as_text(e.get('question_id')),
                     'effect': _as_text(e.get('effect'))}
                    for e in read.routing_effects if isinstance(e, dict)],
        'is_unconditional': unconditional,
        'cites_unverifiable_source': any(
            source_ref_defect(_as_text(c.get('source_ref')), context)
            for c in read.cause_conditions if isinstance(c, dict)),
        'note': ('Semantic reading only. It does not make an inadmissible '
                 'candidate admissible and it is not a correctness score.'),
    }


def validate_design_candidate(raw: dict, context: DesignContext,
                              kind: str | None = None) -> DesignCandidate:
    """Admit a candidate only when it has no defect of any kind.

    Kept as a raising function for callers that want the old behaviour. The
    refusal code is the first defect in inspection order, so a caller that only
    logs one code sees the most structural one; ``inspect_candidate`` is what a
    reviewer should read.
    """
    report = inspect_candidate(raw, context, kind)
    if not report['admissible']:
        raise WorkflowHeld(report['defects'][0]['code'])
    read = report['read']
    if read.kind == 'ABSTAIN_NEEDS_REVIEW':
        return AbstainCandidate(
            candidate_id=read.candidate_id,
            abstention_code=read.abstention_code,
            abstention_reason=read.abstention_reason,
            related_objectives=[o for o in read.related_objectives],
            related_questions=[q for q in read.related_questions])
    return ProposeCandidate(
        candidate_id=read.candidate_id,
        design_title=read.design_title,
        related_objectives=list(read.related_objectives),
        related_questions=list(read.related_questions),
        research_contribution=read.research_contribution,
        research_limitation=read.research_limitation,
        cause_conditions=[CauseCondition(**c) for c in read.cause_conditions],
        logical_operator=read.logical_operator,
        declared_dependencies=list(read.declared_dependencies),
        routing_effects=[RoutingEffect(**e) for e in read.routing_effects],
        source_references=list(read.source_references),
        measurement_implications=read.measurement_implications,
        scientific_uncertainties=read.scientific_uncertainties)


# ---------------------------------------------------------------------------
# Cross-candidate evaluation
# ---------------------------------------------------------------------------

def _cycles(candidates: list[DesignCandidate], context: DesignContext) -> list[list[str]]:
    """Dependency cycles among the questions these candidates gate.

    Only questions that a candidate gates are considered: the fixed core is
    acyclic by construction, and a cycle that runs through a question no
    candidate touches cannot be introduced by a candidate.
    """
    gated = {e.question_id for c in candidates for e in c.routing_effects}
    edges: dict[str, set[str]] = {q: set() for q in gated}
    for candidate in candidates:
        for effect in candidate.routing_effects:
            edges.setdefault(effect.question_id, set()).update(
                set(candidate.declared_dependencies) & gated)
    found, state = [], {}

    def walk(node: str, stack: list[str]) -> None:
        state[node] = 'VISITING'
        stack.append(node)
        for nxt in sorted(edges.get(node, ())):
            if state.get(nxt) == 'VISITING':
                start = stack.index(nxt)
                found.append(stack[start:] + [nxt])
            elif nxt not in state:
                walk(nxt, stack)
        stack.pop()
        state[node] = 'DONE'

    for node in sorted(edges):
        if node not in state:
            walk(node, [])
    return found


def _conflicts(candidates: list[DesignCandidate]) -> list[dict]:
    """Opposite effects on the same question from the same conditions.

    Keyed on the *condition set*, not on the candidate: two proposals that read
    the same facts and reach opposite conclusions about one question are a
    contradiction a reader cannot resolve, so neither may be adopted until the
    disagreement is settled.
    """
    by_key: dict[tuple, dict] = {}
    for candidate in candidates:
        key_conditions = tuple(sorted(
            (c.fact, c.operator, tuple(sorted(c.values))) for c in candidate.cause_conditions))
        for effect in candidate.routing_effects:
            key = (effect.question_id, key_conditions)
            slot = by_key.setdefault(key, {'question_id': effect.question_id,
                                           'conditions': [list(c) for c in key_conditions],
                                           'effects': {}})
            slot['effects'].setdefault(effect.effect, []).append(candidate.candidate_id)
    out = []
    for slot in by_key.values():
        if len(slot['effects']) > 1:
            out.append(slot)
    return out


def evaluate_candidates(candidates: list[DesignCandidate],
                        context: DesignContext) -> dict:
    """Structural verdict for a set of candidates: cycles, conflicts, coverage.

    This is *not* the scientific or correctness verdict. It answers three narrow
    questions a reader must be able to check without re-deriving the graph:
    does any proposal depend on itself, do two proposals contradict each other,
    and does every additional question in the configuration get a rule.
    """
    cycles = _cycles(candidates, context)
    conflicts = _conflicts(candidates)
    gated = {e.question_id for c in candidates for e in c.routing_effects}
    additional = [q.question_id for q in context.questions if q.origin in ('TEST_ONLY','CONFIRMED')]
    independent={qid for c in candidates if c.decision=='ABSTAIN_NEEDS_REVIEW'
        and (not any(q.origin=='CONFIRMED' for q in context.questions) or c.abstention_code=='INDEPENDENT_QUESTION')
        for qid in c.related_questions}
    unruled = [q for q in additional if q not in gated and q not in independent]
    return {
        'configuration_id': context.configuration_id,
        'context_digest': context.digest(),
        'candidates': [c.candidate_id for c in candidates],
        'proposals': sum(1 for c in candidates if c.decision == 'PROPOSE'),
        'abstentions': sum(1 for c in candidates if c.decision == 'ABSTAIN_NEEDS_REVIEW'),
        'cycles': cycles,
        'conflicts': conflicts,
        'additional_questions': additional,
        'questions_without_a_rule': unruled,
        'structurally_sound': not cycles and not conflicts,
        'note': ('Structural soundness is not scientific acceptance and not '
                 'adoption authority. A conflict is a disagreement to settle, '
                 'not a defect in either candidate.'),
    }


# ---------------------------------------------------------------------------
# Report projection (Phase 7)
# ---------------------------------------------------------------------------

def project_design_card(candidate: DesignCandidate, context: DesignContext) -> dict:
    """The five fields the entrepreneur report may show, and nothing else.

    The full clause table, the fact vector and the coverage matrix are technical
    verification evidence and stay out of the ordinary report. This function is
    the boundary: what it returns is what may be rendered.
    """
    questions = [context.question(q) for q in candidate.related_questions
                 if context.has_question(q)]
    objectives = [o for o in candidate.related_objectives if context.has_objective(o)]
    return {
        'candidate_id': candidate.candidate_id,
        'design_title': candidate.design_title,
        'related_questions': [{'question_id': q.question_id, 'stem': q.stem,
                               'response_format': q.response_format} for q in questions],
        'related_objectives': objectives,
        'adaptive_rule': _rule_sentence(candidate, context),
        'research_contribution': candidate.research_contribution,
        'research_limitation': candidate.research_limitation,
        'status': 'PRETEST_CANDIDATE_NOT_ADOPTED',
        'fielding_authorized': False,
        'note': ('A design card describes a pretest proposal. It is not an '
                 'approved rule and it is not fielding authority.'),
    }


#: Plain wording for the governed answer codes a rule can test. A business
#: owner reads the design card, so ``SUBSTANTIVE_NONZERO`` cannot appear on it —
#: the same rule that keeps gate tokens off the respondent surface. An unknown
#: code is humanised rather than invented: the words change, the meaning does not.
VALUE_LABELS = {
    'ZERO': 'no purchases',
    'SUBSTANTIVE_NONZERO': 'at least one purchase',
    'ANSWERED_NON_SUBSTANTIVE': 'a non-specific answer',
    'REFUSED': 'a refusal to answer',
    'NOT_ANSWERED': 'no answer yet',
    'ELIGIBLE': 'eligible',
    'AREA_OUTSIDE': 'outside the area',
    'AREA_UNKNOWN': 'an unknown area',
    'SCREEN_INVALID': 'an invalid screen answer',
}


def _plain_value(code: str) -> str:
    return VALUE_LABELS.get(code, str(code).replace('_', ' ').lower())


def _plain_condition(condition: CauseCondition, context: DesignContext) -> str:
    spec = context.fact(condition.fact)
    label = spec.description or condition.fact
    if condition.operator == 'IS_TRUE':
        return label
    if condition.operator == 'IS_FALSE':
        return f'it is not the case that {label}'
    values = [_plain_value(v) for v in condition.values]
    if condition.operator == 'EQ':
        return f'{label} is {values[0]}'
    if condition.operator == 'NE':
        return f'{label} is not {values[0]}'
    if condition.operator == 'IN':
        return f'{label} is {_join(values)}'
    return f'{label} is none of {_join(values)}'


def _join(values: list[str]) -> str:
    if len(values) == 1:
        return values[0]
    return ', '.join(values[:-1]) + ' or ' + values[-1]


def _rule_sentence(candidate: DesignCandidate, context: DesignContext) -> str:
    """One sentence an owner can read, with no gate token and no raw code.

    "This question" is unambiguous because a card is about one question; naming
    it by id would put a technical identifier on a business surface, and naming
    it by stem would repeat the list directly above.
    """
    parts = [_plain_condition(c, context) for c in candidate.cause_conditions]
    joiner = ' and ' if candidate.logical_operator == 'ALL' else ' or '
    effect = candidate.routing_effects[0].effect if candidate.routing_effects else 'ADMIT'
    verb = 'is shown' if effect == 'ADMIT' else 'is not shown'
    return f'When {joiner.join(parts)}, this question {verb}.'


__all__ = [
    'ANSWER_FORMATS', 'AbstainCandidate', 'BoundResponseSchema', 'CONTRACT_VERSION',
    'EFFECTS', 'OPERATORS', 'PROMPT_VERSION', 'ProposeCandidate',
    'SUPERSEDED_CONTRACT_VERSIONS',
    'AdditionalObjective', 'CauseCondition', 'DesignCandidate', 'DesignContext',
    'DesignQuestion', 'FactSpec', 'RoutingDesignResponse', 'RoutingEffect',
    'evaluate_candidates', 'inspect_candidate', 'read_candidate',
    'response_schema_for', 'source_ref_defect',
    'VALUE_LABELS', 'project_design_card', 'validate_design_candidate',
]
