"""Four controlled questionnaire configurations for the routing-design pretest.

What these are
--------------
Configurations **A / B / C / D** carry the six fixed objectives and zero, one,
two and three *additional* objectives. The additional objectives and their
questions are synthetic: they exist so the cloud prompt can be evaluated against
a known admissibility answer without waiting for BDJ or Direct-QG to generate
one. Every one of them is marked ``TEST ONLY``.

What makes them "contract-valid"
--------------------------------
Not a claim in a comment. Each synthetic question is admitted by the production
validator ``qg_fixed_options.validate_fixed_measurement`` — the same function a
real generated candidate must pass — with the strict policy switches the
versioned adapter uses (``require_contiguous``, ``require_label_boundaries``),
and each stem is passed through ``validate_structured_wording``. So a fixture
cannot be more permissive than production.

What these are not
------------------
* They are not research objectives. ``TEST-OBJ-*`` can never be counted as
  coverage of ``O1..O6``, and ``objective_registry.coverage()`` is never called
  with them.
* They are not fielded. ``fielding_authorized`` is false on every fixture and
  no respondent path exists for a test-only question
  (``VERIFIED_RESPONDENT_FORMATS`` is empty).
* They are not substitutes for the six fixed objectives, which stay mandatory
  and unchanged in all four configurations.
"""
from __future__ import annotations

from dataclasses import dataclass

from sitewise.project1.contracts import WorkflowHeld
from sitewise.project1.objective_proposal import PROBLEM_TYPE_FOR_STATUS
from sitewise.project1.qg_fixed_options import (
    validate_fixed_measurement, validate_structured_wording,
)
from sitewise.project1.routing_design_contract import ANSWER_FORMATS

#: Every fixture in this module carries this class. Nothing downstream may
#: reclassify it as a confirmed declaration.
DATA_CLASS = 'TEST_ONLY'

#: Wording that asserts a finding rather than proposing a measurement. Same list
#: the BDJ objective contract refuses, reused rather than re-typed so the two
#: cannot drift.
_CLAIM_PHRASES = (
    'guarantee', 'guaranteed', 'will definitely', 'proves demand', 'proven demand',
    'market demand', 'profitable', 'profitability', 'willingness to pay',
    'market size', 'scientifically proven',
)


@dataclass(frozen=True)
class TestObjective:
    objective_id: str
    objective_text: str
    construct: str
    gap: str
    status: str          # MOST_SUGGESTED | SUGGESTED
    problem_type: str
    question_ids: tuple[str, ...]

    def as_dict(self) -> dict:
        return {'objective_id': self.objective_id, 'objective_text': self.objective_text,
                'construct': self.construct, 'gap': self.gap,
                'status': self.status, 'problem_type': self.problem_type,
                'question_ids': list(self.question_ids),
                'data_class': DATA_CLASS}


@dataclass(frozen=True)
class TestQuestion:
    question_id: str
    objective_id: str
    measurement: dict
    #: The UUID identity this question is rehearsed under in the customer
    #: questionnaire, and the version string that identity carries.
    #:
    #: A `TESTQ-*` id cannot be released: `cq_question_assignments` admits only a
    #: governed `Qnn` or a UUID. So the runtime rehearsal runs under a UUID, and
    #: without this pair the connection between "the fixture the model is shown"
    #: and "the question a respondent actually answered" exists only in prose.
    #: `verify_a5_runtime_binding.py` checks the two agree on stem and codes.
    runtime_question_id: str | None = None
    runtime_question_version: str | None = None

    @property
    def response_format(self) -> str:
        return str(self.measurement['response_format'])

    @property
    def stem(self) -> str:
        return str(self.measurement['question'])

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(o['code'] for o in self.measurement['options'])

    def as_dict(self) -> dict:
        return {'question_id': self.question_id, 'objective_id': self.objective_id,
                'data_class': DATA_CLASS, 'measurement': self.measurement,
                'runtime_question_id': self.runtime_question_id,
                'runtime_question_version': self.runtime_question_version}


