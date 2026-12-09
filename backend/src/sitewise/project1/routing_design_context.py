"""Build the context a routing-design proposal is evaluated against.

The context is derived, not declared
------------------------------------
Every fact, every domain and every already-governed dependency in a
``DesignContext`` is read out of artefacts that already exist:

* the sealed CUST03 contract — question codes, types, and the ``option_to_state_map``
  that decides what value a fact can take;
* the candidate routing policy ``candidate_c0c1_v1.json`` — ``item_show_gate``
  and ``gate.token_predicates``, which is where the facts each gate reads come
  from;
* the manifest for this configuration — ``q02_policy``, ``optional_context`` and
  the delivered stimulus set, which decide which facts can vary at all.

Nothing here is typed by hand, and nothing here is model output. That matters
because the value of the whole pretest rests on the reference being independent:
a context that a model could influence would make "the model agreed with the
reference" meaningless.

Why the domains matter (a real finding, not a theory)
----------------------------------------------------
``Q04_ANSWER`` is not a three-value fact. The contract's own
``option_to_state_map`` yields five:

    ZERO                      -> 'ZERO'
    ONE .. EIGHT_PLUS         -> 'SUBSTANTIVE_NONZERO'
    CANNOT_REMEMBER           -> 'ANSWERED_NON_SUBSTANTIVE'
    PREFER_NOT_TO_ANSWER      -> 'REFUSED'
    (no answer)               -> 'NOT_ANSWERED'

The 18/18 retest only ever exercised three of them. A rule written as
``Q04_ANSWER NE 'ZERO'`` therefore looks correct, passes every scenario in the
retest, and *admits* a question to a respondent who refused to answer. Deriving
the domain from the contract is what makes that visible; a hand-typed
three-value domain would have hidden it.
"""
from __future__ import annotations

from sitewise.project1 import routing_design_fixtures as F
from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.routing_design_contract import (
    AdditionalObjective, DesignContext, DesignQuestion, FactSpec,
)

#: Facts the router computes per item (``cq_runtime.route``). Listed here only
#: so a reader can see the complete set in one place; the *domains* below are
#: derived from the contract and the policy.
ROUTER_FACTS = (
    'Q01_SCREEN', 'Q01_COMPLETED', 'Q02_VISIBLE', 'Q04_ANSWER',
    'CONCEPT_READY', 'MENU_READY', 'OCCASION_READY', 'FEATURE_BANK_READY',
    'APPROVED_EXACT_OFFER_STIMULUS', 'OPTIONAL_CONTEXT_ENABLED',
)

#: Which stimulus each readiness fact is bound to. Mirrors
#: ``cq_release_builder.FACT_TO_STIMULUS``; asserted against it by a test.
FACT_TO_STIMULUS = {
    'CONCEPT_READY': 'concept',
    'MENU_READY': 'menu',
    'OCCASION_READY': 'occasion',
    'FEATURE_BANK_READY': 'features',
    'APPROVED_EXACT_OFFER_STIMULUS': 'offer',
}

FACT_DESCRIPTIONS = {
    'Q01_SCREEN': 'the area screen result',
    'Q01_COMPLETED': 'the area screen is answered',
    'Q02_VISIBLE': 'the visit-frequency question is shown under this policy',
    'Q04_ANSWER': ('the existing-cafe purchase-frequency answer: how many occasions '
                   'in the past 30 days the respondent bought food or drink from an '
                   'existing cafe, split into no purchases and at least one purchase'),
    'CONCEPT_READY': 'the confirmed concept card was delivered',
    'MENU_READY': 'the menu was delivered',
    'OCCASION_READY': 'the occasion card was delivered',
    'FEATURE_BANK_READY': 'the feature bank was delivered',
    'APPROVED_EXACT_OFFER_STIMULUS': 'the approved exact-price offer was delivered',
    'OPTIONAL_CONTEXT_ENABLED': 'the optional context block is enabled',
}


def _item(contract: dict, question_id: str) -> dict:
    for it in contract['items']:
        if it['id'] == question_id:
            return it
    raise KeyError(question_id)


