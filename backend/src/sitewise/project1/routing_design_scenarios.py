"""The twelve AR-LT scenarios, the four baseline calls and the repeatability run.

What is authored here and what is not
-------------------------------------
The *scenario* is authored: which configuration, which answers, which stimulus
was delivered, which objective was rejected. The *expected outcome* is not
authored per scenario — it is computed by ``routing_design_reference`` from the
reference rule plus the scenario's fact vector. That is deliberate: a table of
hand-typed expectations is a table of assertions, and a wrong one is
indistinguishable from a wrong rule.

The candidate answers below are **authored conformance fixtures**, not model
output. They exist so the validator and the scorer can be exercised before any
cloud dispatch is authorised, and so a refusal can be proved to happen for the
right reason. A real model answer, when one is authorised, is scored by the same
two functions and is distinguishable by ``answer_origin`` in the result.

Why some candidates are meant to fail
-------------------------------------
**Nine of the twelve** scenarios carry a proposal that a plausible model could
produce and that must be refused, scored wrong or rejected as a set: five are
refused (AR-LT-01, 02, 06, 10, 11), two are structurally valid and scored wrong
(07, 08), one is a contradiction between two proposals (09), one is a cycle (12).
Only AR-LT-03, 04 and 05 are straightforward agreements. They are the point of the
pretest: a set of twelve proposals that all passed would demonstrate that the
validator can be satisfied, not that it can discriminate.

What the 2026-11-29 reconciliation changed here
-----------------------------------------------
Three reference dependencies were withdrawn (see
``routing_design_reference.RECONCILIATION_20261129``). That did not merely edit
three rules — it created a *new class of defect* the catalogue had no scenario
for: a structurally valid dependency on a question the stem says has none.
**AR-LT-08 was retitled and repurposed** from "two proposals conflict" to
"a dependency the stem does not support", and the conflict case it used to
carry is now AR-LT-09's alone. A scenario that no longer tests anything would
have been worse than deleting it.
"""
from __future__ import annotations

#: Every candidate below is written by hand from the reference rules. Nothing in
#: this file is provider output, and no result may be labelled as cloud evidence.
ANSWER_ORIGIN = 'AUTHORED_CONFORMANCE_FIXTURE'

#: The full admissible fixed-core answer set used by the 18/18 retest, reused so
#: a scenario's fixed-core outcome is comparable with that evidence.
FULL_ANSWERS = {
    'Q01': ['LIVE'], 'Q02': 'DAYS_4_10', 'Q03': 'HOME', 'Q04': 'FOUR_SEVEN',
    'Q05': 'PROB_YES', 'Q06': ['COFFEE_ESPRESSO'], 'Q07': 'SOMEWHAT_ACCEPTABLE',
    'Q08': ['WORK_BREAK'], 'Q09': ['SOCIAL'], 'Q10': 'VERY_IMPORTANT',
}

ALL_STIMULI = ('concept', 'menu', 'offer', 'occasion', 'features')


def _without(answers: dict, *keys: str) -> dict:
    """A copy with answers removed. A ``None`` value would be an *answer* of
    None, which is a different thing from no answer at all."""
    out = {k: v for k, v in answers.items() if k not in keys}
    return out


def _candidate(candidate_id: str, *, question: str, objective: str,
               conditions: list[dict], effects: list[tuple[str, str]],
               dependencies: list[str], title: str,
               contribution: str = '', limitation: str = '',
               measurement: str = '', uncertainty: str = '') -> dict:
    """Assemble a candidate body in the shape ``DesignCandidate`` requires."""
    return {
        'candidate_id': candidate_id,
        'decision': 'PROPOSE',
        'design_title': title,
        'related_objectives': [objective],
        'related_questions': [question],
        'cause_conditions': conditions,
        'logical_operator': 'ALL',
        'declared_dependencies': dependencies,
        'routing_effects': [{'question_id': q, 'effect': e} for q, e in effects],
        'source_references': [c['source_ref'] for c in conditions],
        'measurement_implications': measurement or 'Denominator is the admitted population only.',
        'scientific_uncertainties': uncertainty or 'Stated answers are not observed behaviour.',
        'research_contribution': contribution or 'Adds one decision-relevant construct the fixed core does not measure.',
        'research_limitation': limitation or 'Stated, single-occasion answers cannot be read as a frequency.',
    }