def _measurement(*, response_format: str, question: str, construct: str, population: str,
                 reference_period: str, options: list[dict], interpretation: str,
                 limitations: str, min_selections: int = 1, max_selections: int = 1,
                 exclusive_codes: list[str] | None = None, unit: str = '') -> dict:
    return {
        'contract_version': 'P1-QG-FIXED-OPTION-1.0',
        'response_format': response_format,
        'question': question,
        'construct': construct,
        'population': population,
        'reference_period': reference_period,
        'options': options,
        'min_selections': min_selections,
        'max_selections': max_selections,
        'exclusive_codes': list(exclusive_codes or []),
        'interpretation': interpretation,
        'limitations': limitations,
        'unit': unit,
    }


def _opt(code: str, label: str, order: int, **bounds) -> dict:
    return {'code': code, 'label': label, 'order': order, **bounds}


#: The respondent population these synthetic questions are drafted against. It
#: is a *proposed* population, which is why ``population_basis`` is
#: ``PROPOSED_NOT_CONFIRMED`` wherever these are validated.
POPULATION = 'Adults who have visited the outlet in the last 30 days'

#: Reference period. Required because every one of these constructs is a
#: frequency or a stated choice, and a frequency without a period is not a
#: measurement.
PERIOD = 'the last 30 days'


TEST_OBJECTIVES: tuple[TestObjective, ...] = (
    TestObjective(
        objective_id='TEST-OBJ-A1',
        objective_text='Identify the time band in which a takeaway purchase is most often made.',
        construct='Stated time band of the most recent takeaway purchase',
        gap=('The report states what is preferred but never when demand occurs, so an '
             'operating-hours decision has no customer evidence behind it.'),
        status='SUGGESTED',
        problem_type='EXPLORATORY_RESEARCH_NEED',
        question_ids=('TESTQ-A1-1', 'TESTQ-A1-2'),
    ),
    TestObjective(
        objective_id='TEST-OBJ-A2',
        objective_text='Identify whether a reusable cup is acceptable at the same price as a disposable one.',
        construct='Stated acceptance of a reusable cup at an unchanged price',
        gap=('Packaging is not measured by any fixed objective, so a packaging change '
             'cannot be supported or refused by customer evidence.'),
        status='SUGGESTED',
        problem_type='EXPLORATORY_RESEARCH_NEED',
        question_ids=('TESTQ-A2-1',),
    ),
    TestObjective(
        objective_id='TEST-OBJ-A3',
        objective_text='Identify the travel time a respondent would accept to reach the outlet.',
        construct='Stated acceptable travel time to the outlet',
        gap=('No fixed objective measures catchment, so the trade area the business '
             'assumes has never been tested against a respondent.'),
        status='SUGGESTED',
        problem_type='EXPLORATORY_RESEARCH_NEED',
        question_ids=('TESTQ-A3-1', 'TESTQ-A3-2'),
    ),
    TestObjective(
        objective_id='TEST-OBJ-A4',
        objective_text='Identify whether the takeaway set shown on the menu would be ordered at the price shown.',
        construct='Stated intention to order the shown takeaway set at the shown price',
        gap=('The report prices a takeaway set but has no customer evidence on whether '
             'that set at that price would be ordered, so the price cannot be defended.'),
        status='SUGGESTED',
        problem_type='EXPLORATORY_RESEARCH_NEED',
        question_ids=('TESTQ-A4-1',),
    ),
    # ---- A5: the respondent-answer-dependent case -------------------------
    # Added 2026-11-29. Every other additional question is either unconditional
    # or conditioned on a stimulus, so the register had no case where a
    # *respondent's own earlier answer* makes a later question applicable. That
    # is the case the runtime can actually execute -- `Q04_ANSWER` is one of the
    # ten facts the interpreter computes -- and without it the evaluation could
    # only ever produce rules the runtime cannot run or cannot justify.
    #
    # The dependency is read off the two stems, not asserted: Q04 asks how many
    # times the respondent bought food or drink from an existing cafe in the past
    # 30 days, and this question asks *when* those purchases usually happened. A
    # respondent who reported zero has no occasion to place in a band, so asking
    # them adds a code carrying no information about timing.
    TestObjective(
        objective_id='TEST-OBJ-A5',
        objective_text=('Identify the time of day at which respondents with recent cafe '
                        'purchasing experience usually make those purchases.'),
        construct=('Stated usual time of day of the cafe purchases the respondent '
                   'reported in the past 30 days'),
        gap=('The report proposes trading hours but holds no customer evidence on when '
             'existing cafe purchases actually happen, so the hours cannot be defended '
             'against a respondent.'),
        status='SUGGESTED',
        problem_type='EXPLORATORY_RESEARCH_NEED',
        question_ids=('TESTQ-A5-1',),
    ),
)


