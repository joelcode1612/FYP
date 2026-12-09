"""QG V7 draft 02 candidate contract. No dispatch, database writes or fielding.

The server adapter supplies this envelope only after ownership, confirmation,
source fingerprint and current-revision checks. It is never an HTTP request DTO.
Legacy QG contracts, retry ledgers and cardinality policies remain unchanged.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, model_validator

from sitewise.project1.contracts import StrictModel, WorkflowHeld, digest

VERSION = 'qg-v7-draft-02'
PROMPT_KEY = 'QG_V7_DRAFT_02_CANDIDATE'
PERMANENT = frozenset(f'O{i:02}' for i in range(1, 7))
BACKLOG = frozenset(f'AO{i:02}' for i in range(4, 8))


class Binding(StrictModel):
    assessment_id: str = Field(min_length=1)
    confirmation_id: str = Field(min_length=1)
    revision: int = Field(ge=1)
    bcb_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')
    instrument_id: str = Field(min_length=1)
    instrument_version: str = Field(min_length=1)
    bank_fingerprint: str = Field(pattern=r'^[a-f0-9]{64}$')


class Fact(StrictModel):
    source_ref: str = Field(min_length=1)
    value: str = Field(min_length=1)


class Offer(StrictModel):
    product: Fact | None = None
    portion: Fact | None = None
    price: Fact | None = None
    service: Fact | None = None
    charges: Fact | None = None

    def missing(self) -> list[str]:
        return [key for key in type(self).model_fields if getattr(self, key) is None]


class Option(StrictModel):
    code: str = Field(pattern=r'^[A-Z][A-Z0-9_]{0,63}$')
    label: str = Field(min_length=1, max_length=500)
    exclusive: bool


class Applicability(StrictModel):
    question_ref: str = Field(min_length=1)
    selected_codes: list[str] = Field(min_length=1)


class QuestionBody(StrictModel):
    stem: str = Field(min_length=1)
    options: list[Option] = Field(min_length=0)
    min_selections: int = Field(ge=0)
    max_selections: int = Field(ge=1)
    applicability: list[Applicability]
    measurement_requirements: list[str]
    source_refs: list[str] = Field(min_length=1)
    #: Integration correction, 2026-12-01. The active fixed instrument (M2V2)
    #: contains seven COMPOSITE items that are answered in the entrepreneur's own
    #: words and therefore declare no response options. Refusing them would have
    #: excluded more than a third of the real bank from coverage evaluation, so
    #: their constructs would look uncovered and V7 would draft duplicates of
    #: questions that already exist. An open-ended *existing* question is carried
    #: with no options and is still evaluated; a *generated* question must have
    #: at least two options, because a draft with no closed response cannot be
    #: fielded or measured.
    open_ended: bool = False

    @model_validator(mode='after')
    def choices(self):
        codes = [o.code for o in self.options]
        if self.open_ended:
            if codes or self.min_selections != 0:
                raise ValueError('open-ended question must declare no options')
            return self
        if len(codes) < 2:
            raise ValueError('a closed question needs at least two options')
        if len(codes) != len(set(codes)) or not self.min_selections <= self.max_selections <= len(codes):
            raise ValueError('invalid option codes or selection bounds')
        if len({o.label.strip().casefold() for o in self.options}) != len(codes):
            raise ValueError('duplicate option labels')
        return self


class ExistingQuestion(QuestionBody):
    question_id: str = Field(min_length=1)


class Objective(StrictModel):
    objective_id: str = Field(pattern=r'^(?:O0[1-6]|AO0[1-7])$')
    name: str = Field(min_length=1)
    construct_name: str = Field(alias='construct', min_length=1)
    version: str = Field(min_length=1)
    relevance: Literal['RELEVANT', 'NOT_RELEVANT', 'UNCERTAIN']
    justification_decision: Literal['PERMANENT', 'APPROVED', 'REJECTED', 'PENDING', 'HELD']
    objective_authorized: bool
    separately_authorized: bool
    applicability_revalidated: bool
    measurement_ready: bool
    exact_offer_required: bool
    #: Purpose-specific readiness, policy ``qg-v7-purpose-readiness-1``.
    #:
    #: VALIDATION and EXPLORATION are distinct measurement intents. A single
    #: boolean conflated them, which held O03 entirely whenever its exact-offer
    #: stimulus was absent even though a pricing-exploration construct was
    #: legitimately available. Defaults keep historical inputs readable and mean
    #: "no separate exploration construct".
    exploration_ready: bool = False
    #: Requirements an EXPLORATION question may claim on this objective. Never
    #: a substitute for ``measurement_requirements``: a question that claims one
    #: of these can never discharge the exact-offer obligation.
    exploration_requirements: list[str] = Field(default_factory=list)
    measurement_requirements: list[str] = Field(min_length=1)
    source_refs: list[str] = Field(min_length=1)
    bp_findings: list[str]
    decision_ref: str | None
    # Optional additions keep historical V7 inputs readable.
    measurement_basis: Literal['PROPOSED_NOT_CONFIRMED', 'APPROVED_SPECIFICATION'] = 'PROPOSED_NOT_CONFIRMED'
    approved_measurement: dict | None = None
    authorization_provenance: dict = Field(default_factory=dict)

    def eligible(self) -> bool:
        return (self.relevance == 'RELEVANT' and self.objective_authorized
                and self.applicability_revalidated
                and ((self.objective_id in PERMANENT and self.justification_decision == 'PERMANENT')
                     or (self.objective_id not in PERMANENT and self.justification_decision == 'APPROVED'
                         and bool(self.decision_ref)))
                and (self.objective_id not in BACKLOG or self.separately_authorized))

    def ready_for(self, purpose: str | None) -> bool:
        """Whether the stimulus for *this purpose* exists.

        ``None`` is a historical question that declared no purpose; it keeps the
        validation verdict it was drafted under. An EXPLORATION question is
        judged only by the exploration construct, so a missing exact offer
        cannot block it — and its presence cannot unblock validation.
        """
        if purpose == 'EXPLORATION':
            return self.exploration_ready
        return self.measurement_ready


class Policy(StrictModel):
    # Explicit operational policy; these are question counts, never attempts.
    candidate_pool_cap: int = Field(ge=0)
    respondent_exposure_cap: int = Field(ge=1)
    allowed_obligations: list[Literal['OPTIONAL', 'REQUIRED', 'CONDITIONAL_REQUIRED']]
    policy_ref: str = Field(min_length=1)
    #: The quantity the caller asked for, or ``None`` when no quantity was
    #: requested. This is a *request*, not a ceiling: ``candidate_pool_cap``
    #: still bounds the pool, and a shortfall is reported rather than padded.
    #: It is carried in the envelope so the model sees the same number the
    #: caller set, instead of having to infer it from prompt prose.
    requested_count: int | None = Field(default=None, ge=0)
    #: Objectives the caller asked to generate for. Empty means "every eligible
    #: objective". A non-empty list narrows the *coverage scope* to the
    #: intersection with the eligible set, so selecting O03 cannot silently
    #: suppress an objective the caller did not name, and cannot widen authority
    #: either: selection never makes an ineligible objective eligible.
    selected_objective_ids: list[str] = Field(default_factory=list)


def bank_digest(questions) -> str:
    """Fingerprint of the fixed bank, stable across additive contract fields.

    ``exclude_defaults`` keeps the digest of a coded question identical to what
    it was before ``open_ended`` existed, so a bank fingerprint recorded by an
    earlier run still verifies. A field that changes the question's identity
    (``open_ended=True``) is not a default and therefore does change the digest,
    which is correct: an open-ended item is a different item.
    """
    return digest([q.model_dump(mode='json', exclude_defaults=True)
                   if hasattr(q, 'model_dump') else q for q in questions])


class Input(StrictModel):
    contract_version: Literal['qg-v7-draft-02']
    binding: Binding
    confirmed_bcb: list[Fact]
    offer: Offer
    objectives: list[Objective] = Field(min_length=6)
    existing_questions: list[ExistingQuestion] = Field(min_length=1)
    permitted_source_refs: list[str] = Field(min_length=1)
    policy: Policy
    business_conflicts: list[dict] = Field(default_factory=list)
    business_uncertainties: dict = Field(default_factory=dict)

    @model_validator(mode='after')
    def integrity(self):
        ids = [o.objective_id for o in self.objectives]
        qids = [q.question_id for q in self.existing_questions]
        if len(ids) != len(set(ids)) or not PERMANENT <= set(ids) or len(qids) != len(set(qids)):
            raise ValueError('missing permanent objectives or duplicate identities')
        if bank_digest(self.existing_questions) != self.binding.bank_fingerprint:
            raise ValueError('bank fingerprint mismatch')
        refs = set(self.permitted_source_refs)
        used = [f.source_ref for f in self.confirmed_bcb]
        used += [getattr(self.offer, k).source_ref for k in type(self.offer).model_fields if getattr(self.offer, k)]
        used += [r for o in self.objectives for r in o.source_refs]
        used += [r for q in self.existing_questions for r in q.source_refs]
        used += [r for conflict in self.business_conflicts for r in conflict.get('source_refs', [])]
        if not set(used) <= refs or self.policy.policy_ref not in refs:
            raise ValueError('unpermitted input source')
        bank = {q.question_id:q for q in self.existing_questions}
        for question in self.existing_questions:
            for condition in question.applicability:
                if condition.question_ref not in bank or condition.question_ref == question.question_id:
                    raise ValueError('invalid fixed question prerequisite')
                if not set(condition.selected_codes) <= {o.code for o in bank[condition.question_ref].options}:
                    raise ValueError('invalid fixed question prerequisite code')
        return self


class QuestionEvaluation(StrictModel):
    question_id: str
    objective_ids: list[str]
    assessment: Literal['ADEQUATE', 'PARTIAL', 'ABSENT', 'UNCERTAIN']
    evidence: str = Field(min_length=1)
    weaknesses: list[str]
    source_refs: list[str] = Field(min_length=1)


class Coverage(StrictModel):
    objective_id: str
    status: Literal['ADEQUATE', 'PARTIAL', 'ABSENT', 'UNCERTAIN']
    existing_question_ids: list[str]
    covered_requirements: list[str]
    missing_requirements: list[str]
    evidence: str = Field(min_length=1)
    source_refs: list[str] = Field(min_length=1)


class Gap(StrictModel):
    objective_id: str
    kind: Literal['MEASUREMENT_GAP', 'MISSING_CUSTOMER_EVIDENCE', 'MISSING_BUSINESS_STIMULUS']
    requirement: str = Field(min_length=1)
    source_refs: list[str] = Field(min_length=1)


class MeasurementRules(StrictModel):
    construct_name: str = Field(alias='construct', min_length=1)
    population: str = Field(min_length=1)
    reference_period: str | None
    denominator_codes: list[str] = Field(min_length=1)
    non_substantive_codes: list[str]
    interpretation: str = Field(min_length=1)


class GeneratedOption(Option):
    basis: Literal['CONFIRMED', 'HYPOTHETICAL', 'RESPONSE'] | None = None


class GeneratedQuestion(QuestionBody):
    legacy_candidate: dict | None = None
    measurement_intent_id: str | None = None
    measurement_role: str | None = None
    # Server-owned plan snapshot for this one measurement: role, construct,
    # population, applicability and any applicability prerequisite. Persisted so
    # the confirmed pool and the adaptive routing context read the plan the
    # planner actually dispatched, instead of re-deriving it from question text.
    declared_measurement_plan: dict | None = None
    restored_decision_id: str | None = None
    options: list[GeneratedOption] = Field(min_length=2)
    temp_key: str = Field(pattern=r'^TMP_[A-Z0-9_]{1,48}$')
    objective_id: str
    measurement_purpose: str = Field(min_length=1)
    rationale: str = Field(min_length=1)
    obligation: Literal['OPTIONAL', 'REQUIRED', 'CONDITIONAL_REQUIRED']
    limitations: list[str] = Field(min_length=1)
    response_format: Literal['SINGLE_CHOICE', 'MULTIPLE_CHOICE', 'ORDERED_SCALE']
    measurement_rules: MeasurementRules
    question_purpose: Literal['VALIDATION', 'EXPLORATION'] | None = None
    business_anchor: Fact | None = None

    @model_validator(mode='after')
    def fieldable(self):
        # The open-ended allowance exists only so the real fixed bank can be
        # evaluated. A drafted question is a measurement instrument and must
        # carry closed response options.
        if self.open_ended:
            raise ValueError('a generated question cannot be open-ended')
        return self


class Unresolved(StrictModel):
    objective_id: str
    reason: Literal['UNCERTAIN', 'REFUSED', 'SKIPPED', 'MISSING_STIMULUS', 'HUMAN_REVIEW', 'POLICY_HOLD']
    requirement: str = Field(min_length=1)


class Output(StrictModel):
    contract_version: Literal['qg-v7-draft-02']
    question_evaluations: list[QuestionEvaluation]
    objective_coverage: list[Coverage]
    measurement_gaps: list[Gap]
    generated_questions: list[GeneratedQuestion]
    unresolved_requirements: list[Unresolved]


def validate_output(source: Input, output: Output) -> Output:
    """Structural integrity only. Semantic and scientific review remains mandatory."""
    def check(ok, code):
        if not ok:
            raise WorkflowHeld('QG_V7_' + code)

    questions = {q.question_id: q for q in source.existing_questions}
    objectives = {o.objective_id: o for o in source.objectives}
    eligible = {k: o for k, o in objectives.items() if o.eligible()}
    # A caller may name the objectives to generate for. Selection narrows the
    # scope to the intersection with the eligible set: it can never make an
    # unauthorized objective eligible, and an unknown id is a refusal rather
    # than a silently ignored request.
    selected = list(source.policy.selected_objective_ids)
    if selected:
        check(len(selected) == len(set(selected)), 'SELECTION_DUPLICATE')
        check(set(selected) <= set(objectives), 'SELECTION_UNKNOWN_OBJECTIVE')
        scope = {k: v for k, v in eligible.items() if k in set(selected)}
        check(bool(scope), 'SELECTION_NOT_ELIGIBLE')
    else:
        scope = eligible
    evaluations = [e.question_id for e in output.question_evaluations]
    check(len(evaluations) == len(set(evaluations)) and set(evaluations) == set(questions), 'EVALUATE_EVERY_EXISTING')
    coverage = {c.objective_id: c for c in output.objective_coverage}
    check(len(coverage) == len(output.objective_coverage) and set(coverage) == set(scope), 'COVERAGE_SCOPE')
    refs = set(source.permitted_source_refs)
    for row in [*output.question_evaluations, *output.objective_coverage, *output.measurement_gaps, *output.generated_questions]:
        check(set(row.source_refs) <= refs, 'SOURCE_REF')
    for e in output.question_evaluations:
        check(set(e.objective_ids) <= set(scope), 'EVALUATION_OBJECTIVE')
    for c in output.objective_coverage:
        check(set(c.existing_question_ids) <= set(questions), 'EXISTING_REFERENCE')
        requirements = set(scope[c.objective_id].measurement_requirements)
        check(set(c.covered_requirements).isdisjoint(c.missing_requirements)
              and set(c.covered_requirements + c.missing_requirements) == requirements, 'REQUIREMENT_PARTITION')
        if c.status == 'ADEQUATE':
            check(bool(c.existing_question_ids) and not c.missing_requirements, 'ADEQUATE_EVIDENCE')
        if c.status == 'ABSENT':
            check(not c.covered_requirements, 'ABSENT_CONFLICT')
        if c.status == 'UNCERTAIN':
            check(any(u.objective_id == c.objective_id for u in output.unresolved_requirements), 'UNCERTAIN_HOLD')
    for row in [*output.measurement_gaps, *output.unresolved_requirements]:
        check(row.objective_id in scope, 'GAP_SCOPE')
    generated = output.generated_questions
    check(len(generated) <= source.policy.candidate_pool_cap, 'POOL_CAP')
    # The requested count is a target, not a licence to pad: it bounds the answer
    # and a shortfall is reported through ``unresolved_requirements`` rather than
    # being filled with filler questions.
    requested = source.policy.requested_count
    check(requested is None or len(generated) <= requested, 'REQUESTED_COUNT_EXCEEDED')
    keys = [q.temp_key for q in generated]
    check(len(keys) == len(set(keys)) and not set(keys) & set(questions), 'TEMP_KEYS')
    available = dict(questions)
    stems = {re.sub(r'\W+', '', q.stem.casefold()) for q in questions.values()}
    purposes = set()
    facts = ' '.join(f.value for f in source.confirmed_bcb)
    facts += ' ' + ' '.join(getattr(source.offer, k).value for k in type(source.offer).model_fields if getattr(source.offer, k))
    numbers = set(re.findall(r'\d+(?:\.\d+)?', facts))
    for q in generated:
        check(q.objective_id in scope, 'OBJECTIVE_AUTHORIZATION')
        o = scope[q.objective_id]
        codes = {v.code for v in q.options}
        rules = q.measurement_rules
        if source.policy.policy_ref == 'qg-v7/grounded-exploration/1':
            validate_question_grounding(source, q, o)
        check(set(rules.denominator_codes) <= codes and set(rules.non_substantive_codes) <= codes
              and set(rules.denominator_codes).isdisjoint(rules.non_substantive_codes), 'MEASUREMENT_CODES')
        check(q.response_format == 'MULTIPLE_CHOICE' or q.max_selections == 1, 'RESPONSE_FORMAT_BOUNDS')
        if o.approved_measurement:
            check(q.response_format == o.approved_measurement['requested_format'], 'APPROVED_MEASUREMENT_FORMAT')
            check(rules.construct_name == o.approved_measurement['approved_construct']
                  and rules.population == o.approved_measurement['approved_population'], 'APPROVED_MEASUREMENT_SCOPE')
        from sitewise.project1.qg_contract import prohibited_claim_findings
        check(not any(not f['negated'] for f in prohibited_claim_findings(q.stem + ' ' + rules.interpretation)), 'PROHIBITED_CLAIM')
        check(not any(u.objective_id == q.objective_id and u.reason in ('REFUSED', 'SKIPPED', 'POLICY_HOLD', 'UNCERTAIN')
                      for u in output.unresolved_requirements), 'UNRESOLVED_HOLD')
        check(o.ready_for(q.question_purpose) and coverage[q.objective_id].status in ('PARTIAL', 'ABSENT'), 'GENERATION_READINESS')
        # The exact-offer obligation binds the VALIDATION construct only. An
        # EXPLORATION question is explicitly about what cannot yet be stated as
        # a confirmed offer, so it must not be required to quote one.
        check(not o.exact_offer_required or q.question_purpose == 'EXPLORATION'
              or not source.offer.missing(), 'EXACT_OFFER_MISSING')
        if o.exact_offer_required and q.question_purpose != 'EXPLORATION':
            check(all(getattr(source.offer, k).value in q.stem for k in type(source.offer).model_fields), 'EXACT_OFFER_TERMS')
        allowed_requirements = set(coverage[q.objective_id].missing_requirements)
        if q.question_purpose == 'EXPLORATION' and o.exact_offer_required:
            # Exploration may claim only its own construct. It can never claim a
            # validation requirement, which is what stops an exploratory pricing
            # question from being read as stated price acceptability.
            check(bool(o.exploration_requirements)
                  and set(q.measurement_requirements) <= set(o.exploration_requirements),
                  'EXPLORATION_REQUIREMENT_SCOPE')
            allowed_requirements |= set(o.exploration_requirements)
        check(set(q.measurement_requirements) <= allowed_requirements
              and bool(q.measurement_requirements), 'MEASUREMENT_SCOPE')
        check(q.obligation in source.policy.allowed_obligations, 'OBLIGATION_POLICY')
        check(q.obligation != 'CONDITIONAL_REQUIRED' or bool(q.applicability), 'CONDITIONAL_PREREQUISITE')
        stem = re.sub(r'\W+', '', q.stem.casefold())
        purpose = (q.objective_id, re.sub(r'\W+', '', q.measurement_purpose.casefold()))
        check(stem not in stems and purpose not in purposes, 'DUPLICATE')
        stems.add(stem)
        purposes.add(purpose)
        text = q.stem + ' ' + ' '.join(o.label for o in q.options)
        check(set(re.findall(r'\d+(?:\.\d+)?', text)) <= numbers, 'UNGROUNDED_NUMBER')
        for condition in q.applicability:
            check(condition.question_ref in available, 'PREREQUISITE_ORDER')
            check(set(condition.selected_codes) <= {v.code for v in available[condition.question_ref].options}, 'PREREQUISITE_CODE')
        available[q.temp_key] = q
    for key, o in scope.items():
        if o.exact_offer_required and source.offer.missing():
            # The held construct must be reported, never silently dropped. An
            # exploration-only draft does not have to abstain from its own,
            # separately authorized construct, so the requirement binds only a
            # validation attempt on this objective.
            if any(q.objective_id == key and q.question_purpose != 'EXPLORATION'
                   for q in output.generated_questions):
                check(any(u.objective_id == key and u.reason == 'MISSING_STIMULUS'
                          for u in output.unresolved_requirements), 'STIMULUS_ABSTENTION')
    return output


def validate_question_grounding(source: Input, question: GeneratedQuestion, objective: Objective):
    """Structural grounding safeguards, followed by mandatory owner semantic review.

    Historical inputs retain their original contract. This does not claim to
    prove arbitrary natural-language assertions true; explicit anchors and
    alternative bases make unsupported declarations rejectable and reviewable.
    """
    def require(condition, code):
        if not condition:
            raise WorkflowHeld('QG_V7_' + code)
    def normalized(value):
        return re.sub(r'[^a-z0-9]+', ' ', value.casefold()).strip()
    q=question
    anchor=q.business_anchor
    require(q.question_purpose is not None, 'QUESTION_PURPOSE_REQUIRED')
    require(anchor is not None, 'BUSINESS_ANCHOR_REQUIRED')
    facts=[f for f in source.confirmed_bcb if f.source_ref==anchor.source_ref]
    require(any(normalized(anchor.value) in normalized(f.value) for f in facts), 'BUSINESS_ANCHOR_NOT_CONFIRMED')
    require(anchor.source_ref in q.source_refs, 'BUSINESS_ANCHOR_SOURCE')
    text=q.stem if q.question_purpose=='EXPLORATION' else q.stem+' '+' '.join(o.label for o in q.options)
    require(normalized(anchor.value) in normalized(text), 'BUSINESS_ANCHOR_NOT_SHOWN')
    require(q.measurement_rules.construct_name==objective.construct_name, 'OBJECTIVE_MEASUREMENT_ALIGNMENT')
    confirmed=' '.join(normalized(f.value) for f in source.confirmed_bcb)
    neutral={'yes','no','not sure','unsure','none','none of these','other','other suggestion',
             'no preference','prefer not to answer','not interested','interested'}
    for option in q.options:
        require(option.basis is not None, 'OPTION_BASIS_REQUIRED')
        label=normalized(option.label)
        if option.basis=='HYPOTHETICAL':
            require(q.question_purpose=='EXPLORATION', 'HYPOTHETICAL_IN_VALIDATION')
            require(option.label.casefold().startswith('hypothetical:'), 'HYPOTHETICAL_LABEL_REQUIRED')
        elif option.basis=='CONFIRMED':
            require(label in confirmed, 'INVENTED_CONFIRMED_ALTERNATIVE')
        elif objective.objective_id in {'O02','O04','O05'}:
            require(label in neutral,
                    'BUSINESS_ALTERNATIVE_BASIS_REQUIRED')
    if q.question_purpose=='EXPLORATION':
        require(any(word in q.stem.casefold() for word in ('hypothetical','potential','possible','suggest')), 'EXPLORATION_FRAMING_REQUIRED')
        require(not any(word in q.stem.casefold() for word in ('we offer','we sell','our menu includes','now available')), 'EXPLORATION_AS_CONFIRMED_OFFER')
        # An exploration cannot discharge the exact-offer obligation, so it is
        # allowed only where the objective declares a separate exploration
        # construct — never as a way to draft around a missing offer.
        require(not objective.exact_offer_required or objective.exploration_ready,
                'EXPLORATION_EXACT_OFFER_SCOPE')
        require('hypothetical' in q.measurement_rules.interpretation.casefold(), 'EXPLORATION_INTERPRETATION_REQUIRED')


def extract_restored_offer(*, confirmed_packet: dict, source_refs: dict[str, str]) -> Offer:
    """Typed extraction, without defaults. Caller verifies the persisted packet.

    The exact HTML names fulfilment `fulfil`; no legacy positional mapping.
    An absent charges declaration is not silently converted to 'no charges'.
    Demo packets deliberately refuse production extraction.
    """
    if confirmed_packet.get('schema') == 'SITEWISE-BCB-DEMO-1':
        raise WorkflowHeld('QG_V7_DEMO_BCB_NOT_AUTHORITY')
    details = confirmed_packet.get('details')
    if not isinstance(details, dict) or details.get('exact') is not True:
        return Offer()
    mapped = {}
    for target, key in [('product','product'), ('portion','portion'), ('price','price'),
                        ('service','fulfil'), ('charges','charges')]:
        value = details.get(key)
        if value is None or value == '' or isinstance(value, (bool, dict, list)):
            continue
        if key not in source_refs:
            raise WorkflowHeld('QG_V7_OFFER_SOURCE_MISSING')
        mapped[target] = Fact(source_ref=source_refs[key], value=str(value))
    return Offer(**mapped)


class CandidateService:
    """Offline validation boundary; no production authorization can be inferred."""

    def evaluate(self, *, source: Input, expected_binding: Binding, raw_output: dict) -> dict:
        if source.binding != expected_binding:
            raise WorkflowHeld('QG_V7_STALE_OR_CROSS_ASSESSMENT')
        result = validate_output(source, Output.model_validate(raw_output))
        return {'contract_version': VERSION, 'binding': source.binding.model_dump(),
                'input_fingerprint': digest(source.model_dump()),
                'output_fingerprint': digest(result.model_dump()), 'output': result.model_dump(),
                'semantic_review': 'REQUIRED', 'scientific_acceptance': False,
                'fielding_authorized': False, 'persistence_status': 'NOT_PERSISTED',
                'planning_preference': {'total_questions': [10, 20], 'minimum': False},
                'respondent_exposure_cap': source.policy.respondent_exposure_cap}