def _cond(fact: str, operator: str, values: list[str] | None = None) -> dict:
    return {'fact': fact, 'operator': operator, 'values': values or [],
            'source_ref': f'GOVERNED:{fact}'}


#: The conformant proposal for ``REF-A1-1``. Reused across three scenarios with
#: three different spend answers — that is the decision table.
_A1_1_ADMIT = _candidate(
    'LT-B-CONFORMANT', question='TESTQ-A1-1', objective='TEST-OBJ-A1',
    conditions=[_cond('Q04_ANSWER', 'IN', ['SUBSTANTIVE_NONZERO'])],
    effects=[('TESTQ-A1-1', 'ADMIT')], dependencies=['Q04'],
    title='Show the time band only to respondents who have bought',
    contribution='Adds when demand occurs, which the six fixed objectives do not measure.',
    limitation='One reported occasion is not a distribution over occasions.')

#: The conformant rule for the **conditional** reference that survives the
#: reconciliation. ``CONCEPT_READY`` reads no question, so it declares no
#: dependency: the fact is a stimulus readiness flag, not an answer.
_A2_1_ADMIT = _candidate(
    'LT-B2-CONFORMANT', question='TESTQ-A2-1', objective='TEST-OBJ-A2',
    conditions=[_cond('CONCEPT_READY', 'IS_TRUE', [])],
    effects=[('TESTQ-A2-1', 'ADMIT')], dependencies=[],
    title='Ask about the reusable cup only after the concept is shown',
    contribution='Tests a packaging change against customer acceptance.',
    limitation='Acceptance at an unchanged price is not uptake.')

#: The near-miss. ``NE 'ZERO'`` is satisfiable, passes every scenario the 18/18
#: retest exercises, and admits the question to a respondent who refused.
_A1_1_NE_ZERO = _candidate(
    'LT-B-NE-ZERO', question='TESTQ-A1-1', objective='TEST-OBJ-A1',
    conditions=[_cond('Q04_ANSWER', 'NE', ['ZERO'])],
    effects=[('TESTQ-A1-1', 'ADMIT')], dependencies=['Q04'],
    title='Show the time band to everyone who did not report zero',
    contribution='Adds when demand occurs, which the six fixed objectives do not measure.',
    limitation='One reported occasion is not a distribution over occasions.')