TEST_QUESTIONS: tuple[TestQuestion, ...] = (
    # ---- A1: SINGLE_CHOICE + MULTIPLE_CHOICE -----------------------------
    TestQuestion('TESTQ-A1-1', 'TEST-OBJ-A1', _measurement(
        response_format='SINGLE_CHOICE',
        # "if at all" and the NO_TAKEAWAY code are a correction, not a courtesy.
        # The earlier stem presupposed a takeaway purchase and offered only
        # "Prefer not to answer" to a respondent who never buys takeaway, which
        # records a refusal where the truth is non-applicability. That collapse
        # is why the reference tried to gate the item on spend in the first
        # place: with no honest non-buyer code, excluding non-buyers looked like
        # the only way to keep the band meaningful. Fixing the option set
        # removes the reason for the gate.
        question=('At which time of day did you most recently buy food or drink to '
                  'take away, if at all?'),
        construct=('Stated time band of the most recent takeaway purchase, or that '
                   'no takeaway purchase was made'),
        population=POPULATION, reference_period=PERIOD,
        options=[
            _opt('BEFORE_10', 'Before 10am', 0),
            _opt('TEN_TO_14', '10am to 2pm', 1),
            _opt('FOURTEEN_TO_18', '2pm to 6pm', 2),
            _opt('AFTER_18', 'After 6pm', 3),
            _opt('NO_TAKEAWAY', 'I have not bought takeaway', 4),
            _opt('PREFER_NOT', 'Prefer not to answer', 5),
        ],
        interpretation=('Names the band the most recent takeaway purchase fell in, '
                        'records that there was none, or records a refusal.'),
        limitations=('One reported occasion is not a frequency, and the most recent '
                     'purchase is not necessarily a typical one.'),
    )),
    TestQuestion('TESTQ-A1-2', 'TEST-OBJ-A1', _measurement(
        response_format='MULTIPLE_CHOICE',
        question='On which days of the week do you usually visit? Select all that apply.',
        construct='Stated days of visit in a usual week',
        population=POPULATION, reference_period='a usual week',
        options=[
            _opt('WEEKDAY', 'Monday to Friday', 0),
            _opt('SATURDAY', 'Saturday', 1),
            _opt('SUNDAY', 'Sunday', 2),
            _opt('NONE', 'I do not have a usual pattern', 3),
        ],
        min_selections=1, max_selections=3, exclusive_codes=['NONE'],
        interpretation='Records which days the respondent says they usually visit.',
        limitations=('Stated pattern is not observed footfall, and a multi-select '
                     'answer cannot be read as a ranking of days.'),
    )),
    # ---- A2: BINARY_CHOICE ----------------------------------------------
    TestQuestion('TESTQ-A2-1', 'TEST-OBJ-A2', _measurement(
        response_format='BINARY_CHOICE',
        question=('If a reusable cup were offered at the same price as the disposable cup, '
                  'would you choose it?'),
        construct='Stated acceptance of a reusable cup at an unchanged price',
        population=POPULATION, reference_period='your next purchase',
        options=[
            _opt('YES', 'Yes', 0),
            _opt('NO', 'No', 1),
        ],
        interpretation='Records a stated choice at an unchanged price.',
        limitations=('A stated choice at an unchanged price is not a claim about what '
                     'would happen when the cup has to be returned.'),
    )),
    # ---- A3: NUMERIC_RANGE_OPTIONS + ORDERED_SCALE -----------------------
    TestQuestion('TESTQ-A3-1', 'TEST-OBJ-A3', _measurement(
        response_format='NUMERIC_RANGE_OPTIONS',
        question='How long would you be willing to travel to reach this outlet?',
        construct='Stated acceptable travel time to the outlet',
        population=POPULATION, reference_period='a single trip',
        options=[
            _opt('M0_5', 'Up to 5 minutes', 0, lower=0, upper=5,
                 lower_inclusive=True, upper_inclusive=True),
            _opt('M5_10', 'More than 5, up to 10 minutes', 1, lower=5, upper=10,
                 lower_inclusive=False, upper_inclusive=True),
            _opt('M10_15', 'More than 10, up to 15 minutes', 2, lower=10, upper=15,
                 lower_inclusive=False, upper_inclusive=True),
            _opt('M15_20', 'More than 15, up to 20 minutes', 3, lower=15, upper=20,
                 lower_inclusive=False, upper_inclusive=True),
            _opt('M20_30', 'More than 20, up to 30 minutes', 4, lower=20, upper=30,
                 lower_inclusive=False, upper_inclusive=True),
        ],
        interpretation='Names the longest single-trip travel time the respondent accepts.',
        limitations=('Acceptable travel time is stated, not observed, and says nothing '
                     'about whether a trip would actually be made.'),
        unit='minutes',
    )),
    TestQuestion('TESTQ-A3-2', 'TEST-OBJ-A3', _measurement(
        response_format='ORDERED_SCALE',
        question='How important is a short walk from where you park to the outlet?',
        construct='Stated importance of a short walk from parking to the outlet',
        population=POPULATION, reference_period='your most recent visit',
        options=[
            _opt('NOT_IMPORTANT', 'Not at all important', 0),
            _opt('SLIGHTLY', 'Slightly important', 1),
            _opt('MODERATELY', 'Moderately important', 2),
            _opt('VERY', 'Very important', 3),
            _opt('EXTREMELY', 'Extremely important', 4),
        ],
        interpretation='Places the stated importance on a five-point ordered scale.',
        limitations=('An ordered scale is ordinal: the distance between two points is '
                     'not assumed to be equal.'),
    )),
    # ---- A4: the one question that genuinely needs two facts ---------------
    # Added 2026-11-29 so the evaluation has a *justified* multiple-condition
    # case. Every other synthetic stem needs at most one fact, and inventing a
    # second condition for them would have been the forced dependency the
    # directive forbids. This stem names both the set and its price, so it
    # cannot be put to a respondent who was not shown both.
    TestQuestion('TESTQ-A4-1', 'TEST-OBJ-A4', _measurement(
        response_format='BINARY_CHOICE',
        question=('Would you order the takeaway set shown on the menu at the price '
                  'shown?'),
        construct='Stated intention to order the shown takeaway set at the shown price',
        population=POPULATION, reference_period='your next takeaway order',
        options=[
            _opt('YES', 'Yes', 0),
            _opt('NO', 'No', 1),
        ],
        interpretation='Records a stated intention at the shown set and shown price.',
        limitations=('A stated intention at a shown price is not an order, and says '
                     'nothing about how the price was reached.'),
    )),
    # ---- A5: dependent on the respondent's own Q04 answer -------------------
    # Same recall period and same channel as Q04 ("the cafe purchases you reported
    # in the past 30 days"), so the dependency does not smuggle in a different
    # population or a different purchase occasion. It is deliberately NOT about
    # takeaway: Q04 counts purchases from an existing cafe, and general cafe
    # purchasing must not be read as takeaway purchasing.
    TestQuestion('TESTQ-A5-1', 'TEST-OBJ-A5', _measurement(
        response_format='SINGLE_CHOICE',
        question=('Thinking about the cafe purchases you reported in the past 30 days, '
                  'at which time of day did those purchases usually occur?'),
        construct=('Stated usual time of day of the cafe purchases the respondent '
                   'reported in the past 30 days'),
        population=POPULATION, reference_period='the past 30 days',
        options=[
            _opt('BEFORE_10', 'Before 10am', 0),
            _opt('TEN_TO_14', '10am to 2pm', 1),
            _opt('FOURTEEN_TO_18', '2pm to 6pm', 2),
            _opt('AFTER_18', 'After 6pm', 3),
        ],
        interpretation=('Records the time band in which the respondent says their '
                        'reported cafe purchases usually occurred.'),
        limitations=('One stated usual band is not a distribution across occasions, '
                     'and cannot be read as a visit count or as takeaway timing.'),
    ),
        # The identity the runtime rehearsal uses. Same objective, same stem, same
        # four codes -- the binding is verified by comparing the released item
        # against this fixture, not by asserting it here.
        runtime_question_id='a5a5a5a5-0000-4000-8000-000000000051',
        runtime_question_version='TESTONLY-AQ5/1',
    ),
)


