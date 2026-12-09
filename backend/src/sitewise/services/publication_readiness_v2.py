"""The seven PUB-V2 publication requirements, verified from real evidence.

Why this module exists
----------------------
Stage 5 asked "may this questionnaire be published?" in four different places and
got four different answers:

* ``cq_publication_service.write_blockers`` judged a *prepared legacy* document;
* ``dynamic_cq_publication._source`` raised one refusal at a time from the
  dynamic pool and routing assembly;
* ``project1.questionnaire_readiness`` judged the fixed-core Q01-Q13 document and
  reported a confirmed dynamic instrument as unauthorised by construction;
* the Stage 5 panel rendered whichever of those happened to be reachable, and
  otherwise the constant ``USE_CURRENT_PUBLICATION_AUTHORITY``.

The owner's requirement is one authoritative verdict made of seven named
requirements, each carrying its own reason, expected value, observed value and
corrective action. This module is that verdict. It **does not** re-implement the
checks: every requirement is derived from the same services the publication path
already executes (``confirmed_question_pool.build``,
``confirmed_routing_policy.assemble``, ``dynamic_cq_release.build/verify``,
``cq_publication_metadata.publication_metadata``). What it adds is a single place
where those results are *classified*, so a refusal can name its requirement and a
satisfied requirement can be shown as satisfied.

Two halves, deliberately
------------------------
``decide(evidence)``
    Pure. No I/O, no clock, no randomness. Given the evidence dictionary it
    returns the seven requirement rows and the derived verdict. Every regression
    test drives this function directly, which is why a requirement can be tested
    without a database.

``verify(...)``
    Collects the evidence from the live services, then calls ``decide``. Failures
    are *evidence*: a read that raises is recorded as an unavailable observation,
    never as a satisfied requirement and never as "not published".

The four statuses
-----------------
``SATISFIED``      The requirement is met, on evidence that was read.
``NOT_SATISFIED``  The requirement is unmet and the owner (or the backend) can fix it.
``UNAVAILABLE``    The requirement could not be evaluated because infrastructure
                   is unavailable. This is a state of the deployment, and is
                   never rendered as an invalid questionnaire.
``NOT_VERIFIED``   The requirement depends on evidence that an earlier
                   requirement has not produced yet. It is not a pass.

What is *not* a publication requirement
---------------------------------------
Fielding authorisation, respondent consent, scientific acceptance and report
admission are different lifecycle authorities and are not consulted here. In
particular the target response quantity does not have to have been *achieved*:
``PUB-V2-07`` verifies that a valid target is *configured*, which is an owner
configuration act available before any respondent exists.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Mapping
from uuid import UUID, uuid4

CONTRACT = 'publication-requirements/2'

PUB_01 = 'PUB-V2-01'
PUB_02 = 'PUB-V2-02'
PUB_03 = 'PUB-V2-03'
PUB_04 = 'PUB-V2-04'
PUB_05 = 'PUB-V2-05'
PUB_06 = 'PUB-V2-06'
PUB_07 = 'PUB-V2-07'

REQUIREMENTS: tuple[tuple[str, str], ...] = (
    (PUB_01, 'Valid assessment'),
    (PUB_02, 'Valid confirmed questionnaire'),
    (PUB_03, 'Valid adaptive execution design'),
    (PUB_04, 'Valid questionnaire completion'),
    (PUB_05, 'Publication integrity'),
    (PUB_06, 'Publication service available'),
    (PUB_07, 'Valid target respondent configuration'),
)

NAMES = dict(REQUIREMENTS)

SATISFIED = 'SATISFIED'
NOT_SATISFIED = 'NOT_SATISFIED'
UNAVAILABLE = 'UNAVAILABLE'
NOT_VERIFIED = 'NOT_VERIFIED'

STATUSES = (SATISFIED, NOT_SATISFIED, UNAVAILABLE, NOT_VERIFIED)

#: Who clears an unmet requirement. The panel groups the corrective actions by
#: this, because "go back to Stage 4" and "call whoever runs the database" are
#: not the same instruction.
OWNER_ACTION = 'OWNER'
AUTOMATIC_ACTION = 'AUTOMATIC'
SERVICE_ACTION = 'SERVICE'

#: The adopted confirmed-pool ceiling (CP15). Imported lazily so this module can
#: be imported by a pure test without pulling the pool service's dependencies.
MAX_CONFIRMED_QUESTIONS = 15
CONFIRMED_POOL_QUANTITY_POLICY = 'confirmed-pool-maximum/15'

#: Respondent target bounds, from ``CollectionTarget`` in the CQ API. Repeated
#: here so the requirement can state the bound it enforced; a test pins the
#: equality with the request model so the two cannot drift.
MIN_RESPONDENT_TARGET = 1
MAX_RESPONDENT_TARGET = 9999


def _requirement(code: str, *, status: str, reason_codes: Iterable[str] = (),
                 explanation: str, expected: str, observed: str,
                 corrective_action: str, owner_action: str,
                 affected_question_ids: Iterable[str] = (),
                 policy_ids: Iterable[str] = (),
                 binding: Mapping | None = None) -> dict:
    if status not in STATUSES:
        raise ValueError(f'unknown requirement status {status!r}')
    return {
        'id': code,
        'name': NAMES[code],
        'status': status,
        'reason_codes': [str(code_) for code_ in reason_codes],
        'explanation': explanation,
        'expected': expected,
        'observed': observed,
        'corrective_action': corrective_action,
        'owner_action': owner_action,
        'affected_question_ids': [str(q) for q in affected_question_ids],
        'policy_ids': [str(p) for p in policy_ids],
        'binding': dict(binding or {}),
    }


def _ok(code: str, *, explanation: str, expected: str, observed: str,
        binding: Mapping | None = None, **extra: Any) -> dict:
    return _requirement(code, status=SATISFIED, explanation=explanation,
                        expected=expected, observed=observed,
                        corrective_action='No action required.',
                        owner_action='NONE', binding=binding, **extra)


def _binding(evidence: Mapping) -> dict:
    raw = evidence.get('binding') or {}
    return {
        'assessment_revision': raw.get('assessment_revision'),
        'confirmation_id': raw.get('confirmation_id'),
    }


# ---------------------------------------------------------------------------
# PUB-V2-01 — Valid assessment
# ---------------------------------------------------------------------------

def _check_assessment(evidence: Mapping) -> dict:
    binding = _binding(evidence)
    assessment = evidence.get('assessment') or {}
    expected = ('The assessment exists, belongs to the authenticated owner, and '
                'its current revision is confirmed with a persisted business '
                'context.')

    if assessment.get('error'):
        return _requirement(
            PUB_01, status=UNAVAILABLE,
            reason_codes=[str(assessment['error'])],
            explanation='The assessment record could not be read.',
            expected=expected,
            observed=f"Read failed: {assessment['error']}",
            corrective_action=('Retry verification. If it keeps failing, the '
                               'assessment database is unavailable and the '
                               'publication service must be investigated.'),
            owner_action=SERVICE_ACTION, binding=binding)
    if not assessment.get('exists'):
        return _requirement(
            PUB_01, status=NOT_SATISFIED,
            reason_codes=['PUB_ASSESSMENT_NOT_FOUND'],
            explanation='No assessment with this identifier is visible to the caller.',
            expected=expected, observed='Assessment not found.',
            corrective_action='Return to the assessment list and open an assessment you own.',
            owner_action=OWNER_ACTION, binding=binding)
    if not assessment.get('owned'):
        return _requirement(
            PUB_01, status=NOT_SATISFIED,
            reason_codes=['PUB_ASSESSMENT_NOT_OWNED'],
            explanation='The assessment exists but is not owned by the caller.',
            expected=expected,
            observed=f"owner_user_id={assessment.get('owner_user_id')}",
            corrective_action='Sign in as the assessment owner.',
            owner_action=OWNER_ACTION, binding=binding)

    revision = assessment.get('revision')
    confirmed = assessment.get('confirmed_revision')
    if confirmed is None or revision is None or int(confirmed) != int(revision):
        return _requirement(
            PUB_01, status=NOT_SATISFIED,
            reason_codes=['PUB_ASSESSMENT_REVISION_UNCONFIRMED'],
            explanation=('The current revision is not the confirmed revision, so '
                         'no questionnaire is bound to the document on screen.'),
            expected=expected,
            observed=f'revision={revision}, confirmed_revision={confirmed}',
            corrective_action='Return to Stage 1-4, complete the outstanding declarations and confirm the business context.',
            owner_action=OWNER_ACTION, binding=binding)
    if not assessment.get('confirmation_id'):
        return _requirement(
            PUB_01, status=NOT_SATISFIED,
            reason_codes=['PUB_CONFIRMATION_MISSING'],
            explanation='No confirmation snapshot exists for this revision.',
            expected=expected, observed='confirmation_id absent',
            corrective_action='Confirm the business context in Stage 4.',
            owner_action=OWNER_ACTION, binding=binding)
    if not assessment.get('context_id') or not assessment.get('context_packet_hash'):
        return _requirement(
            PUB_01, status=NOT_SATISFIED,
            reason_codes=['PUB_BUSINESS_CONTEXT_MISSING'],
            explanation=('The confirmation exists but no persisted business '
                         'context packet is bound to it.'),
            expected=expected,
            observed=(f"context_id={assessment.get('context_id')}, "
                      f"packet_hash={assessment.get('context_packet_hash')}"),
            corrective_action='Re-confirm the business context so a context packet is persisted.',
            owner_action=OWNER_ACTION, binding=binding)

    return _ok(PUB_01, explanation='The assessment is owned, confirmed and context-bound.',
               expected=expected,
               observed=(f"revision={revision}, confirmation={assessment.get('confirmation_id')}, "
                         f"context={assessment.get('context_id')}"),
               binding=binding)


# ---------------------------------------------------------------------------
# PUB-V2-02 — Valid confirmed questionnaire
# ---------------------------------------------------------------------------

def _question_input_defects(question: Mapping) -> list[str]:
    """Per-question release-readiness defects, from the question's own record."""
    defects = []
    codes = [str(c.get('code') if isinstance(c, Mapping) else c)
             for c in (question.get('options') or ())]
    codes = [c for c in codes if c]
    if len(codes) < 2:
        defects.append('FEWER_THAN_TWO_ANSWER_OPTIONS')
    if len(set(codes)) != len(codes):
        defects.append('DUPLICATE_ANSWER_OPTION')
    if not str(question.get('question_version') or ''):
        defects.append('QUESTION_VERSION_ABSENT')
    rules = question.get('measurement_rules') or {}
    if not (isinstance(rules, Mapping) and rules.get('construct') and rules.get('population')):
        defects.append('MEASUREMENT_INPUTS_ABSENT')
    if question.get('execution_mode') != 'LIVE':
        defects.append('NOT_LIVE')
    if question.get('selection_confirmed') is not True:
        defects.append('SELECTION_NOT_CONFIRMED')
    if question.get('accepted_for_questionnaire') is not True:
        defects.append('NOT_ACCEPTED_FOR_QUESTIONNAIRE')
    return defects