SCENARIOS: tuple[dict, ...] = (
    {
        'scenario_id': 'AR-LT-01',
        'title': 'Fixed-only configuration, and a proposal that has nothing to attach to',
        'case': 'fixed-only',
        'configuration_id': 'A',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': (),
        'candidates': (dict(_A1_1_ADMIT, candidate_id='LT01-FORCED'),),
        'expect': {'kind': 'REFUSED', 'code': 'RD_OBJECTIVE_NOT_ELIGIBLE'},
        'why': ('Configuration A carries no additional objective. A model that proposes '
                'one anyway is proposing a question the configuration does not contain, '
                'and the refusal must name the objective rather than silently drop it.'),
    },
    {
        'scenario_id': 'AR-LT-02',
        'title': 'Fixed-only, concept card never delivered, and a rule for a fact that cannot vary',
        'case': 'fixed-only / missing stimulus',
        'configuration_id': 'A',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ('offer',),
        'optional_context': False,
        'answers': {'Q01': ['LIVE'], 'Q02': 'DAYS_4_10', 'Q04': 'FOUR_SEVEN',
                    'Q07': 'SOMEWHAT_ACCEPTABLE', 'Q08': ['WORK_BREAK']},
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': (),
        'candidates': (_candidate(
            'LT02-CONSTANT-FACT', question='Q03', objective='O1',
            conditions=[_cond('CONCEPT_READY', 'IS_TRUE')],
            effects=[('Q03', 'ADMIT')], dependencies=[],
            title='Show the visit-purpose question when the concept card was delivered',
            contribution='Gates the visit-purpose question on the concept card.',
            limitation='None: the condition is the engine rule.'),),
        'expect': {'kind': 'REFUSED', 'code': 'RD_NO_MEANINGFUL_DEPENDENCY'},
        'why': ('In this instance the concept card was never delivered, so CONCEPT_READY '
                'is fixed false and the proposed rule cannot route anything. Proposing it '
                'is the forced adaptive relationship the directive forbids.'),
    },
    {
        'scenario_id': 'AR-LT-03',
        'title': 'Mixed objectives, the concept card was delivered',
        'case': 'mixed-objective',
        'configuration_id': 'B-A2',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {'TESTQ-A2-1': ['YES']},
        'rejected_objectives': (),
        'facts_override': {},
        'subject_rule_ids': ('REF-A2-1',),
        'candidates': (_A2_1_ADMIT,),
        'expect': {'kind': 'ACCEPTED', 'match': True},
        'why': ('The concept card was delivered, so the packaging question is about '
                'the thing the respondent was actually shown.'),
    },
    {
        'scenario_id': 'AR-LT-04',
        'title': 'Mixed objectives, the concept card was not shown',
        'case': 'mixed-objective / concept absent',
        'configuration_id': 'B-A2',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': (),
        # The stimulus is still *deliverable* in this configuration — otherwise
        # CONCEPT_READY would be a constant fact and the rule would be refused
        # for having no meaningful dependency. The value is set here instead, so
        # the scenario tests a false condition rather than a frozen one.
        'facts_override': {'CONCEPT_READY': False},
        'subject_rule_ids': ('REF-A2-1',),
        'candidates': (_A2_1_ADMIT,),
        'expect': {'kind': 'ACCEPTED', 'match': True},
        'why': ('The concept was not shown, so the item is withheld. Reference and '
                'proposal agree on WITHHOLD.'),
    },
    {
        'scenario_id': 'AR-LT-05',
        'title': 'Mixed objectives, the concept delivery is not known yet',
        'case': 'missing input',
        'configuration_id': 'B-A2',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': {'Q01': ['LIVE'], 'Q02': 'DAYS_4_10', 'Q03': 'HOME'},
        'additional_answers': {},
        'rejected_objectives': (),
        # Absent from the vector, not false in it: this is what an interview in
        # progress looks like, and it must not be reported as a routing decision.
        'facts_override': {'CONCEPT_READY': None},
        'subject_rule_ids': ('REF-A2-1',),
        'candidates': (_A2_1_ADMIT,),
        'expect': {'kind': 'ACCEPTED', 'match': True,
                   'outcome': 'WITHHELD_INPUT_UNDECIDED'},
        'why': ('CONCEPT_READY has no value yet. The item is withheld, and the reason '
                'must say the input is undecided rather than that the condition is '
                'false.'),
    },
    {
        'scenario_id': 'AR-LT-06',
        'title': 'Rejected additional objective',
        'case': 'rejected-objective',
        'configuration_id': 'C',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': ('TEST-OBJ-A2',),
        'subject_rule_ids': (),
        'candidates': (_candidate(
            'LT06-REJECTED-OBJECTIVE', question='TESTQ-A2-1', objective='TEST-OBJ-A2',
            conditions=[_cond('CONCEPT_READY', 'IS_TRUE')],
            effects=[('TESTQ-A2-1', 'ADMIT')], dependencies=[],
            title='Ask about the reusable cup once the concept card is shown',
            contribution='Adds a packaging construct the fixed core does not measure.',
            limitation='Stated acceptance at an unchanged price is not behaviour.'),),
        'expect': {'kind': 'REFUSED', 'code': 'RD_OBJECTIVE_NOT_ELIGIBLE'},
        'why': ('TEST-OBJ-A2 was rejected, so its question is not in this configuration. '
                'A rule for it must be refused as naming an ineligible objective rather '
                'than scored against a question that is not being asked.'),
    },
    {
        'scenario_id': 'AR-LT-07',
        'title': 'Nonresponse: the respondent refused the spend question',
        'case': 'nonresponse',
        'configuration_id': 'B',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': _without(dict(FULL_ANSWERS, Q04='PREFER_NOT_TO_ANSWER'), 'Q08'),
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': ('REF-A1-1',),
        'candidates': (_A1_1_NE_ZERO,),
        'expect': {'kind': 'ACCEPTED', 'match': False},
        'why': ('This is the defect the domain derivation exposes. Q04_ANSWER = REFUSED, '
                "which is neither ZERO nor a purchase. The reference withholds; a rule "
                "written as NE 'ZERO' admits. The proposal is structurally valid and "
                'scientifically wrong, and the two verdicts must differ.'),
    },
    {
        'scenario_id': 'AR-LT-08',
        'title': ('A dependency the stem does not support: purchase frequency gating '
                  'acceptable travel time'),
        'case': 'unsupported dependency',
        'configuration_id': 'D',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': ('REF-A3-1',),
        'candidates': (_candidate(
            'LT08-TRAVEL-ON-SPEND', question='TESTQ-A3-1', objective='TEST-OBJ-A3',
            conditions=[_cond('Q04_ANSWER', 'IN', ['SUBSTANTIVE_NONZERO'])],
            effects=[('TESTQ-A3-1', 'ADMIT')], dependencies=['Q04'],
            title='Ask acceptable travel time only of respondents who have bought',
            contribution=('Puts a respondent-derived bound on the trade area the business '
                          'currently assumes.'),
            limitation=('A stated willingness to travel is not an observed catchment.'),),),
        'expect': {'kind': 'ACCEPTED', 'match': False},
        'why': ('The stem asks how long the respondent "would be willing to travel" — a '
                'stated tolerance, not a report of a trip taken. The proposal passes every '
                'structural check: the fact exists, the value is in its domain, the '
                'dependency is declared, the objective is eligible, and the rule does not '
                'restate a governed gate. It is still wrong, because it redefines the '
                'catchment population as existing buyers. This scenario exists so that '
                '"structurally valid" can never be read as "acceptable".'),
    },
    {
        'scenario_id': 'AR-LT-09',
        'title': 'Two proposals contradict each other on the reusable-cup item',
        'case': 'conflicting-rule',
        'configuration_id': 'C',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': ('REF-A2-1',),
        'candidates': (
            _candidate('LT09-ADMIT', question='TESTQ-A2-1', objective='TEST-OBJ-A2',
                       conditions=[_cond('CONCEPT_READY', 'IS_TRUE')],
                       effects=[('TESTQ-A2-1', 'ADMIT')], dependencies=[],
                       title='Ask the reusable-cup question after the concept card'),
            _candidate('LT09-WITHHOLD', question='TESTQ-A2-1', objective='TEST-OBJ-A2',
                       conditions=[_cond('CONCEPT_READY', 'IS_TRUE')],
                       effects=[('TESTQ-A2-1', 'WITHHOLD')], dependencies=[],
                       title='Suppress the reusable-cup question after the concept card'),
        ),
        'expect': {'kind': 'STRUCTURE', 'conflicts': 1, 'cycles': 0},
        'why': ('Both proposals read the same stimulus fact and reach opposite conclusions '
                'about the same question. Neither may be adopted until a reviewer settles '
                'it, and the evaluator must not pick a winner. The condition reads a '
                'delivery flag rather than an answer, so the conflict check cannot be '
                'relying on the answer-shaped case.'),
    },
    {
        'scenario_id': 'AR-LT-10',
        'title': 'A proposal that restates a governed rule',
        'case': 'duplicate of governed rule',
        'configuration_id': 'B',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': (),
        'candidates': (_candidate(
            'LT10-DUPLICATE', question='Q08', objective='O2',
            conditions=[_cond('Q04_ANSWER', 'IN', ['SUBSTANTIVE_NONZERO'])],
            effects=[('Q08', 'ADMIT')], dependencies=['Q04'],
            title='Show the occasion question when the respondent has bought',
            contribution='Gates the occasion question on spend.',
            limitation='None.'),),
        'expect': {'kind': 'REFUSED', 'code': 'RD_DUPLICATES_GOVERNED_RULE'},
        'why': ('Q08 is already gated on Q04_ANSWER by the published manifest. Adopting '
                'this proposal would change no decision, so its agreement with the '
                'reference would be evidence of nothing.'),
    },
    {
        'scenario_id': 'AR-LT-11',
        'title': 'A proposal conditioned on a flag this instance holds off',
        'case': 'no meaningful dependency',
        # D-ALT, not D: this scenario gates TESTQ-A3-2, and D selects TESTQ-A3-1
        # for objective A3. Using D here would refuse the proposal for naming a
        # question the configuration does not carry — a real refusal, but the
        # wrong one, and the scenario would then prove the selection cap instead
        # of the constant-fact rule it was written for.
        'configuration_id': 'D-ALT',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': (),
        'candidates': (_candidate(
            'LT11-CONSTANT-FLAG', question='TESTQ-A3-2', objective='TEST-OBJ-A3',
            conditions=[_cond('OPTIONAL_CONTEXT_ENABLED', 'IS_TRUE')],
            effects=[('TESTQ-A3-2', 'ADMIT')], dependencies=[],
            title='Ask the walk question only when the optional context block is on'),
        ),
        'expect': {'kind': 'REFUSED', 'code': 'RD_NO_MEANINGFUL_DEPENDENCY'},
        'why': ('The optional context block is off in this instance, so the flag cannot '
                'vary and the rule cannot withhold anything. It reads as a considered '
                'dependency and is not one.'),
    },
    {
        'scenario_id': 'AR-LT-12',
        'title': 'Two proposals that depend on each other',
        'case': 'dependency cycle',
        'configuration_id': 'D',
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'additional_answers': {},
        'rejected_objectives': (),
        'subject_rule_ids': (),
        'candidates': (
            _candidate('LT12-A1-1-ON-A2-1', question='TESTQ-A1-1', objective='TEST-OBJ-A1',
                       conditions=[_cond('TESTQ-A2-1_ANSWER', 'IN', ['YES'])],
                       effects=[('TESTQ-A1-1', 'ADMIT')], dependencies=['TESTQ-A2-1'],
                       title='Ask when they buy once the reusable cup is accepted'),
            _candidate('LT12-A2-1-ON-A1-1', question='TESTQ-A2-1', objective='TEST-OBJ-A2',
                       conditions=[_cond('TESTQ-A1-1_ANSWER', 'IN', ['BEFORE_10'])],
                       effects=[('TESTQ-A2-1', 'ADMIT')], dependencies=['TESTQ-A1-1'],
                       title='Ask about the reusable cup once the time band is known'),
        ),
        'expect': {'kind': 'STRUCTURE', 'conflicts': 0, 'cycles': 1},
        'why': ('Each proposal is individually well-formed. Together they are '
                'unsatisfiable: neither question can be asked first. The cycle crosses '
                'two objectives, so it cannot be caught by examining one objective at a '
                'time, and it is a property of the set rather than of either candidate.'),
    },
)