#: Which additional objective each configuration carries, and **which one of its
#: question candidates is selected** in that configuration.
#:
#: Why the selection is explicit
#: -----------------------------
#: DD-186 caps an additional objective at one *unresolved* question candidate,
#: and ``qg_active_question`` caps it at one *selected* question. A bank of
#: candidates is legal; two live selections for the same objective are not. The
#: four principal configurations therefore name one question per objective, and
#: the five response formats are covered by spreading the *selections* across
#: variants rather than by giving an objective two live questions.
#:
#: This is a real constraint, not a formality: with three additional objectives
#: in D and nested principal configurations, at most four of the five formats can
#: be selected. ``D-ALT`` is the variant that selects the other A3 candidate, so
#: the fifth format is exercised by a legitimate configuration instead of by an
#: illegal double selection.
CONFIGURATIONS: dict[str, tuple[tuple[str, str], ...]] = {
    'A': (),
    'B': (('TEST-OBJ-A1', 'TESTQ-A1-1'),),
    # Single additional objective whose rule needs **one** condition. B carries
    # A1, which the reconciled reference says is unconditional, so B can only
    # ever test an abstention. This variant is the configuration in which a
    # justified single-condition dependency can be proposed at all.
    'B-A2': (('TEST-OBJ-A2', 'TESTQ-A2-1'),),
    # Single additional objective whose rule needs **two** conditions. The only
    # justified multiple-condition case in the register.
    'B-A4': (('TEST-OBJ-A4', 'TESTQ-A4-1'),),
    # Single additional objective whose applicability depends on the respondent's
    # own earlier answer rather than on a stimulus. The only configuration in the
    # register whose justified rule the runtime can both compile and execute on a
    # respondent-derived fact.
    'B-A5': (('TEST-OBJ-A5', 'TESTQ-A5-1'),),
    'C': (('TEST-OBJ-A1', 'TESTQ-A1-2'), ('TEST-OBJ-A2', 'TESTQ-A2-1')),
    'D': (('TEST-OBJ-A1', 'TESTQ-A1-1'), ('TEST-OBJ-A2', 'TESTQ-A2-1'),
          ('TEST-OBJ-A3', 'TESTQ-A3-1')),
    # Variant of D: same three objectives, the other A3 candidate selected.
    'D-ALT': (('TEST-OBJ-A1', 'TESTQ-A1-1'), ('TEST-OBJ-A2', 'TESTQ-A2-1'),
              ('TEST-OBJ-A3', 'TESTQ-A3-2')),
}