def _check_pool(evidence: Mapping) -> dict:
    binding = _binding(evidence)
    pool = evidence.get('pool') or {}
    expected = (f'At least one approved, confirmed and answerable question, and no '
                f'more than the adopted maximum of {MAX_CONFIRMED_QUESTIONS}.')
    if pool.get('error'):
        return _requirement(
            PUB_02, status=UNAVAILABLE, reason_codes=[str(pool['error'])],
            explanation='The confirmed question pool could not be read.',
            expected=expected, observed=f"Read failed: {pool['error']}",
            corrective_action='Retry verification; investigate the assessment database if it persists.',
            owner_action=SERVICE_ACTION, binding=binding)

    questions = list(pool.get('questions') or ())
    count = len(questions)
    observed = f'{count} confirmed question(s).'

    if count == 0:
        excluded = pool.get('excluded_count') or 0
        return _requirement(
            PUB_02, status=NOT_SATISFIED,
            reason_codes=['PUB_CONFIRMED_POOL_EMPTY'],
            explanation='No question is approved, confirmed and answerable at this revision.',
            expected=expected,
            observed=(f'{count} confirmed question(s); {excluded} candidate(s) excluded.'),
            corrective_action='Return to Stage 4 and confirm at least one question.',
            owner_action=OWNER_ACTION, binding=binding)

    if count > MAX_CONFIRMED_QUESTIONS:
        return _requirement(
            PUB_02, status=NOT_SATISFIED,
            reason_codes=['CP15_CONFIRMED_POOL_MAXIMUM_EXCEEDED'],
            explanation=(f'The confirmed pool exceeds the adopted maximum of '
                         f'{MAX_CONFIRMED_QUESTIONS}. Nothing is truncated '
                         f'automatically.'),
            expected=expected, observed=observed,
            corrective_action=(f'Return to Stage 4 and reduce the confirmed selection '
                               f'to {MAX_CONFIRMED_QUESTIONS} questions or fewer.'),
            owner_action=OWNER_ACTION, binding=binding,
            policy_ids=[CONFIRMED_POOL_QUANTITY_POLICY])

    defective: dict[str, list[str]] = {}
    for question in questions:
        qid = str(question.get('candidate_id') or question.get('question_id') or '')
        defects = _question_input_defects(question)
        if defects:
            defective[qid] = defects
    if defective:
        codes = sorted({d for defects in defective.values() for d in defects})
        return _requirement(
            PUB_02, status=NOT_SATISFIED,
            reason_codes=['PUB_QUESTION_INPUT_INVALID', *codes],
            explanation=('One or more confirmed questions do not carry the inputs a '
                         'respondent needs: answer options, a version binding and '
                         'the measurement construct and population.'),
            expected=expected,
            observed=f'{len(defective)} of {count} question(s) defective: '
                     + '; '.join(f'{q}={",".join(d)}' for q, d in sorted(defective.items())),
            corrective_action='Return to Stage 4 and repair or replace the named questions.',
            owner_action=OWNER_ACTION,
            affected_question_ids=sorted(defective), binding=binding)

    return _ok(PUB_02,
               explanation='Every confirmed question is approved, versioned and answerable.',
               expected=expected, observed=observed, binding=binding,
               affected_question_ids=[str(q.get('candidate_id') or q.get('question_id'))
                                      for q in questions])