def q01_screen_domain(contract: dict) -> tuple[str, ...]:
    """Every value ``Q01_SCREEN`` can take, from the contract's own rule.

    ``eligibility_effect`` names the terminal dispositions, and
    ``q01_screen()`` adds ``ELIGIBLE``, ``AREA_UNKNOWN`` and ``SCREEN_INVALID``
    for the affiliation-only, empty and unknown-code cases. Read from the
    contract so a new terminal code cannot be missed.
    """
    item = contract['items'][0]
    effect = item.get('eligibility_effect') or {}
    values = {'ELIGIBLE', 'AREA_UNKNOWN', 'SCREEN_INVALID'}
    for key, value in effect.items():
        if key in ('default', 'default_when_empty', 'note', 'unknown_code_policy',
                   'disposition_rule'):
            continue
        if isinstance(value, str) and value.isupper():
            values.add(value)
    return tuple(sorted(values))


def q04_answer_domain(contract: dict) -> tuple[str, ...]:
    """Every value ``Q04_ANSWER`` can take, from the contract's state map.

    ``route()`` maps ``ANSWERED_SUBSTANTIVE`` to ``ZERO``/``SUBSTANTIVE_NONZERO``
    by value, keeps every other state verbatim, and uses ``NOT_ANSWERED`` when
    there is no answer. Reproduced from those three facts rather than restated.
    """
    item = _item(contract, 'Q04')
    states = set((item.get('option_to_state_map') or {}).values())
    values = {'NOT_ANSWERED', 'ZERO', 'SUBSTANTIVE_NONZERO'}
    values |= {s for s in states if s != 'ANSWERED_SUBSTANTIVE'}
    return tuple(sorted(values))


def fact_registry(contract: dict) -> dict[str, FactSpec]:
    """The governed facts and their domains, derived."""
    out: dict[str, FactSpec] = {
        'Q01_SCREEN': FactSpec('Q01_SCREEN', 'ENUM', 'Q01',
                               q01_screen_domain(contract),
                               FACT_DESCRIPTIONS['Q01_SCREEN']),
        'Q01_COMPLETED': FactSpec('Q01_COMPLETED', 'BOOLEAN', 'Q01',
                                  description=FACT_DESCRIPTIONS['Q01_COMPLETED']),
        'Q02_VISIBLE': FactSpec('Q02_VISIBLE', 'BOOLEAN', 'Q02',
                                description=FACT_DESCRIPTIONS['Q02_VISIBLE']),
        'Q04_ANSWER': FactSpec('Q04_ANSWER', 'ENUM', 'Q04',
                               q04_answer_domain(contract),
                               FACT_DESCRIPTIONS['Q04_ANSWER']),
    }
    for fact, description in FACT_DESCRIPTIONS.items():
        if fact in out:
            continue
        out[fact] = FactSpec(fact, 'BOOLEAN', None, description=description)
    return out


def governed_dependencies(policy: dict, manifest: dict) -> frozenset[tuple[str, str]]:
    """``(question_id, fact_id)`` pairs the published gates already enforce.

    Read from ``gate.token_predicates`` through ``item_show_gate``. A proposal
    that re-states one of these changes nothing, so "it produced the expected
    outcome" would not be evidence of a contribution.
    """
    pairs = set()
    for question in manifest['questions']:
        token = policy['item_show_gate'].get(question['id'])
        body = (policy['gate']['token_predicates'].get(token) or {}) if token else {}
        for clause in body.get('clauses') or []:
            lhs = clause.get('lhs')
            if lhs:
                pairs.add((question['id'], str(lhs)))
    return frozenset(pairs)