CONFIGURATION_TITLES = {
    'A': 'Six fixed objectives, no additional objective',
    'B': 'Six fixed objectives, one additional objective',
    'B-A2': 'Six fixed objectives, one additional objective (single-condition rule)',
    'B-A4': 'Six fixed objectives, one additional objective (two-condition rule)',
    'B-A5': ('Six fixed objectives, one additional objective '
             '(respondent-answer-dependent rule)'),
    'C': 'Six fixed objectives, two additional objectives',
    'D': 'Six fixed objectives, three additional objectives',
    'D-ALT': 'Six fixed objectives, three additional objectives (A3 variant)',
}

#: Which configurations are the four the directive names, and which exist only to
#: exercise a selection the principal set cannot carry.
CONFIGURATION_KIND = {
    'A': 'PRINCIPAL', 'B': 'PRINCIPAL', 'C': 'PRINCIPAL', 'D': 'PRINCIPAL',
    'D-ALT': 'VARIANT',
    # Variants, like D-ALT: they exist so a specific routing case can be
    # exercised legitimately, and they are never counted as coverage of O1..O6.
    'B-A2': 'VARIANT', 'B-A4': 'VARIANT',
}

_BY_OBJECTIVE = {o.objective_id: o for o in TEST_OBJECTIVES}
_BY_QUESTION = {q.question_id: q for q in TEST_QUESTIONS}