# ---------------------------------------------------------------------------
# PUB-V2-03 — Valid adaptive execution design
# ---------------------------------------------------------------------------

def _check_routing(evidence: Mapping) -> dict:
    binding = _binding(evidence)
    routing = evidence.get('routing') or {}
    expected = ('Exactly one current routing disposition for every confirmed '
                'question, with valid prerequisite and answer-option references '
                'and no contradictory or cyclic dependency. An entirely '
                'independent questionnaire is valid.')
    if routing.get('error'):
        return _requirement(
            PUB_03, status=UNAVAILABLE, reason_codes=[str(routing['error'])],
            explanation='The routing design could not be resolved.',
            expected=expected, observed=f"Resolve failed: {routing['error']}",
            corrective_action='Retry verification; investigate the routing service if it persists.',
            owner_action=SERVICE_ACTION, binding=binding)

    blockers = list(routing.get('blockers') or ())
    total = int(routing.get('question_count') or 0)
    resolved = total - len(blockers) if total else 0
    if not routing.get('ready'):
        reasons = sorted({str(b.get('reason') or 'RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED')
                          for b in blockers}) or ['RD_ONE_CURRENT_OWNER_ROUTING_DISPOSITION_REQUIRED']
        affected = sorted({str(b.get('question_id')) for b in blockers if b.get('question_id')})
        return _requirement(
            PUB_03, status=NOT_SATISFIED, reason_codes=reasons,
            explanation=('The adaptive execution design is incomplete: a confirmed '
                         'question has no single current owner routing disposition, '
                         'or the compiled design was refused.'),
            expected=expected,
            observed=(f'{total} confirmed question(s), {resolved} resolved '
                      f'disposition(s), {len(affected)} unresolved disposition(s).'),
            corrective_action='Return to Stage 4 and review the current routing dispositions.',
            owner_action=OWNER_ACTION, affected_question_ids=affected, binding=binding)

    design = routing.get('design') or {}
    design_defects = _design_defects(design)
    if design_defects:
        return _requirement(
            PUB_03, status=NOT_SATISFIED,
            reason_codes=['PUB_ROUTING_DESIGN_INVALID', *design_defects],
            explanation='The compiled execution design contradicts itself.',
            expected=expected,
            observed=f'{total} disposition(s) resolved; design defects: {", ".join(design_defects)}.',
            corrective_action='Return to Stage 4 and repair the named routing rules.',
            owner_action=OWNER_ACTION, binding=binding)

    return _ok(PUB_03,
               explanation=('Every confirmed question has exactly one current routing '
                            'disposition and the compiled design is acyclic.'),
               expected=expected,
               observed=(f'{total} confirmed question(s), {total} resolved '
                         f'disposition(s), {routing.get("independent_count", 0)} '
                         f'independent, {routing.get("conditional_count", 0)} conditional.'),
               binding=binding,
               policy_ids=[str(routing.get('design_digest') or '')][:1] if routing.get('design_digest') else [])


def _design_defects(design: Mapping) -> list[str]:
    """Structural defects that would make the design unusable, from its own shape."""
    questions = design.get('questions') or ()
    if not questions:
        return ['DESIGN_HAS_NO_QUESTION']
    defects = []
    ids = {str(q.get('question_id')) for q in questions}
    if len(ids) != len(questions):
        defects.append('DUPLICATE_QUESTION_NODE')
    for node in questions:
        for condition in node.get('applicability') or ():
            reference = str(condition.get('question_id'))
            if reference not in ids:
                defects.append('UNKNOWN_PREREQUISITE')
                break
    if not design.get('terminals'):
        defects.append('DESIGN_HAS_NO_TERMINAL')
    return sorted(set(defects))