def constant_facts(manifest: dict) -> frozenset[str]:
    """Facts this configuration instance cannot vary.

    A fact is constant when the manifest itself fixes it: an optional context
    block that is off can never be on inside this instance, a policy of
    ``UNDECIDED`` can never make ``Q02_VISIBLE`` true, and an undelivered
    stimulus can never make its readiness fact true. A rule conditioned only on
    such a fact cannot route anything, which is the "forced adaptive
    relationship" the directive forbids.
    """
    fixed = set()
    if not manifest.get('optional_context'):
        fixed.add('OPTIONAL_CONTEXT_ENABLED')
    if manifest.get('q02_policy') == 'UNDECIDED':
        fixed.add('Q02_VISIBLE')
    delivered = set(manifest.get('stimuli') or {})
    for fact, kind in FACT_TO_STIMULUS.items():
        if kind not in delivered:
            fixed.add(fact)
    return frozenset(fixed)


def build_context(configuration_id: str, *, contract: dict, policy: dict,
                  manifest: dict,
                  additional_objective_ids: tuple[str, ...] | None = None,
                  fixed_objectives: tuple[str, ...] = ('O1', 'O2', 'O3', 'O4', 'O5', 'O6'),
                  ) -> DesignContext:
    """Assemble the context for one configuration instance.

    ``additional_objective_ids`` narrows the configuration's own set so a
    scenario can model a *rejected* objective: the question then genuinely does
    not exist in the context, and a rule that names it is refused as naming an
    ineligible objective rather than being scored as wrong.

    Only the **selected** question of each objective is exposed, never the whole
    candidate bank. DD-186 caps an additional objective at one selected question,
    and a context that offered both candidates would let a proposal gate a
    question the configuration does not ask — a rule that validates against a
    context no respondent ever sees.
    """
    pairs = F.selections(configuration_id)
    if additional_objective_ids is not None:
        keep = set(additional_objective_ids)
        pairs = tuple((o, q) for o, q in pairs if o in keep)

    facts = fact_registry(contract)

    questions: list[DesignQuestion] = []
    for item in contract['items']:
        token = policy['item_show_gate'].get(item['id'])
        questions.append(DesignQuestion(
            question_id=item['id'],
            origin='FIXED',
            response_format=str(item['type']),
            stem=str((item.get('wording') or {}).get('EN') or item.get('stem') or item['id']),
            codes=tuple(item['codes']),
            # No verified question-to-objective mapping exists in this
            # repository (see PHASE1_RECONCILIATION.md, finding R-1), so no
            # edge is asserted here rather than inferred through a report
            # section that O4 and O6 do not even have.
            objective_ids=(),
            gate_token=token,
        ))

    objectives: list[AdditionalObjective] = []
    for objective_id, question_id in pairs:
        obj = F.objective(objective_id)
        objectives.append(AdditionalObjective(
            objective_id=obj.objective_id,
            objective_text=obj.objective_text,
            basis=F.DATA_CLASS,
            construct=obj.construct,
        ))
        q = F.question(question_id)
        questions.append(DesignQuestion(
            question_id=q.question_id,
            origin='TEST_ONLY',
            response_format=q.response_format,
            stem=q.stem,
            codes=q.codes,
            objective_ids=(obj.objective_id,),
        ))
        # A test-only question's own answer is deliberately NOT registered as a
        # fact.
        #
        # `cq_runtime.route()` computes exactly ten facts and none of them is
        # `<question>_ANSWER` for a Section B question: the interpreter has no
        # producer for it. Registering it made it *citable*, because the bound
        # response schema narrows `fact` to this packet's ids -- so a model could
        # propose a rule on it, pass structural validation, and still be
        # uncompilable (`RD_RULE_CONDITION_FACT_NOT_A_RUNTIME_FACT`). CL-04 did
        # exactly that with `TESTQ-A1-1_ANSWER`.
        #
        # The question itself stays in `questions` with its option codes, so the
        # model still knows what the question asks and how it is answered. That is
        # research context. Only the *executable predicate input* is withdrawn.
        # A question that is genuinely gated by an earlier answer would need the
        # runtime to produce that fact first; that is a deferred capability, not
        # something the packet may assert on the runtime's behalf.

    # The packet's executable vocabulary must be a subset of what the runtime
    # computes. This is the invariant the CL-04 mismatch violated, so it is
    # enforced here rather than left to review.
    from sitewise.domain.cq_runtime import FACTS as _RUNTIME_FACTS
    unsupported = sorted(set(facts) - set(_RUNTIME_FACTS))
    if unsupported:
        raise WorkflowHeld('RD_CONTEXT_FACT_NOT_EXECUTABLE')

    return DesignContext(
        configuration_id=configuration_id,
        fixed_objectives=fixed_objectives,
        additional_objectives=tuple(objectives),
        questions=tuple(questions),
        facts=facts,
        governed_dependencies=governed_dependencies(policy, manifest),
        constant_facts=constant_facts(manifest),
        notes=[
            'Fixed questions carry no objective edge: no verified question-to-'
            'objective mapping exists in this repository.',
            'Test-only questions expose their option codes only; no semantic '
            'answer class is derived for them.',
        ],
    )