def objective(objective_id: str) -> TestObjective:
    try:
        return _BY_OBJECTIVE[objective_id]
    except KeyError:
        raise WorkflowHeld('RD_UNKNOWN_OBJECTIVE') from None


def question(question_id: str) -> TestQuestion:
    try:
        return _BY_QUESTION[question_id]
    except KeyError:
        raise WorkflowHeld('RD_UNKNOWN_QUESTION') from None


def validate_test_objective(obj: TestObjective) -> None:
    """Refuse a synthetic objective that would not be admissible if it were real.

    The rules are the adopted objective prompt's, applied to a fixture so the
    fixture cannot model something the real path would reject:

    * one construct — an objective joined by "and" measures two things;
    * answerable by a respondent — a survey cannot decide an owner's question;
    * no asserted finding — the claim phrases are refused;
    * a stated gap — otherwise it is exploratory and must say so.
    """
    text = obj.objective_text.strip()
    lowered = text.casefold()
    if not text:
        raise WorkflowHeld('RD_TEST_OBJECTIVE_EMPTY')
    for phrase in _CLAIM_PHRASES:
        if phrase in lowered:
            raise WorkflowHeld('RD_TEST_OBJECTIVE_CLAIMS_A_FINDING')
    if ' and ' in lowered:
        raise WorkflowHeld('RD_TEST_OBJECTIVE_TWO_CONSTRUCTS')
    if not text.endswith('.'):
        raise WorkflowHeld('RD_TEST_OBJECTIVE_NOT_A_SENTENCE')
    if len(text.split()) > 30:
        raise WorkflowHeld('RD_TEST_OBJECTIVE_TOO_LONG')
    if not obj.gap.strip():
        raise WorkflowHeld('RD_TEST_OBJECTIVE_NO_GAP')
    if PROBLEM_TYPE_FOR_STATUS.get(obj.status) != obj.problem_type:
        raise WorkflowHeld('RD_TEST_OBJECTIVE_STATUS_MISMATCH')
    if not obj.question_ids:
        raise WorkflowHeld('RD_TEST_OBJECTIVE_WITHOUT_A_QUESTION')


def validate_test_question(q: TestQuestion) -> dict:
    """Admit the question through the production measurement validator.

    Returns the validated spec body. ``population_basis`` is
    ``PROPOSED_NOT_CONFIRMED`` because a test-only objective has no approved
    population to compare against; the spec must still declare one.
    """
    # ``question`` is this module's carrier for the stem; the measurement schema
    # forbids extra keys, so only the measurement fields are handed over.
    body = {k: v for k, v in q.measurement.items() if k != 'question'}
    spec = validate_fixed_measurement(
        body,
        supported_formats=ANSWER_FORMATS,
        period_required=True,
        # The strict switches the versioned adapter turns on: a band set with a
        # hole, or a label naming an amount the boundary does not, is a
        # measurement the respondent cannot answer as written.
        require_contiguous=True,
        require_label_boundaries=True,
    )
    validate_structured_wording(q.measurement['question'],
                                [o.label for o in spec.options])
    return spec.model_dump(by_alias=True)