# ---------------------------------------------------------------------------
# PUB-V2-04 — Valid questionnaire completion
# ---------------------------------------------------------------------------

def _check_completion(evidence: Mapping) -> dict:
    binding = _binding(evidence)
    routing = evidence.get('routing') or {}
    expected = ('Every legitimate respondent journey reaches a terminal outcome, '
                'including journeys that decline to judge or prefer not to answer. '
                'No mandatory evidence is unreachable and no journey dead-ends.')
    if not routing.get('ready') or not routing.get('design'):
        return _requirement(
            PUB_04, status=NOT_VERIFIED,
            reason_codes=['PUB_EXECUTION_DESIGN_UNAVAILABLE'],
            explanation=('Journey termination cannot be verified until PUB-V2-03 '
                         'produces a compiled execution design.'),
            expected=expected, observed='No compiled design is available.',
            corrective_action='Clear PUB-V2-03 first; this requirement is then verified automatically.',
            owner_action=AUTOMATIC_ACTION, binding=binding)

    from sitewise.project1.routing_design_engine import (
        TransitionRefused, internal_fact_ids, transition_design_from_dict,
    )
    try:
        design = transition_design_from_dict(routing['design'])
    except (TransitionRefused, KeyError, TypeError, ValueError) as exc:
        return _requirement(
            PUB_04, status=NOT_SATISFIED,
            reason_codes=['PUB_EXECUTION_DESIGN_UNREADABLE'],
            explanation='The compiled execution design cannot be re-read for verification.',
            expected=expected, observed=f'{type(exc).__name__}: {exc}',
            corrective_action='Return to Stage 4 and re-adopt the routing dispositions.',
            owner_action=OWNER_ACTION, binding=binding)

    report = analyse_journeys(design)
    if report['problems']:
        codes = sorted({p['code'] for p in report['problems']})
        affected = sorted({p['question_id'] for p in report['problems'] if p.get('question_id')})
        return _requirement(
            PUB_04, status=NOT_SATISFIED, reason_codes=codes,
            explanation=('The execution design admits a journey that cannot terminate, '
                         'or requires evidence no answer can reach.'),
            expected=expected,
            observed='; '.join(f"{p['code']} ({p.get('question_id') or 'design'})"
                               for p in report['problems'][:8]),
            corrective_action=('Return to Stage 4 and repair the named conditional rules '
                               'or terminal policy.'),
            owner_action=OWNER_ACTION, affected_question_ids=affected, binding=binding)

    return _ok(PUB_04,
               explanation=('Every reachable journey terminates; uncertainty and refusal '
                            'remain terminal outcomes and are not coerced into evidence.'),
               expected=expected,
               observed=(f"{report['question_count']} respondent node(s), "
                         f"{report['independent_count']} independent, "
                         f"{report['conditional_count']} conditional, "
                         f"{report['mandatory_requirement_count']} mandatory evidence "
                         f"requirement(s) reachable, "
                         f"{report['terminal_count']} terminal outcome(s)."),
               binding=binding)


def analyse_journeys(design) -> dict:
    """Static termination analysis over a compiled ``TransitionDesign``.

    What this proves, and what it does not
    --------------------------------------
    It proves the *shape* of the design cannot produce a dead end: every
    mandatory evidence requirement has at least one mapping to a question the
    respondent can actually be shown, every prerequisite reference resolves to a
    real node and a real answer option, and the dependency graph is acyclic.

    It does not enumerate every answer combination. The runtime is the authority
    on a particular journey; this analysis is the authority on whether *some*
    legitimate journey could be unable to terminate, which is the question
    publication has to answer before a respondent is ever invited.
    """
    from sitewise.project1.routing_design_engine import internal_fact_ids

    questions = {q.question_id: q for q in design.questions}
    internal = internal_fact_ids(design)
    respondent = {qid: q for qid, q in questions.items() if qid not in internal}
    policy = getattr(design, 'ready_set_policy', None)
    problems: list[dict] = []

    # -- reference validity --------------------------------------------------
    for node in questions.values():
        for condition in node.applicability:
            target = questions.get(condition.question_id)
            if target is None:
                problems.append({'code': 'PUB_ROUTING_DEPENDENCY_UNKNOWN_QUESTION',
                                 'question_id': node.question_id,
                                 'detail': condition.question_id})
                continue
            admissible = set(target.codes) | set(target.resolution_codes)
            if admissible and condition.code not in admissible:
                problems.append({'code': 'PUB_ROUTING_DEPENDENCY_UNKNOWN_OPTION',
                                 'question_id': node.question_id,
                                 'detail': f'{condition.question_id}:{condition.code}'})

    # -- cycles --------------------------------------------------------------
    edges: dict[str, set[str]] = {qid: set() for qid in questions}
    for node in questions.values():
        for condition in node.applicability:
            if condition.question_id in edges:
                edges[node.question_id].add(condition.question_id)
    if policy is not None:
        for source, target in policy.hard_dependencies:
            if target in edges:
                edges[target].add(source)
    cycle = _find_cycle(edges)
    if cycle:
        problems.append({'code': 'PUB_ROUTING_DEPENDENCY_CYCLE',
                         'question_id': cycle[0], 'detail': ' -> '.join(cycle)})

    # -- reachable mandatory evidence ---------------------------------------
    availability = {}
    obligation = {}
    if policy is not None:
        for rule in policy.question_rules:
            availability[rule.question_id] = rule.availability
            obligation[rule.question_id] = rule.item_obligation
        mapped: dict[str, set[str]] = {}
        for mapping in policy.mappings:
            mapped.setdefault(mapping.requirement_id, set()).add(mapping.question_id)
        for requirement in policy.requirements:
            if not requirement.mandatory:
                continue
            sources = mapped.get(requirement.requirement_id) or set()
            if not sources:
                problems.append({'code': 'PUB_JOURNEY_UNREACHABLE_EVIDENCE',
                                 'question_id': None,
                                 'detail': requirement.requirement_id})
                continue
            answerable = [qid for qid in sources
                          if availability.get(qid) == 'AVAILABLE' and qid in respondent]
            if not answerable:
                problems.append({'code': 'PUB_JOURNEY_UNREACHABLE_EVIDENCE',
                                 'question_id': sorted(sources)[0],
                                 'detail': requirement.requirement_id})
        # A question the design insists on asking but can never show is a dead
        # end, not a burden: no answer exists that clears it.
        for qid, mode in obligation.items():
            if mode == 'ASK_WHEN_APPLICABLE' and availability.get(qid) != 'AVAILABLE':
                problems.append({'code': 'PUB_JOURNEY_DEAD_END', 'question_id': qid,
                                 'detail': availability.get(qid) or 'UNAVAILABLE'})
        if policy.allow_incomplete_submission:
            problems.append({'code': 'PUB_INCOMPLETE_SUBMISSION_POLICY',
                             'question_id': None, 'detail': policy.version})

    # -- terminal outcomes ---------------------------------------------------
    if not design.terminals:
        problems.append({'code': 'PUB_TERMINAL_POLICY_MISSING',
                         'question_id': None, 'detail': 'no terminal declared'})

    independent = [qid for qid, node in respondent.items() if not node.applicability]
    conditional = [qid for qid, node in respondent.items() if node.applicability]
    return {
        'question_count': len(respondent),
        'independent_count': len(independent),
        'conditional_count': len(conditional),
        'mandatory_requirement_count': (len([r for r in policy.requirements if r.mandatory])
                                        if policy is not None else 0),
        'terminal_count': len(design.terminals),
        'problems': problems,
    }


