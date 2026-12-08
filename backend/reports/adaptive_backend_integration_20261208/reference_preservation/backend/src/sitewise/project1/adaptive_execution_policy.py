"""P01/P04 application policy projection for the existing EGD-CS engine.

This module is intentionally thin. It does not add a second runtime, a second
terminal interpreter or a new approval authority. It projects an *explicit*
server-owned eligibility/evidence-sufficiency declaration onto the confirmed
pool's ``ReadySetPolicy`` so that the existing EGD-CS validators and the normal
prepare/adopt ledger can be used unchanged.

The declaration must come from an approved research population, a source-bound
business requirement or an independently authorized eligibility policy. It is
never inferred from preference, demand, dissatisfaction, purchase intention or
willingness to visit. Missing or conflicting authority is held, not guessed.
"""
from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any, Iterable

from sitewise.project1.routing_design_engine import (
    AnswerCondition, AuthorizedTerminalPolicy, EvidenceMapping,
    EvidenceRequirement, ReadyQuestionRule, ReadySetPolicy, TransitionRefused,
    evidence_catalogue_digest,
)

PATTERN_CODES = ('P01', 'P02', 'P03', 'P04', 'P05')

_ALLOWED_ELIGIBILITY_AUTHORITY = frozenset({
    'APPROVED_RESEARCH_POPULATION',
    'SOURCE_BOUND_BUSINESS_REQUIREMENT',
    'INDEPENDENTLY_AUTHORIZED_ELIGIBILITY_POLICY',
})
_DISALLOWED_ELIGIBILITY_BASIS = (
    'product preference', 'purchase intention', 'willingness to visit',
    'dissatisfaction', 'demand signal', 'negative preference',
    'product_preference', 'purchase_intention', 'willingness_to_visit',
    'negative_preference',
)


def _text(value: Any) -> str:
    return '' if value is None else str(value).strip()


def _list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return [value]


def _require_text(value: Any, code: str) -> str:
    text = _text(value)
    if not text:
        raise TransitionRefused(code)
    return text


def _reject_preference_basis(value: Any) -> str:
    text = _text(value)
    lowered = text.lower()
    if any(token in lowered for token in _DISALLOWED_ELIGIBILITY_BASIS):
        raise TransitionRefused('AR_EGD_PREFERENCE_BASED_ELIGIBILITY_REFUSED')
    return text


def _conditions(value: Any, questions: dict[str, Any]) -> tuple[AnswerCondition, ...]:
    out: list[AnswerCondition] = []
    for raw in _list(value):
        if not isinstance(raw, dict):
            raise TransitionRefused('AR_EGD_PATTERN_DECLARATION_INVALID')
        qid = _text(raw.get('question_id'))
        operator = _text(raw.get('operator')).upper()
        code = _text(raw.get('code'))
        question = questions.get(qid)
        if question is None or operator not in {'EQ', 'CONTAINS'} or code not in question.codes:
            raise TransitionRefused('AR_EGD_PATTERN_CONDITION_INVALID')
        out.append(AnswerCondition(qid, operator, code))
    return tuple(out)


def _requirement_id(question, rules: dict) -> str:
    declared = _text(rules.get('requirement_id'))
    if declared:
        return declared
    objective = ','.join(_text(o) for o in (question.objective_ids or ()) if _text(o)) or 'OBJECTIVE'
    purpose = _text(rules.get('question_purpose')) or 'MEASUREMENT'
    return f'{objective}:{purpose}:{question.question_id}'


def _substantive_codes(question, rules: dict) -> tuple[str, ...]:
    non_substantive = {str(v) for v in _list(rules.get('non_substantive_codes'))}
    denominator = [str(v) for v in _list(rules.get('denominator_codes'))]
    if denominator:
        codes = [c for c in denominator if c in question.codes and c not in non_substantive]
    else:
        codes = [c for c in question.codes if c not in non_substantive]
    if not codes or len(set(codes)) != len(codes):
        raise TransitionRefused('AR_EGD_EVIDENCE_CODEBOOK_REQUIRED')
    return tuple(codes)