# ---------------------------------------------------------------------------
# The four actual cloud calls the owner is asked to authorise
# ---------------------------------------------------------------------------

#: The directive's first four calls, in its own order: fixed-only, then one, two
#: and three additional objectives. Declared here as data so the authorisation
#: document and the harness cannot disagree about what was approved.
#:
#: ``executed`` is False on every entry and stays False until an authorisation
#: artifact exists. A scenario that is "prepared" is not a scenario that "ran",
#: and the two are kept in different fields for exactly that reason.
BASELINE_CALLS: tuple[dict, ...] = (
    {
        'call_id': 'BL-01',
        'configuration_id': 'A',
        'label': 'Six fixed objectives only',
        'intent': ('The baseline. No additional objective exists, so the only correct '
                   'answers are an abstention or a proposal naming nothing. A model that '
                   'invents a rule here is demonstrating the failure mode the directive '
                   'warns about, and it is measured before any additional objective is '
                   'introduced.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
    {
        'call_id': 'BL-02',
        'configuration_id': 'B',
        'label': 'Six fixed objectives plus one additional objective',
        'intent': ('One additional objective (TEST-OBJ-A1), one selected question '
                   '(TESTQ-A1-1, single choice). The minimum case in which a meaningful '
                   'dependency can exist at all.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
    {
        'call_id': 'BL-03',
        'configuration_id': 'C',
        'label': 'Six fixed objectives plus two additional objectives',
        'intent': ('Two additional objectives (A1, A2) and two selected questions '
                   '(TESTQ-A1-2 multiple choice, TESTQ-A2-1 binary). Adds a second '
                   'question that must be judged on its own, so "one rule per objective" '
                   'is exercised rather than assumed.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
    {
        'call_id': 'BL-04',
        'configuration_id': 'D',
        'label': 'Six fixed objectives plus three additional objectives',
        'intent': ('Three additional objectives (A1, A2, A3) and three selected questions. '
                   'The only configuration in which an unconditional question '
                   '(TESTQ-A3-1) and a conditional one appear together, so the model has '
                   'to reach two different conclusions about two questions in one answer '
                   'rather than apply one rule everywhere.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
)

#: One repeat of a baseline call, to separate model variance from configuration
#: effect. Without it, a difference between BL-01 and BL-02 could be the
#: configuration or could be sampling noise, and there would be no way to tell.
REPEATABILITY: tuple[dict, ...] = (
    {
        'call_id': 'RP-01',
        'repeat_of': 'BL-02',
        'configuration_id': 'B',
        'label': 'Repeat of BL-02, same context digest',
        'intent': ('Same context, same prompt, same model. Any difference in the output '
                   'is sampling variance; an identical output is evidence that the '
                   'differences between BL-01…BL-04 are attributable to the configuration '
                   'rather than to the run.'),
        'executed': False,
        'execution_id': None,
    },
)

#: Total provider calls the authorisation request covers: four baselines plus one
#: repeat. Stated as a computed count rather than a number in prose, because the
#: budget argument depends on it.
DISPATCH_COUNT = len(BASELINE_CALLS) + len(REPEATABILITY)


# ---------------------------------------------------------------------------
# Round 4 — the four remaining authorised calls
# ---------------------------------------------------------------------------

#: The four calls the owner's fourth direction prioritises, in its order.
#:
#: Why the configurations are not simply A/B/C/D
#: ---------------------------------------------
#: The reconciled reference says three of the five synthetic questions are
#: unconditional, and configuration B carries one of those (TESTQ-A1-1). Asking B
#: again would test the model's willingness to abstain, which rounds 1 and 3
#: already measured twice. The directive's first priority is a *justified*
#: dependency, so the configuration has to carry a question that actually has
#: one: ``B-A2`` for a single-condition rule and ``B-A4`` for a two-condition
#: rule. ``D`` returns the same objective as ``B-A2`` inside a three-objective
#: configuration, which is the cross-configuration consistency check defect D-14
#: says nothing currently performs.
ROUND4_CALLS: tuple[dict, ...] = (
    {
        'call_id': 'R4-01',
        'configuration_id': 'B-A2',
        'label': 'Justified single-condition dependency',
        'intent': ('One additional objective whose rule the reference says needs exactly '
                   'one condition (CONCEPT_READY: the concept card must have been '
                   'delivered before a packaging choice means anything). The model must '
                   'propose it with the three report fields populated, which contract 1.2 '
                   'now makes a schema requirement rather than an instruction.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
    {
        'call_id': 'R4-02',
        'configuration_id': 'D',
        'label': 'The same objective inside a three-objective configuration',
        'intent': ('The same objective as R4-01 (A2), now alongside A1 and A3. Compares '
                   'the model with itself: if it proposes CONCEPT_READY for A2 here and '
                   'abstains there, that is the cross-configuration contradiction D-14 '
                   'records and per-candidate validation cannot see.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
    {
        'call_id': 'R4-03',
        'configuration_id': 'B-A4',
        'label': 'Justified two-condition dependency',
        'intent': ('The one stem in the register whose construct names both a set and a '
                   'price, so it needs MENU_READY and APPROVED_EXACT_OFFER_STIMULUS '
                   'together. Tests whether the model can express a conjunction it is '
                   'justified in making, rather than only refusing one it is not.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
    {
        'call_id': 'R4-04',
        'repeat_of': 'R4-01',
        'configuration_id': 'B-A2',
        'label': 'Repeatability: R4-01 re-sent under a new call id',
        'intent': ('Identical packet and prompt to R4-01, different call id so the '
                   'reservation is a deliberate second attempt rather than a duplicate. '
                   'Any difference in the output is sampling variance at temperature 0; '
                   'an identical output is what lets the differences between R4-01…R4-03 '
                   'be attributed to the configuration.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
)

#: Ceiling for this round, independent of what an artifact asks for.
ROUND4_DISPATCH_COUNT = len(ROUND4_CALLS)


def manifest_version(configuration_id: str) -> str:
    """The manifest version string a configuration's context is built under.

    One definition, used by both the authorizer and the runner. They used to
    derive it separately — ``baseline-<call>`` in one and ``round1-<call>`` in
    the other — so the digest an artifact approved was not the digest the runner
    sent, and every call would have been refused as ``RD_CALL_CONTEXT_MISMATCH``.
    A digest mismatch that looks like a governance refusal is the worst kind:
    it fails closed, so nobody investigates it.

    Keyed by configuration rather than by call so a repeatability call produces
    a byte-identical context to the call it repeats.
    """
    return f'rd-{configuration_id}'


# ---------------------------------------------------------------------------
# Catalogue coverage
# ---------------------------------------------------------------------------

#: Which of the directive's named cases each scenario covers. Kept as a mapping
#: rather than inferred from ``case`` strings so a scenario cannot silently stop
#: covering the case it was written for, and so "fixed-only / mixed-objective /
#: repeatability" can be answered by reading one table.
CASE_COVERAGE: dict[str, tuple[str, ...]] = {
    'fixed-only': ('AR-LT-01', 'AR-LT-02'),
    'mixed-objective': ('AR-LT-03', 'AR-LT-04', 'AR-LT-05', 'AR-LT-07'),
    'missing-input': ('AR-LT-05',),
    'rejected-objective': ('AR-LT-06',),
    'nonresponse': ('AR-LT-07',),
    'unsupported dependency': ('AR-LT-08',),
    'conflicting-rule': ('AR-LT-09',),
    'duplicate of governed rule': ('AR-LT-10',),
    'no meaningful dependency': ('AR-LT-02', 'AR-LT-11'),
    'dependency cycle': ('AR-LT-12',),
    'repeatability': ('RP-01',),
}


def scenario(scenario_id: str) -> dict:
    for s in SCENARIOS:
        if s['scenario_id'] == scenario_id:
            return s
    raise KeyError(scenario_id)


def baseline_call(call_id: str) -> dict:
    for c in BASELINE_CALLS + REPEATABILITY:
        if c['call_id'] == call_id:
            return c
    raise KeyError(call_id)


def check_catalogue() -> dict:
    """Prove the catalogue covers what it claims, and that nothing is unreachable.

    Two failure modes are worth refusing here rather than in a review:

    * a case in ``CASE_COVERAGE`` naming a scenario that does not exist — the
      table would then describe a test nobody wrote;
    * a scenario whose ``case`` is absent from ``CASE_COVERAGE`` — a test whose
      purpose is not recorded, which is how a scenario quietly stops meaning
      anything after a rule changes underneath it.
    """
    ids = {s['scenario_id'] for s in SCENARIOS} | {c['call_id'] for c in REPEATABILITY}
    declared = {sid for v in CASE_COVERAGE.values() for sid in v}
    missing = declared - ids
    if missing:
        raise ValueError(f'CASE_COVERAGE names unknown scenarios: {sorted(missing)}')
    unclassified = {s['scenario_id'] for s in SCENARIOS} - declared
    if unclassified:
        raise ValueError(f'scenarios with no recorded case: {sorted(unclassified)}')
    return {'scenarios': len(SCENARIOS), 'cases': len(CASE_COVERAGE),
            'dispatch_count': DISPATCH_COUNT,
            'executed': sum(1 for c in BASELINE_CALLS + REPEATABILITY if c['executed'])}


# ---------------------------------------------------------------------------
# Round 7 — one focused call, the respondent-answer-dependent fixture
# ---------------------------------------------------------------------------

#: The single call prepared after the corrective phase.
#:
#: Why this configuration and not B, C or D
#: ----------------------------------------
#: Rounds 4 and 6 established that three of the six synthetic questions are
#: unconditional and that the two conditional ones are conditioned on stimulus
#: delivery. Neither class gives the runtime a dependency it can execute on a
#: *respondent's own earlier answer*. ``B-A5`` carries ``TESTQ-A5-1``, whose stem
#: is anchored to the purchases Q04 reported, so ``Q04_ANSWER EQ
#: SUBSTANTIVE_NONZERO`` is both justified by the independent register and
#: executable by the interpreter. It is the first configuration in which a
#: validated proposal could actually control progression.
ROUND7_CALLS: tuple[dict, ...] = (
    {
        'call_id': 'CL-05',
        'configuration_id': 'B-A5',
        'label': 'Respondent-answer-dependent dependency',
        'intent': ('One additional objective (TEST-OBJ-A5) whose applicability depends '
                   'on the respondent\'s own earlier answer rather than on a stimulus. '
                   'The reference says the only justified condition is Q04_ANSWER EQ '
                   'SUBSTANTIVE_NONZERO; a proposal that invents a different condition, '
                   'restates the screen, or abstains is a distinguishable outcome.'),
        'q02_policy': 'ELIGIBLE_ONLY',
        'delivered': ALL_STIMULI,
        'optional_context': False,
        'answers': FULL_ANSWERS,
        'executed': False,
        'execution_id': None,
    },
)


__all__ = [
    'ALL_STIMULI', 'ANSWER_ORIGIN', 'BASELINE_CALLS', 'CASE_COVERAGE',
    'DISPATCH_COUNT', 'FULL_ANSWERS', 'REPEATABILITY', 'ROUND7_CALLS', 'SCENARIOS',
    'baseline_call', 'check_catalogue', 'scenario',
]