def _find_cycle(edges: Mapping[str, set[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for child in sorted(edges.get(node, ())):
            if state.get(child) == 1:
                return stack[stack.index(child):] + [child]
            if state.get(child, 0) == 0:
                found = visit(child)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in sorted(edges):
        if state.get(node, 0) == 0:
            found = visit(node)
            if found:
                return found
    return None


# ---------------------------------------------------------------------------
# PUB-V2-05 — Publication integrity
# ---------------------------------------------------------------------------

def _check_integrity(evidence: Mapping) -> dict:
    binding = _binding(evidence)
    manifest = evidence.get('manifest') or {}
    expected = ('The confirmed questionnaire, the adopted execution policy, the '
                'question-version bindings, the assessment revision and the '
                'confirmed-pool identity all agree, and the manifest and any '
                'persisted release verify. These are checked automatically; the '
                'owner is not asked to approve them.')
    routing = evidence.get('routing') or {}
    if routing.get('error') or not routing.get('ready') or not routing.get('design'):
        # The manifest *is* the compiled design rendered as an instrument. Without
        # a design there is nothing to verify, and a stale manifest left in the
        # snapshot must not be reported as integrity-verified.
        return _requirement(
            PUB_05, status=NOT_VERIFIED,
            reason_codes=['PUB_EXECUTION_DESIGN_UNAVAILABLE'],
            explanation=('The release manifest cannot be built yet, so its integrity '
                         'cannot be verified.'),
            expected=expected, observed='No compiled execution design is available.',
            corrective_action=('Clear PUB-V2-03 first; integrity is then verified '
                               'automatically and needs no owner approval.'),
            owner_action=AUTOMATIC_ACTION, binding=binding)
    if manifest.get('unavailable'):
        return _requirement(
            PUB_05, status=NOT_VERIFIED,
            reason_codes=[str(manifest['unavailable'])],
            explanation=('The release manifest cannot be built yet, so its integrity '
                         'cannot be verified.'),
            expected=expected,
            observed=f"Blocked by {manifest['unavailable']}",
            corrective_action=('Clear the requirement named above; integrity is then '
                               'verified automatically and needs no owner approval.'),
            owner_action=AUTOMATIC_ACTION, binding=binding)
    if manifest.get('error'):
        return _requirement(
            PUB_05, status=NOT_VERIFIED,
            reason_codes=[str(manifest['error'])],
            explanation='The release manifest could not be built for verification.',
            expected=expected, observed=f"Build failed: {manifest['error']}",
            corrective_action=('Clear the requirements the manifest is built from '
                               '(PUB-V2-02 and PUB-V2-03); integrity is then verified automatically.'),
            owner_action=AUTOMATIC_ACTION, binding=binding)

    defects = list(manifest.get('defects') or ())
    if defects or not manifest.get('verified'):
        return _requirement(
            PUB_05, status=NOT_SATISFIED,
            reason_codes=['PUB_MANIFEST_INTEGRITY_FAILED', *defects],
            explanation=('The instrument that would be written does not verify '
                         'against its own policy, versions or pool identity.'),
            expected=expected,
            observed=(f"manifest={manifest.get('manifest_hash')}, "
                      f"policy={manifest.get('policy_hash')}, "
                      f"defects={', '.join(defects) or 'verify refused'}"),
            corrective_action='Re-adopt the execution policy in Stage 4 and verify again.',
            owner_action=AUTOMATIC_ACTION, binding=binding)

    publication = evidence.get('publication') or {}
    if publication.get('state') == 'INTEGRITY_FAILED':
        return _requirement(
            PUB_05, status=NOT_SATISFIED,
            reason_codes=['PUB_RELEASE_INTEGRITY_FAILED'],
            explanation='A persisted release for this assessment failed its integrity check.',
            expected=expected,
            observed=f"release={publication.get('release_id')} failed verification",
            corrective_action='Investigate the persisted release; a failed release is never overwritten.',
            owner_action=SERVICE_ACTION, binding=binding)

    return _ok(PUB_05,
               explanation=('The manifest, its policy, the question-version bindings '
                            'and the confirmed-pool identity all verify.'),
               expected=expected,
               observed=(f"manifest={manifest.get('manifest_hash')}, "
                         f"policy={manifest.get('policy_hash')}, "
                         f"release={manifest.get('release_id')}"),
               binding=binding,
               policy_ids=[str(manifest.get('policy_version') or '')][:1]
               if manifest.get('policy_version') else [])


# ---------------------------------------------------------------------------
# PUB-V2-06 — Publication service available
# ---------------------------------------------------------------------------

def _check_service(evidence: Mapping) -> dict:
    binding = _binding(evidence)
    service = evidence.get('service') or {}
    expected = ('The publication database is reachable, the publication principal '
                'holds the privileges it needs, and the publication service is '
                'operational. Infrastructure availability is not a property of the '
                'questionnaire.')
    if not service.get('available'):
        return _requirement(
            PUB_06, status=UNAVAILABLE,
            reason_codes=[str(service.get('reason') or 'PUB_PUBLICATION_SERVICE_UNAVAILABLE')],
            explanation=('The publication service cannot be reached or is not '
                         'correctly configured, so no publication transaction could commit.'),
            expected=expected,
            observed=str(service.get('detail') or 'publication principal unavailable'),
            corrective_action=('Check the publication database connection and the '
                               'publisher principal, then refresh verification. No '
                               'questionnaire change is required.'),
            owner_action=SERVICE_ACTION, binding=binding)
    return _ok(PUB_06,
               explanation='The publication database and principal are operational.',
               expected=expected,
               observed=f"principal={service.get('principal') or 'p1_cq_publisher'}, "
                        f"probe={service.get('probe') or 'assessment_owned'}",
               binding=binding)


# ---------------------------------------------------------------------------
# PUB-V2-07 — Valid target respondent configuration
# ---------------------------------------------------------------------------

def _check_target(evidence: Mapping) -> dict:
    binding = _binding(evidence)
    target = evidence.get('target') or {}
    expected = (f'A persisted respondent target between {MIN_RESPONDENT_TARGET} and '
                f'{MAX_RESPONDENT_TARGET}, bound to this assessment or its '
                f'campaign. The target is a planning figure: it does not have to '
                f'be reached before publication.')
    if target.get('error'):
        return _requirement(
            PUB_07, status=UNAVAILABLE, reason_codes=[str(target['error'])],
            explanation='The respondent target configuration could not be read.',
            expected=expected, observed=f"Read failed: {target['error']}",
            corrective_action='Retry verification; investigate the CQ database if it persists.',
            owner_action=SERVICE_ACTION, binding=binding)

    if not target.get('configured'):
        return _requirement(
            PUB_07, status=NOT_SATISFIED,
            reason_codes=['PUB_RESPONDENT_TARGET_NOT_CONFIGURED'],
            explanation='The owner has not yet configured how many respondents this study requires.',
            expected=expected, observed='No respondent target is persisted.',
            corrective_action='Set the required number of respondents in the respondent target control.',
            owner_action=OWNER_ACTION, binding=binding)

    quantity = target.get('quantity')
    if (not isinstance(quantity, int) or isinstance(quantity, bool)
            or quantity < MIN_RESPONDENT_TARGET or quantity > MAX_RESPONDENT_TARGET):
        return _requirement(
            PUB_07, status=NOT_SATISFIED,
            reason_codes=['PUB_RESPONDENT_TARGET_INVALID'],
            explanation='The persisted respondent target is not a valid positive quantity.',
            expected=expected, observed=f'respondent_target={quantity!r}',
            corrective_action=(f'Set a whole number between {MIN_RESPONDENT_TARGET} '
                               f'and {MAX_RESPONDENT_TARGET}.'),
            owner_action=OWNER_ACTION, binding=binding)

    return _ok(PUB_07,
               explanation='A valid respondent target is persisted and bound to this assessment.',
               expected=expected,
               observed=f'respondent_target={quantity} (bound to {target.get("source") or "assessment"})',
               binding=binding)


# ---------------------------------------------------------------------------
# Verdict
# ---------------------------------------------------------------------------

def decide(evidence: Mapping) -> dict:
    """Apply PUB-V2-01..07 to one evidence snapshot. Pure.

    ``eligible`` is derived here and nowhere else: it is true only when all seven
    requirements are ``SATISFIED``. A requirement that could not be evaluated is
    not a pass, and an ``UNAVAILABLE`` requirement is reported as an
    infrastructure state rather than as an invalid questionnaire.
    """
    binding = _binding(evidence)
    requirements = [
        _check_assessment(evidence),
        _check_pool(evidence),
        _check_routing(evidence),
        _check_completion(evidence),
        _check_integrity(evidence),
        _check_service(evidence),
        _check_target(evidence),
    ]
    by_id = {row['id']: row for row in requirements}
    satisfied = [row['id'] for row in requirements if row['status'] == SATISFIED]
    outstanding = [row['id'] for row in requirements if row['status'] != SATISFIED]
    eligible = not outstanding

    if eligible:
        verdict = 'ELIGIBLE'
    elif any(row['status'] == UNAVAILABLE for row in requirements):
        verdict = 'SERVICE_UNAVAILABLE'
    else:
        verdict = 'NOT_ELIGIBLE'

    meta = evidence.get('verification') or {}
    return {
        'contract_version': CONTRACT,
        'verdict': verdict,
        'eligible': eligible,
        'satisfied_count': len(satisfied),
        'total': len(requirements),
        'requirements': requirements,
        'outstanding': outstanding,
        # Kept for the existing consumers that read a flat blocker list. Each
        # entry names the requirement it belongs to, so the panel never has to
        # guess which of the seven a code came from.
        'blockers': [
            {'code': row['reason_codes'][0] if row['reason_codes'] else row['id'],
             'requirement': row['id'],
             'status': row['status'],
             'message': row['explanation'],
             'detail': row['corrective_action'],
             'blockers': [{'question_id': q} for q in row['affected_question_ids']]}
            for row in requirements if row['status'] != SATISFIED
        ],
        'verification': {
            'verified_at': meta.get('verified_at'),
            'correlation_id': meta.get('correlation_id'),
            'assessment_revision': binding.get('assessment_revision'),
            'confirmation_id': binding.get('confirmation_id'),
            'contract_version': CONTRACT,
        },
        'requirement_order': [code for code, _ in REQUIREMENTS],
    }


# ---------------------------------------------------------------------------
# Evidence collection
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def collect_evidence(*, actor_id, assessment_id, revision=None,
                     confirmation_id=None, publication_metadata=None,
                     target_reader=None, service_probe=None,
                     correlation_id=None) -> dict:
    """Read the evidence the seven requirements are judged on.

    Every read is individually guarded. A failure becomes an ``error`` on that
    slice of evidence -- which the corresponding requirement classifies as
    ``UNAVAILABLE`` or ``NOT_VERIFIED`` -- so one broken dependency cannot make
    the other six requirements unreadable.
    """
    from sqlalchemy import text

    actor = UUID(str(actor_id))
    assessment = UUID(str(assessment_id))
    evidence: dict[str, Any] = {
        'binding': {'assessment_revision': revision,
                    'confirmation_id': str(confirmation_id) if confirmation_id else None},
        'verification': {'verified_at': _now(),
                         'correlation_id': str(correlation_id or uuid4())},
    }

    # -- the assessment and its confirmation --------------------------------
    record: dict[str, Any] = {}
    try:
        from sitewise.db.m2_session import m2_session_for
        with m2_session_for(actor) as session:
            row = session.execute(text(
                'SELECT id, owner_user_id, revision, confirmed_revision '
                'FROM public.m2_assessments WHERE id = :a'),
                {'a': str(assessment)}).mappings().first()
            if row is None:
                record = {'exists': False}
            else:
                confirmed = session.execute(text(
                    'SELECT id FROM public.m2_confirmation_snapshots '
                    'WHERE assessment_id = :a AND assessment_revision = :r '
                    'ORDER BY created_at DESC LIMIT 1'),
                    {'a': str(assessment), 'r': row['revision']}).mappings().first()
                # The context binding is read by the confirmed-context loader in
                # the pool step below, which is the loader publication itself
                # uses. Reading it here from a second query would be a second
                # definition of "the bound context".
                record = {
                    'exists': True,
                    'owned': str(row['owner_user_id']) == str(actor),
                    'owner_user_id': str(row['owner_user_id']),
                    'revision': row['revision'],
                    'confirmed_revision': row['confirmed_revision'],
                    'confirmation_id': str(confirmed['id']) if confirmed else None,
                    'context_id': None,
                    'context_packet_hash': None,
                }
    except Exception as exc:  # noqa: BLE001 - evidence, not a crash
        record = {'error': f'{type(exc).__name__}'}
    evidence['assessment'] = record

    resolved_revision = record.get('revision') if record.get('revision') is not None else revision
    resolved_confirmation = record.get('confirmation_id') or confirmation_id
    evidence['binding'] = {
        'assessment_revision': resolved_revision,
        'confirmation_id': str(resolved_confirmation) if resolved_confirmation else None,
    }

    # -- confirmed pool ------------------------------------------------------
    pool_questions: list = []
    pool_record: dict[str, Any] = {}
    try:
        from sitewise.db.m2_session import get_m2_engine, m2_session_for
        from sitewise.project1.qg_v7_input import load_confirmed_context
        from sitewise.services.confirmed_question_pool import build
        binding = load_confirmed_context(get_m2_engine(), actor_id=actor,
                                         assessment_id=assessment)
        with m2_session_for(actor) as session:
            pool = build(session=session, actor_id=actor, assessment_id=assessment,
                         revision=binding['revision'],
                         confirmation_id=binding['confirmation_id'])
        pool_questions = list(pool.get('questions') or ())
        pool_record = {'questions': pool_questions, 'count': len(pool_questions),
                       'excluded_count': len(pool.get('excluded_candidates') or ())}
        evidence['binding'] = {
            'assessment_revision': binding['revision'],
            'confirmation_id': str(binding['confirmation_id']),
        }
        # Only the *context* binding is taken from the confirmed-context loader.
        # ``revision`` and ``confirmed_revision`` stay as the assessment row
        # reported them: overwriting them here would make PUB-V2-01's "current
        # revision is the confirmed revision" check compare a value with itself,
        # so an unconfirmed revision would verify as confirmed.
        assessment_record = dict(evidence['assessment'] or {})
        if not assessment_record.get('error'):
            assessment_record.update({
                'confirmation_id': str(binding['confirmation_id']),
                'context_id': binding.get('context_id'),
                'context_packet_hash': binding.get('context_packet_hash'),
            })
            evidence['assessment'] = assessment_record
    except Exception as exc:  # noqa: BLE001
        pool_record = {'error': f'{type(exc).__name__}: {exc}'}
    evidence['pool'] = pool_record

    # -- routing design ------------------------------------------------------
    routing_record: dict[str, Any] = {}
    try:
        from sitewise.db.m2_session import get_m2_engine
        from sitewise.db.routing_session import routing_session_for
        from sitewise.services.confirmed_routing_policy import assemble
        from sitewise.project1.contracts import WorkflowHeld
        binding = evidence['binding']
        with routing_session_for(actor) as session:
            resolved = assemble(session, get_m2_engine(), actor_id=actor,
                                assessment_id=assessment,
                                expected_revision=binding['assessment_revision'])
        bundle = resolved.get('bundle') or {}
        design = bundle.get('design') or {}
        routing_record = {
            'ready': bool(resolved.get('ready')),
            'blockers': list(resolved.get('blockers') or ()),
            'design': design,
            'design_digest': bundle.get('design_digest'),
            'question_count': len(bundle.get('question_versions') or ()) or len(pool_questions),
        }
        nodes = design.get('questions') or ()
        routing_record['independent_count'] = sum(
            1 for node in nodes if not (node.get('applicability') or ()))
        routing_record['conditional_count'] = sum(
            1 for node in nodes if (node.get('applicability') or ()))
    except WorkflowHeld as exc:
        routing_record = {'ready': False,
                          'blockers': [{'reason': str(exc)}],
                          'question_count': len(pool_questions)}
    except Exception as exc:  # noqa: BLE001
        routing_record = {'error': f'{type(exc).__name__}: {exc}'}
    evidence['routing'] = routing_record

    # -- release manifest ----------------------------------------------------
    evidence['manifest'] = _manifest_evidence(actor, assessment, evidence, pool_questions)

    # -- persisted publication ----------------------------------------------
    evidence['publication'] = _publication_evidence(publication_metadata, actor, assessment)

    # -- publication service -------------------------------------------------
    evidence['service'] = _service_evidence(service_probe)

    # -- respondent target ---------------------------------------------------
    evidence['target'] = _target_evidence(target_reader, actor, assessment)

    return evidence


def _manifest_evidence(actor, assessment, evidence, pool_questions) -> dict:
    """Build the exact release the publish would write, and verify it.

    The builder is the publication path's own resolver
    (``dynamic_cq_publication.resolve_source``), so "integrity verifies" here
    means the same thing it means inside the publication transaction. Nothing is
    written.

    A refusal that belongs to another requirement is reported as
    ``unavailable`` (and therefore ``NOT_VERIFIED``), never as an integrity
    failure: telling the owner "the manifest failed integrity" when the real
    cause is a missing routing disposition sends them to the wrong screen.
    """
    routing = evidence.get('routing') or {}
    if routing.get('error') or not routing.get('ready') or not routing.get('design'):
        return {'unavailable': 'PUB_EXECUTION_DESIGN_UNAVAILABLE'}
    if not pool_questions:
        return {'unavailable': 'PUB_CONFIRMED_POOL_EMPTY'}
    from sitewise.domain.customer_questionnaire import digest
    from sitewise.services import cq_release_builder as builder
    from sitewise.services.dynamic_cq_publication import resolve_source
    try:
        source = resolve_source(str(assessment), str(actor))
        if source is None:
            return {'unavailable': 'PUB_DYNAMIC_POOL_REQUIRED'}
        manifest, policy, _binding, _notice = source
        return {
            'built': True,
            'verified': True,
            'manifest_hash': digest(manifest),
            'policy_hash': digest(policy),
            'policy_version': policy.get('version'),
            'release_id': str(builder.release_id_for(digest(manifest))),
            'question_count': len(manifest.get('questions') or ()),
            'defects': [],
        }
    except Exception as exc:  # noqa: BLE001 - a refusal is evidence
        code = str(getattr(exc, 'code', '') or '')
        # Refusals raised by the resolution belong to an earlier requirement.
        if code in _RESOLUTION_REFUSALS:
            return {'unavailable': code}
        return {'built': False, 'verified': False,
                'defects': [code or type(exc).__name__],
                'detail': f'{type(exc).__name__}: {exc}'[:400]}


#: Refusal codes from ``resolve_source`` that are not integrity failures. Each is
#: already reported by the requirement that owns it.
_RESOLUTION_REFUSALS = frozenset({
    'CQ_CONFIRMED_POOL_REQUIRED',
    'CQ_ADOPTED_WHOLE_POOL_ROUTING_REQUIRED',
    'CQ_DEFERRED_RESEARCH_REVIEW_REQUIRED',
    'CQ_SYNTHETIC_ONLY_EGD_POLICY_REQUIRED',
    'CQ_ADOPTED_EGD_SYNTHETIC_POLICY_REQUIRED',
    'RD_CURRENT_REVISION_REQUIRED',
    'CONFIRMED_POOL_CONTEXT_STALE',
})


def _publication_evidence(publication_metadata, actor, assessment) -> dict:
    if publication_metadata is None:
        try:
            from sitewise.services import cq_publication_metadata
            publication_metadata = cq_publication_metadata.publication_metadata(
                actor, assessment)
        except Exception as exc:  # noqa: BLE001
            return {'state': 'UNAVAILABLE', 'reason': type(exc).__name__}
    if publication_metadata.get('state') == 'UNAVAILABLE':
        return {'state': 'UNAVAILABLE',
                'reason': publication_metadata.get('reason')}
    record = (publication_metadata.get('assessments') or {}).get(str(assessment)) or {}
    return {'state': record.get('state') or 'NOT_PUBLISHED',
            'release_id': record.get('release_id'),
            'manifest_hash': record.get('manifest_hash'),
            'release_complete': record.get('release_complete'),
            'is_current_for_revision': record.get('is_current_for_revision')}


def _service_evidence(service_probe) -> dict:
    if service_probe is not None:
        return service_probe()
    try:
        from sqlalchemy import text
        from sitewise.repositories.cq_repository import get_publication_engine
        engine = get_publication_engine()
        with engine.connect() as connection:
            connection.execute(text('SELECT 1'))
        return {'available': True, 'principal': 'p1_cq_publisher',
                'probe': 'connect + SELECT 1'}
    except Exception as exc:  # noqa: BLE001 - availability is evidence
        code = getattr(exc, 'code', None) or 'PUB_PUBLICATION_SERVICE_UNAVAILABLE'
        return {'available': False, 'reason': str(code),
                'detail': f'{type(exc).__name__}: {exc}'[:400]}


def _target_evidence(target_reader, actor, assessment) -> dict:
    if target_reader is not None:
        return target_reader(actor, assessment)
    try:
        from sitewise.services.cq_publication_target_service import read_target
        return read_target(actor, assessment)
    except Exception as exc:  # noqa: BLE001
        return {'error': f'{type(exc).__name__}: {exc}'}


def verify(*, actor_id, assessment_id, revision=None, confirmation_id=None,
           correlation_id=None, **kwargs) -> dict:
    """Collect evidence and return the authoritative seven-requirement verdict."""
    evidence = collect_evidence(
        actor_id=actor_id, assessment_id=assessment_id, revision=revision,
        confirmation_id=confirmation_id, correlation_id=correlation_id, **kwargs)
    return decide(evidence)


__all__ = [
    'CONTRACT', 'MAX_CONFIRMED_QUESTIONS', 'NAMES', 'NOT_SATISFIED',
    'NOT_VERIFIED', 'PUB_01', 'PUB_02', 'PUB_03', 'PUB_04', 'PUB_05', 'PUB_06',
    'PUB_07', 'REQUIREMENTS', 'SATISFIED', 'STATUSES', 'UNAVAILABLE',
    'analyse_journeys', 'collect_evidence', 'decide', 'verify',
]