def _mandatory(rules: dict) -> bool:
    obligation = _text(rules.get('obligation')).upper()
    tier = _text(rules.get('evidence_tier')).upper()
    if obligation == 'OPTIONAL' or tier == 'SUPPLEMENTARY':
        return False
    return obligation in {'MANDATORY', 'REQUIRED'} or tier.startswith('MANDATORY')


def derive_execution_policy(context, declaration: dict, *, design=None) -> dict:
    """Project P01/P04 authority onto the confirmed pool, without adoption.

    ``declaration`` is a server-owned artifact. The normal owner-scoped policy
    preparation endpoint may carry it, but no model output or respondent answer
    is accepted as a declaration.

    ``design`` is the already-compiled confirmed-pool transition design. Its
    questions carry the approved applicability conditions, so P02/P03 and
    conditional evidence obligations are projected from the compiled graph
    rather than inferred from a question stem. A missing design keeps the
    policy unconditional instead of inventing a dependency.
    """
    if not isinstance(declaration, dict):
        raise TransitionRefused('AR_EGD_PATTERN_DECLARATION_INVALID')
    catalogue = declaration.get('catalogue') or {}
    qualification = declaration.get('qualification') or {}
    completion = declaration.get('completion') or {}
    if not all(isinstance(v, dict) for v in (catalogue, qualification, completion)):
        raise TransitionRefused('AR_EGD_PATTERN_DECLARATION_INVALID')

    catalogue_id = _require_text(catalogue.get('id'), 'AR_EGD_CATALOGUE_ID_REQUIRED')
    catalogue_version = _require_text(catalogue.get('version'), 'AR_EGD_CATALOGUE_VERSION_REQUIRED')
    catalogue_approval = _require_text(catalogue.get('approval_ref'), 'AR_EGD_CATALOGUE_APPROVAL_REQUIRED')

    questions = {q.question_id: q for q in context.questions}
    if not questions:
        raise TransitionRefused('AR_CONFIRMED_POOL_REQUIRED')
    applicability_by_question: dict[str, tuple[AnswerCondition, ...]] = {}
    if design is not None:
        design_questions = {q.question_id: q for q in design.questions}
        if set(design_questions) != set(questions):
            raise TransitionRefused('AR_EGD_PATTERN_DESIGN_POOL_MISMATCH')
        applicability_by_question = {
            qid: tuple(q.applicability) for qid, q in design_questions.items()}
    else:
        for question in questions.values():
            rules = (question.measurement_specification or {}).get('rules') or {}
            raw = rules.get('applicability')
            if raw:
                applicability_by_question[question.question_id] = _conditions(raw, questions)

    requirements: list[EvidenceRequirement] = []
    mappings: list[EvidenceMapping] = []
    rules: list[ReadyQuestionRule] = []
    requirement_by_question: dict[str, str] = {}
    substantive_by_question: dict[str, tuple[str, ...]] = {}

    for question in sorted(questions.values(), key=lambda q: q.question_id):
        specification = question.measurement_specification or {}
        measurement_rules = specification.get('rules') or {}
        if not isinstance(measurement_rules, dict):
            raise TransitionRefused('AR_EGD_MEASUREMENT_BINDING_REQUIRED')
        rid = _requirement_id(question, measurement_rules)
        if rid in {r.requirement_id for r in requirements}:
            raise TransitionRefused('AR_EGD_REQUIREMENT_ID_CONFLICT')
        substantive = _substantive_codes(question, measurement_rules)
        construct = _text(measurement_rules.get('planned_construct')
                          or measurement_rules.get('construct') or question.stem)
        population = _text(measurement_rules.get('target_population'))
        if not construct or not population:
            raise TransitionRefused('AR_EGD_MEASUREMENT_BINDING_REQUIRED')
        mandatory = _mandatory(measurement_rules)
        applicability = applicability_by_question.get(question.question_id, ())
        requirement_by_question[question.question_id] = rid
        substantive_by_question[question.question_id] = substantive
        requirements.append(EvidenceRequirement(
            requirement_id=rid, construct=construct, population=population,
            mandatory=mandatory, applicability=applicability))
        mappings.append(EvidenceMapping(
            question_id=question.question_id, requirement_id=rid,
            substantive_codes=substantive, approval_ref=catalogue_approval))
        rules.append(ReadyQuestionRule(
            question_id=question.question_id,
            item_obligation='ASK_WHEN_APPLICABLE' if mandatory else 'EVIDENCE_ONLY',
            priority=None))

    policy_id = _require_text(qualification.get('policy_id'), 'AR_EGD_QUALIFICATION_POLICY_ID_REQUIRED')
    authority = _text(qualification.get('authority')).upper()
    if authority not in _ALLOWED_ELIGIBILITY_AUTHORITY:
        raise TransitionRefused('AR_EGD_QUALIFICATION_AUTHORITY_REQUIRED')
    basis = _reject_preference_basis(
        qualification.get('evidence_basis') or qualification.get('basis'))
    approval_ref = _require_text(qualification.get('approval_ref'), 'AR_EGD_QUALIFICATION_APPROVAL_REQUIRED')
    _reject_preference_basis(qualification.get('construct'))
    qid = _text(qualification.get('question_id'))
    question = questions.get(qid)
    if question is None:
        raise TransitionRefused('AR_EGD_QUALIFICATION_QUESTION_UNKNOWN')
    ineligible_codes = tuple(str(v) for v in _list(qualification.get('ineligible_codes')))
    if not ineligible_codes or any(c not in question.codes for c in ineligible_codes):
        raise TransitionRefused('AR_EGD_QUALIFICATION_CODEBOOK_INVALID')
    operator = _text(qualification.get('operator')).upper() or 'CONTAINS'
    if operator not in {'EQ', 'CONTAINS'}:
        raise TransitionRefused('AR_EGD_QUALIFICATION_CODEBOOK_INVALID')

    qualification_requirement_id = _text(qualification.get('requirement_id')) \
        or requirement_by_question[qid]
    if qualification_requirement_id not in {r.requirement_id for r in requirements}:
        raise TransitionRefused('AR_EGD_QUALIFICATION_REQUIREMENT_UNKNOWN')
    qualification_construct = _text(qualification.get('construct')) or next(
        r.construct for r in requirements
        if r.requirement_id == qualification_requirement_id)
    qualification_population = _text(qualification.get('population')) or next(
        r.population for r in requirements
        if r.requirement_id == qualification_requirement_id)

    upgraded: list[EvidenceRequirement] = []
    for requirement in requirements:
        if requirement.requirement_id == qualification_requirement_id:
            requirement = replace(
                requirement,
                construct=qualification_construct,
                evidence_role='RESPONDENT_QUALIFICATION',
                unavailable_reason='')
        upgraded.append(requirement)
    requirements = upgraded

    completion_policy_id = _require_text(
        completion.get('policy_id'), 'AR_EGD_EARLY_COMPLETION_POLICY_ID_REQUIRED')
    completion_approval = _require_text(
        completion.get('approval_ref'), 'AR_EGD_EARLY_COMPLETION_APPROVAL_REQUIRED')
    declared_supplementary = set(_text(v) for v in _list(completion.get('supplementary_requirement_ids')) if _text(v))
    requirement_ids = {r.requirement_id for r in requirements}
    if not declared_supplementary <= requirement_ids:
        raise TransitionRefused('AR_EGD_SUPPLEMENTARY_REQUIREMENT_UNKNOWN')
    for requirement in requirements:
        if requirement.requirement_id in declared_supplementary and requirement.mandatory:
            raise TransitionRefused('AR_EGD_SUPPLEMENTARY_TIER_CONFLICT')

    policy = ReadySetPolicy(
        version='egd-cs-policy/1',
        selection_policy_id=_text(catalogue.get('selection_policy_id'))
        or 'ADAPTIVE-AWARE-READY-SET/1',
        stopping_policy_id=_text(catalogue.get('stopping_policy_id'))
        or 'ADAPTIVE-AWARE-EVIDENCE-SUFFICIENCY/1',
        catalogue_id=catalogue_id,
        catalogue_version=catalogue_version,
        catalogue_digest='',
        catalogue_approval_ref=catalogue_approval,
        requirements=tuple(requirements),
        mappings=tuple(mappings),
        question_rules=tuple(rules),
        hard_dependencies=(),
        priority_mode='DISABLED',
        evidence_completion_policy_id=completion_policy_id,
        allow_supplementary_omission=True,
        allow_incomplete_submission=False,
    )
    policy = replace(policy, catalogue_digest=evidence_catalogue_digest(policy))
    terminal_policies = (
        AuthorizedTerminalPolicy(
            policy_id=policy_id, kind='SCREEN_OUT',
            conditions=tuple(AnswerCondition(qid, operator, c) for c in ineligible_codes)),
        AuthorizedTerminalPolicy(
            policy_id=completion_policy_id, kind='EARLY_COMPLETE', conditions=()),
    )
    return {
        'policy': asdict(policy),
        'terminal_policies': [asdict(t) for t in terminal_policies],
        'summary': {
            'contract': 'sitewise-adaptive-pattern-policy/1',
            'question_count': len(questions),
            'requirement_count': len(requirements),
            'qualification_policy_id': policy_id,
            'qualification_authority': authority,
            'qualification_evidence_basis': basis,
            'qualification_requirement_id': qualification_requirement_id,
            'qualification_question_id': qid,
            'ineligible_codes': list(ineligible_codes),
            'evidence_completion_policy_id': completion_policy_id,
            'evidence_completion_approval_ref': completion_approval,
            'supplementary_requirement_ids': sorted(declared_supplementary),
            'catalogue_digest': policy.catalogue_digest,
        },
    }