__all__ = [
    'FACT_DESCRIPTIONS', 'FACT_TO_STIMULUS', 'ROUTER_FACTS', 'build_context',
    'constant_facts', 'fact_registry', 'governed_dependencies', 'q01_screen_domain',
    'q04_answer_domain',
]


#: The one naming rule for confirmed-pool question tokens. Every producer
#: (:func:`build_confirmed_pool_context`) and every read-only consumer (the
#: adaptive design cards' pattern evidence) must derive the token through this
#: function so the two can never disagree about what a stored condition fact
#: refers to.
def question_fact_token(question_id: str) -> str:
    return 'Q_' + str(question_id).replace('v7:', '').replace('-', '').upper()


def parse_option_fact(fact: str) -> tuple[str, int] | None:
    """Split a stored condition fact into ``(question token, option index)``.

    Returns ``None`` for facts that are not answer-option facts (governed
    derived Boolean facts and the fixed legacy facts). Parsing only — the
    caller supplies the codebook that gives the index a code.
    """
    text = str(fact)
    if '_C' not in text:
        return None
    head, _, tail = text.rpartition('_C')
    if not head:
        return None
    try:
        return head, int(tail)
    except ValueError:
        return None


def build_confirmed_pool_context(pool: dict, derived_facts=()) -> DesignContext:
    """All and only current owner-confirmed questions; no fixture bank or slicing.

    ``derived_facts`` is an optional list of server-owned governed Boolean fact
    definitions. It is never inferred from questions, answers or model output;
    an empty list keeps every historical pool context unchanged.
    """
    from sitewise.project1.contracts import digest
    from sitewise.project1.objective_identity import catalogue_identity,ADDITIONAL_IDS,additional_definitions,ObjectiveIdentityError
    from sitewise.services.confirmed_question_pool import enforce_maximum
    if pool.get('contract')!='sitewise-confirmed-question-pool/1':
        raise WorkflowHeld('RD_CONFIRMED_POOL_REQUIRED')
    if not pool.get('questions'): raise WorkflowHeld('RD_CONFIRMED_POOL_EMPTY')
    enforce_maximum(pool['questions'], stage='ADAPTIVE_ROUTING_CONTEXT_BUILD')
    questions=[];facts={};seen=set()
    for item in pool['questions']:
        qid=str(item.get('candidate_id') or '')
        if not qid or qid in seen or item.get('accepted_for_questionnaire') is not True or item.get('selection_confirmed') is not True:
            raise WorkflowHeld('RD_POOL_QUESTION_NOT_CONFIRMED')
        seen.add(qid)
        body=item.get('v7_question')
        if not body:
            raise WorkflowHeld('RD_POOL_QUESTION_VERSION_ADAPTER_REQUIRED')
        version=digest(body);codes=tuple(o['code'] for o in body['options'])
        if len(set(codes))!=len(codes): raise WorkflowHeld('RD_POOL_CODEBOOK_INVALID')
        try:
            objective=catalogue_identity(item['objective_id'])
        except ObjectiveIdentityError as exc:
            raise WorkflowHeld(exc.code) from None
        rules=dict(body['measurement_rules'])
        plan=item.get('server_owned_plan')
        if isinstance(plan,dict) and plan.get('measurement_role'):
            # Server-owned planning metadata, projected under the names the
            # adaptive application contract reads. These values come from the
            # planner row persisted with the run; they are never inferred from
            # the generated question text.
            rules.setdefault('target_population',plan.get('target_population'))
            rules.setdefault('planned_construct',plan.get('construct'))
            rules['planned_measurement_role']=plan['measurement_role']
            rules.setdefault('applicability',plan.get('applicability'))
            rules.setdefault('evidence_tier',plan.get('evidence_tier'))
            rules['planned_approval_ref']=plan.get('approval_ref')
            rules['planned_prerequisites']=list(plan.get('applicability_prerequisites') or ())
        questions.append(DesignQuestion(qid,'CONFIRMED',body['response_format'],body['stem'],codes,
            (objective,),question_version=version,measurement_specification={
                'rules':rules,'question_purpose':body.get('question_purpose'),
                'obligation':body.get('obligation'),
                'legacy_measurement':(body.get('legacy_candidate') or {}).get('fixed_measurement'),
                'options':body['options'],'selection_limits':[
                    body.get('min_selections'),body.get('max_selections')]}))
        token = question_fact_token(qid)
        facts[token+'_ANSWERED']=FactSpec(token+'_ANSWERED','BOOLEAN',qid,description='A valid accepted answer exists for this exact question version.')
        for index,code in enumerate(codes):
            fid=token+'_C'+str(index)
            facts[fid]=FactSpec(fid,'BOOLEAN',qid,description='Accepted answer contains code '+code)
    context_digest='POOL:'+digest({'assessment_id':pool['assessment_id'],
        'confirmation_id':pool['confirmation_id'],'revision':pool['assessment_revision'],
        'context':pool['context_packet_hash'],'questions':[q.as_dict() for q in questions]})
    governed={}
    if derived_facts:
        from sitewise.project1.derived_applicability_facts import (
            DerivedBooleanFact, context_spec, governed_record, validate_fact,
        )
        by_id={q.question_id:q for q in questions}
        for raw in derived_facts:
            fact=raw if isinstance(raw,DerivedBooleanFact) else DerivedBooleanFact(**raw)
            source=by_id.get(fact.source_question_id)
            if source is None:
                raise WorkflowHeld('AR_DERIVED_FACT_SOURCE_QUESTION_UNKNOWN')
            fact=validate_fact(fact,{'question_id':source.question_id,'codes':list(source.codes)})
            record=governed_record(fact,pool_fingerprint=context_digest)
            governed[fact.fact_id]=record
            spec=context_spec(fact)
            facts[fact.fact_id]=FactSpec(spec['fact_id'],spec['kind'],spec['question_id'],
                tuple(spec['domain']),spec['description'])
    return DesignContext(context_digest,
        ('O01','O02','O03','O04','O05','O06'),
        tuple(AdditionalObjective(oid,additional_definitions()[oid]['definition'],
            'OWNER_CONFIRMED_POOL_CATALOGUE_OBJECTIVE',additional_definitions()[oid]['definition'])
            for oid in sorted({oid for q in questions for oid in q.objective_ids if oid in ADDITIONAL_IDS})),
        tuple(questions),facts,derived_facts=governed,
        notes=['Entire confirmed pool; multiple questions per objective; no fixed fallback coverage.'])


def confirmed_answer_facts(context: DesignContext, answers: dict[str,list[str]]) -> dict:
    """Version-pinned caller supplies accepted answers only, never presentations."""
    values={}
    for question in context.questions:
        chosen=answers.get(question.question_id)
        if chosen is not None and (not chosen or len(chosen)!=len(set(chosen)) or not set(chosen)<=set(question.codes)):
            raise WorkflowHeld('RD_DYNAMIC_ANSWER_CODE_INVALID')
        token=question_fact_token(question.question_id)
        values[token+'_ANSWERED']=chosen is not None
        for i,code in enumerate(question.codes):
            values[token+'_C'+str(i)]=None if chosen is None else code in chosen
    return values