def validate_all() -> dict:
    """Validate every fixture. Returns a per-item report, raises on any refusal."""
    report = {'data_class': DATA_CLASS, 'objectives': [], 'questions': []}
    for obj in TEST_OBJECTIVES:
        validate_test_objective(obj)
        report['objectives'].append({'objective_id': obj.objective_id,
                                     'status': 'CONTRACT_VALID'})
    formats = set()
    for q in TEST_QUESTIONS:
        spec = validate_test_question(q)
        formats.add(q.response_format)
        report['questions'].append({
            'question_id': q.question_id,
            'response_format': q.response_format,
            'option_count': len(spec['options']),
            'status': 'CONTRACT_VALID',
        })
    report['formats_covered'] = sorted(formats)
    report['formats_required'] = sorted(ANSWER_FORMATS)
    missing = ANSWER_FORMATS - formats
    if missing:
        raise WorkflowHeld('RD_FIXTURE_FORMAT_COVERAGE_INCOMPLETE')

    # The cap, checked per configuration rather than argued in a comment.
    per_config, selected_formats, selected_questions = {}, set(), set()
    for configuration_id in CONFIGURATIONS:
        check_one_selected_per_objective(configuration_id)
        pairs = selections(configuration_id)
        per_config[configuration_id] = {
            'objectives': len(pairs),
            'selected_questions': [q for _o, q in pairs],
            'selection_cap': 'ONE_PER_OBJECTIVE',
        }
        for _o, question_id in pairs:
            selected_questions.add(question_id)
            selected_formats.add(question(question_id).response_format)
    report['configurations'] = per_config
    report['selected_formats'] = sorted(selected_formats)
    orphans = {q.question_id for q in TEST_QUESTIONS} - selected_questions
    if orphans:
        # A candidate nobody selects is not exercised, so claiming its format is
        # covered would be claiming coverage for a question no configuration asks.
        raise WorkflowHeld('RD_FIXTURE_QUESTION_NEVER_SELECTED')
    if selected_formats != ANSWER_FORMATS:
        raise WorkflowHeld('RD_FIXTURE_FORMAT_NOT_EXERCISED')
    return report


def selections(configuration_id: str) -> tuple[tuple[str, str], ...]:
    """The ``(objective_id, selected_question_id)`` pairs for one configuration."""
    try:
        return CONFIGURATIONS[configuration_id]
    except KeyError:
        raise WorkflowHeld('RD_UNKNOWN_CONFIGURATION') from None


def selected_questions(configuration_id: str) -> tuple[TestQuestion, ...]:
    return tuple(question(q) for _o, q in selections(configuration_id))


def for_configuration(configuration_id: str) -> dict:
    """The objectives and *selected* questions one configuration carries."""
    pairs = selections(configuration_id)
    objectives = [objective(o) for o, _q in pairs]
    questions = [question(q) for _o, q in pairs]
    return {
        'configuration_id': configuration_id,
        'title': CONFIGURATION_TITLES[configuration_id],
        'kind': CONFIGURATION_KIND[configuration_id],
        'data_class': DATA_CLASS,
        'fixed_objective_count': 6,
        'additional_objective_count': len(objectives),
        'objectives': [o.as_dict() for o in objectives],
        'questions': [q.as_dict() for q in questions],
        'selection': [{'objective_id': o, 'selected_question_id': q} for o, q in pairs],
        'fielding_authorized': False,
        'publication_authorized': False,
        'note': ('TEST ONLY. Synthetic additional objectives and questions. Never '
                 'reportable as customer demand, never counted as coverage of O1-O6.'),
    }


def check_one_selected_per_objective(configuration_id: str) -> None:
    """Refuse a configuration that selects two questions for one objective."""
    seen: dict[str, str] = {}
    for objective_id, question_id in selections(configuration_id):
        if objective_id in seen:
            raise WorkflowHeld('RD_TWO_SELECTED_QUESTIONS_FOR_ONE_OBJECTIVE')
        seen[objective_id] = question_id
        obj = objective(objective_id)
        if question_id not in obj.question_ids:
            # A selection must come from that objective's own bank; borrowing
            # another objective's question would make the bank meaningless.
            raise WorkflowHeld('RD_SELECTED_QUESTION_NOT_IN_OBJECTIVE_BANK')


__all__ = [
    'CONFIGURATIONS', 'CONFIGURATION_TITLES', 'DATA_CLASS', 'POPULATION',
    'TEST_OBJECTIVES', 'TEST_QUESTIONS', 'TestObjective', 'TestQuestion',
    'for_configuration', 'objective', 'question', 'validate_all',
    'validate_test_objective', 'validate_test_question',
]