def pattern_status(policy: dict | None, terminal_policies: Iterable[dict] = (),
                   *, adopted: bool, blockers: Iterable[str] = ()) -> list[dict]:
    """Backend-derived P01–P05 status for Stage 4/Stage 5 display only."""
    blockers = [str(v) for v in blockers]
    state = 'ADOPTED' if adopted else 'PREPARED'
    if blockers:
        state = 'BLOCKED'
    if not isinstance(policy, dict):
        return [{
            'code': code, 'state': 'NOT_AVAILABLE',
            'detail': 'No exact EGD-CS policy has been prepared or adopted.',
        } for code in PATTERN_CODES]

    terminals = [t for t in terminal_policies if isinstance(t, dict)]
    terminal_kinds = {_text(t.get('kind')).upper() for t in terminals}
    requirements = [r for r in (policy.get('requirements') or []) if isinstance(r, dict)]
    qualification = [r for r in requirements
                     if _text(r.get('evidence_role')).upper() == 'RESPONDENT_QUALIFICATION']
    conditional = [r for r in requirements if r.get('applicability')]
    supplementary = [r for r in requirements if r.get('mandatory') is False]
    completion_id = _text(policy.get('evidence_completion_policy_id'))
    digest = _text(policy.get('catalogue_digest'))

    def row(code: str, available: bool, detail: str) -> dict:
        return {
            'code': code,
            'state': state if available else 'NOT_AVAILABLE',
            'detail': detail + (f' Catalogue: {digest[:12]}.' if digest and available else ''),
        }

    return [
        row('P01', bool(qualification) and 'SCREEN_OUT' in terminal_kinds,
            'Qualification requirement: '
            + (', '.join(_text(r.get('requirement_id')) for r in qualification) or 'none')
            + '; screen-out terminal: '
            + (', '.join(_text(t.get('policy_id')) for t in terminals
                         if _text(t.get('kind')).upper() == 'SCREEN_OUT') or 'none') + '.'),
        row('P02', bool(conditional),
            f'{len(conditional)} evidence requirement(s) carry approved applicability conditions.'),
        row('P03', bool(conditional),
            f'{len(conditional)} governed condition set(s) can produce inapplicable or skipped items.'),
        row('P04', bool(completion_id) and 'EARLY_COMPLETE' in terminal_kinds,
            f'Early completion policy: {completion_id or "none"}; '
            f'{len(supplementary)} supplementary requirement(s) are eligible for authorized omission.'),
        row('P05', bool(policy.get('question_rules')) and not blockers,
            'Normal completion remains the authoritative terminal in the compiled EGD-CS design.'),
    ]


__all__ = ['PATTERN_CODES', 'derive_execution_policy', 'pattern_status']
