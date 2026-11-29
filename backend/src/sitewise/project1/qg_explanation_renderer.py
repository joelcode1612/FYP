"""Deterministic QG explanation renderer.

Every sentence this module produces is derived from a persisted field or from a
persisted validator verdict. Nothing is narrated, and nothing is inferred from
what a question "seems" to be about when the record does not say.

The three judgements
--------------------
``format_adequacy``, ``stem_option_alignment`` and the eleven requirement
findings are the only places this module expresses an opinion. Each is computed
by a named, testable rule, and each can return ``UNDETERMINED``. That third value
is the point: a renderer that could only say APPROPRIATE or INAPPROPRIATE would
be forced to invent a verdict whenever the record is thin, and the thin case is
common here — five of the fourteen stored candidates carry no measurement
specification at all.

What this module will not do
----------------------------
* It will not re-run ``validate_candidate``. The validator's verdict is an input;
  a renderer that could change it would be a second validator.
* It will not invent a population, a stimulus or a reference period. When a
  requirement cannot be established from what is persisted, it is reported as
  ``UNVERIFIED`` with a code naming the missing record.
* It will not treat a missing governance record as a defect in the question. A
  proposal that is fine but unapproved is not a bad proposal; it is an unapproved
  one, and the two belong in different fields.
"""
from __future__ import annotations

import re

from sitewise.project1.qg_contract import (
    ConfirmedFacts,
    QGCandidate,
    _currency,
    _numbers,
    prohibited_claim_findings,
)
from sitewise.project1.qg_explanation_contract import (
    QGExplanationInput,
    QGExplanationOutput,
    RequirementFinding,
    SupportingFact,
    insufficient_input_output,
)

#: Ordinal families. A set of three or more labels drawn from one family is
#: evidence that the construct is a *degree*, which is what decides whether
#: ORDERED_SCALE is the right format and whether a two-option item has flattened
#: a scale into a choice. Written out rather than derived: a rule a reader cannot
#: check is not a rule.
ORDINAL_FAMILIES = (
    ('very low', 'low', 'moderate', 'high', 'very high'),
    ('very slow', 'slow', 'moderate', 'fast', 'very fast'),
    ('very poor', 'poor', 'fair', 'good', 'very good'),
    ('much worse', 'worse', 'about the same', 'better', 'much better'),
    ('never', 'rarely', 'sometimes', 'often', 'always'),
    ('not at all', 'slightly', 'moderately', 'very', 'extremely'),
    ('not at all likely', 'slightly likely', 'moderately likely', 'very likely',
     'extremely likely'),
    # F4, Owner decision 6 (2026-11-29): "treat likelihood responses as an
    # ordinal scale". The family above is the *intensity* wording ("not at all
    # likely" … "extremely likely"); the family below is the plain *likelihood*
    # wording that three real candidates actually persist
    # (``fe3c3644``/``554f0a03``/``426f96ee``: Very likely / Likely / Unlikely).
    # Those labels matched no family, so a genuine three-point likelihood scale
    # was scored as a plain choice and reported APPROPRIATE — the same class of
    # error as F2, one wording further along.
    #
    # The midpoint is written "neither likely nor unlikely" to match the agree
    # family's "neither agree nor disagree"; no observed candidate carries it, so
    # it is here for completeness of the scale, not to fit the data.
    #
    # The two likelihood families cannot shadow each other: ``degree_family``
    # takes the family with the most matches, and they share only "very likely".
    # A five-point intensity item scores 5 against the first and 1 against this
    # one; a three-point plain item scores 3 against this and 1 against the
    # first.
    ('very unlikely', 'unlikely', 'neither likely nor unlikely', 'likely',
     'very likely'),
    ('strongly disagree', 'disagree', 'neither agree nor disagree', 'agree',
     'strongly agree'),
    ('definitely would not buy', 'probably would not buy', 'might or might not buy',
     'probably would buy', 'definitely would buy'),
)

#: Stem shapes that cannot be answered by selecting one of the supplied options.
_OPEN_STEM = re.compile(
    r'\b(describe|explain|tell us|tell me|elaborate|comment on|walk me through)\b',
    re.IGNORECASE)
#: A stem that asks two things at once. The second clause is what makes it
#: unanswerable by a single selection, so the conjunction has to be followed by a
#: second interrogative.
_BUNDLED_STEM = re.compile(
    r'\band\s+(?:would|do|does|how|why|what|which|when)\b', re.IGNORECASE)
#: An unanchored magnitude: "how much" with no confirmed unit or scale.
_UNANCHORED_MAGNITUDE = re.compile(
    r'\bhow much (?:do|would|are|is|did)\b', re.IGNORECASE)

_QUESTION_START = re.compile(
    r'^\s*(how|what|which|when|where|who|why|do|does|did|would|will|are|is|was|were|'
    r'have|has|can|could|should)\b', re.IGNORECASE)


def _options(body: dict) -> list[dict]:
    fixed = body.get('fixed_measurement') or {}
    if isinstance(fixed, dict):
        opts = fixed.get('options')
        if isinstance(opts, list) and opts:
            return [o for o in opts if isinstance(o, dict)]
    labels = body.get('response_options') or []
    codes = body.get('response_codes') or []
    return [{'code': c, 'label': l, 'order': i}
            for i, (c, l) in enumerate(zip(codes, labels))]


def _labels(body: dict) -> list[str]:
    return [str(o.get('label') or '').strip() for o in _options(body)]


def _limits(body: dict) -> tuple[object, object]:
    """Selection limits, read where they are actually persisted.

    They live inside ``fixed_measurement``, not at the top of the candidate. An
    earlier version of this renderer read the top level, found nothing, and
    declared a valid MULTIPLE_CHOICE item INAPPROPRIATE — a false defect report
    against a correctly validated candidate. Reading the wrong location is worse
    than reading none, because it produces a confident wrong answer.
    """
    fixed = body.get('fixed_measurement')
    if not isinstance(fixed, dict):
        return body.get('min_selections'), body.get('max_selections')
    return (fixed.get('min_selections', body.get('min_selections')),
            fixed.get('max_selections', body.get('max_selections')))


def _anchored_bands(options: list[dict]) -> bool:
    """Does the option set itself supply the anchor that "how much" is missing?

    ``_UNANCHORED_MAGNITUDE`` is *defined* as "how much" with no confirmed unit or
    scale, but it was applied as a bare regex on the stem. A correctly anchored
    RM-band item — the canonical NUMERIC_RANGE_OPTIONS stem — was therefore
    reported MISALIGNED for carrying exactly the anchor the rule looks for. The
    rule was reading the stem and never the option set that answers it.

    Every option carrying both bounds *is* the scale, so the branch does not
    apply. Partial anchoring is not anchoring: if one option lacks a bound the set
    cannot answer "how much", and the rule still fires.
    """
    if not options:
        return False
    return all(o.get('lower') is not None and o.get('upper') is not None
               for o in options)


def _band(option: dict) -> tuple[float, float, bool, bool] | None:
    """``(lower, upper, lower_inclusive, upper_inclusive)`` or ``None``.

    ``None`` means the bound is absent *or* not a number. The two are different
    corrections ("supply the bound" vs "the bound is not a number") but they are
    the same defect class, so the caller distinguishes them by re-reading the
    raw value rather than by a second parse here.
    """
    lower, upper = option.get('lower'), option.get('upper')
    if lower is None or upper is None:
        return None
    try:
        return (float(lower), float(upper),
                option.get('lower_inclusive', True) is not False,
                option.get('upper_inclusive', True) is not False)
    except (TypeError, ValueError):
        return None


def _interval_defects(
        options: list[dict]) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Bands that do not partition the scale: overlaps, then gaps.

    F5, Owner decision 7 (2026-11-29): "require unambiguous numeric-range
    intervals". Before this, the renderer checked only that each band had bounds
    and that ``lower <= upper`` — the standard constrains bounds, not adjacency —
    so a set whose bands double-counted a value, or left a value no band could
    receive, was still reported APPROPRIATE. The item looks complete and one
    class of respondent cannot answer it, which is exactly the failure the
    format exists to prevent.

    Two definitions, both stated rather than implied:

    * **Overlap** — two bands share at least one value, so the same true value
      has two admissible answers. Detected as ``a.upper > b.lower``, plus the
      shared-endpoint case ``a.upper == b.lower`` when *both* sides are
      inclusive. If either side excludes the endpoint the value belongs to one
      band only, which is a labelling convention and not a defect.
    * **Gap** — a value falls in no band, so the item is unanswerable for it.
      Detected as ``a.upper < b.lower``, with a tolerance of **one scale unit**:
      the renderer cannot know whether the quantity is integral, and the common
      integer convention (``0–499`` then ``500–999``) separates adjacent bands by
      exactly one unit. A separation of two or more units is a hole; a
      separation of one unit is read as consecutive labels.

    Bands are sorted by lower bound first, because the persisted order is the
    owner's presentation order and need not be ascending.
    """
    bands = []
    for option in options:
        parsed = _band(option)
        if parsed is not None:
            bands.append((parsed, str(option.get('code'))))
    bands.sort(key=lambda item: (item[0][0], item[0][1]))

    overlaps: list[tuple[str, str]] = []
    gaps: list[tuple[str, str]] = []
    for (a, code_a), (b, code_b) in zip(bands, bands[1:]):
        a_upper, a_upper_incl = a[1], a[3]
        b_lower, b_lower_incl = b[0], b[2]
        if a_upper > b_lower:
            overlaps.append((code_a, code_b))
        elif a_upper == b_lower:
            if a_upper_incl and b_lower_incl:
                overlaps.append((code_a, code_b))
            elif not a_upper_incl and not b_lower_incl:
                gaps.append((code_a, code_b))
        elif b_lower - a_upper > 1:
            gaps.append((code_a, code_b))
    return overlaps, gaps


def _normalise(text: str) -> str:
    return re.sub(r'[^a-z0-9 ]+', '', (text or '').lower()).strip()


def degree_family(labels: list[str]) -> tuple[int, tuple[str, ...]]:
    """Which ordinal family the labels belong to, and how many of them match.

    Returns ``(-1, ())`` when no family reaches the three-member threshold. Three
    is the floor because two labels agreeing on a word proves nothing — "very
    fast" and "fast" are two options, not a scale.
    """
    normalised = [_normalise(l) for l in labels if l]
    best_index, best_count, best_family = -1, 0, ()
    for index, family in enumerate(ORDINAL_FAMILIES):
        members = {_normalise(m) for m in family}
        count = sum(1 for label in normalised if label in members)
        if count > best_count:
            best_index, best_count, best_family = index, count, family
    if best_count < 3:
        return -1, ()
    return best_index, best_family


def _family_position(label: str, family: tuple[str, ...]) -> int:
    normalised = _normalise(label)
    for position, member in enumerate(family):
        if normalised == _normalise(member):
            return position
    return -1


def two_point_scale(labels: list[str]) -> tuple[tuple[str, ...], tuple[int, int]] | None:
    """Both labels on one known family, at two different degrees.

    Separate from :func:`degree_family` because the two ask different questions.
    ``degree_family`` *infers* a family from scratch, so three members is the
    right floor — two labels agreeing on a word proves nothing. The
    BINARY_CHOICE rule asks something narrower: given exactly two labels, do they
    already sit at two different points of a family we know? Two is enough for
    that. Reusing the three-member threshold made the truncated-scale rule
    unreachable: ``is_degree`` was False for every two-option item, so the branch
    that was written and documented in the prompt could never fire.
    """
    if len(labels) != 2:
        return None
    normalised = [_normalise(label) for label in labels]
    if not all(normalised):
        return None
    for family in ORDINAL_FAMILIES:
        positions = {_normalise(member): index
                     for index, member in enumerate(family)}
        hits = [positions.get(label) for label in normalised]
        if all(hit is not None for hit in hits) and hits[0] != hits[1]:
            return family, (int(hits[0]), int(hits[1]))
    return None


def format_fit(fmt: str, body: dict) -> tuple[str, str]:
    """Is the declared format the one the construct warrants?

    The rule set is the FORMAT SELECTION standard the generation prompt states,
    applied to the option set that was actually persisted. Where the option set
    cannot carry the signal the rule needs, the answer is ``UNDETERMINED`` rather
    than a guess.
    """
    options = _options(body)
    labels = [str(o.get('label') or '') for o in options]
    count = len(options)
    _, family = degree_family(labels)
    is_degree = bool(family)

    if count == 0:
        return 'UNDETERMINED', (
            'The proposal carries no option set, so no format judgement can rest on it.')

    if fmt == 'BINARY_CHOICE':
        if count != 2:
            return 'INAPPROPRIATE', (
                f'BINARY_CHOICE requires exactly two options; this proposal carries '
                f'{count}.')
        if is_degree:
            return 'INAPPROPRIATE', (
                'BINARY_CHOICE was declared, but the two labels sit on an ordinal '
                'family (' + ', '.join(labels) + '). Two points of a scale are a '
                'truncated scale, not a choice between named alternatives; the '
                'standard assigns a degree with a natural order to ORDERED_SCALE.')
        scale = two_point_scale(labels)
        if scale is not None:
            _, positions = scale
            return 'INAPPROPRIATE', (
                'BINARY_CHOICE was declared, but the two labels are degrees ' +
                str(positions[0]) + ' and ' + str(positions[1]) + ' of one ordinal '
                'family (' + ', '.join(labels) + '). Two points of a scale are a '
                'truncated scale, not a choice between named alternatives; the '
                'standard assigns a degree with a natural order to ORDERED_SCALE.')
        return 'APPROPRIATE', (
            'BINARY_CHOICE was declared and the option set is exactly two labelled '
            'alternatives (' + ', '.join(labels) + ') with no ordinal family between '
            'them. Two named alternatives is the case the standard assigns to '
            'BINARY_CHOICE.')

    if fmt == 'ORDERED_SCALE':
        if not is_degree:
            return 'UNDETERMINED', (
                'ORDERED_SCALE was declared, but the labels (' + ', '.join(labels) +
                ') do not match any ordinal family this renderer knows. Whether they '
                'form a scale cannot be established from the persisted option set, so '
                'the judgement is withheld rather than assumed.')
        positions = [_family_position(l, family) for l in labels]
        ordered = [p for p in positions if p >= 0]
        ascending = all(a < b for a, b in zip(ordered, ordered[1:]))
        direction = 'ascending' if ascending else 'descending'
        return 'APPROPRIATE', (
            'ORDERED_SCALE was declared and ' + str(len(ordered)) + ' of ' +
            str(count) + ' labels belong to one ordinal family (' +
            ', '.join(labels) + '). That is a degree with a natural order, which is '
            'the case the standard assigns to ORDERED_SCALE. The stored order runs ' +
            direction + ' through the family; the standard requires order 0 to be the '
            'lowest degree, and whether this construct counts up or down is an owner '
            'decision this renderer does not make.')

    if fmt == 'NUMERIC_RANGE_OPTIONS':
        unit = str((body.get('fixed_measurement') or {}).get('unit') or '').strip()
        missing = [str(o.get('code')) for o in options
                   if o.get('lower') is None or o.get('upper') is None]
        unparseable = [str(o.get('code')) for o in options
                       if o.get('lower') is not None and o.get('upper') is not None
                       and _band(o) is None]
        parsed = [(o, _band(o)) for o in options if _band(o) is not None]
        inverted = [str(o.get('code')) for o, band in parsed
                    if band[0] > band[1]]
        if not unit:
            return 'INAPPROPRIATE', (
                'NUMERIC_RANGE_OPTIONS requires a non-empty unit, and this proposal '
                'records none, so the bands carry no scale.')
        if missing:
            return 'INAPPROPRIATE', (
                'NUMERIC_RANGE_OPTIONS requires a lower and an upper bound on every '
                'option; codes ' + ', '.join(missing) + ' carry neither.')
        if unparseable:
            return 'INAPPROPRIATE', (
                'NUMERIC_RANGE_OPTIONS requires numeric bounds, and codes ' +
                ', '.join(unparseable) + ' record a bound that is not a number, so '
                'the interval it covers cannot be established.')
        if inverted:
            return 'INAPPROPRIATE', (
                'NUMERIC_RANGE_OPTIONS requires lower <= upper; codes ' +
                ', '.join(inverted) + ' invert the bound.')
        overlaps, gaps = _interval_defects(options)
        if overlaps:
            return 'INAPPROPRIATE', (
                'NUMERIC_RANGE_OPTIONS requires bands that partition the scale, and '
                'these pairs share at least one value: ' +
                '; '.join(a + ' / ' + b for a, b in overlaps) +
                '. A respondent whose true value falls in the shared range has two '
                'admissible answers, so the item is ambiguous. Make the bands '
                'disjoint, and mark a shared endpoint exclusive on one side.')
        if gaps:
            return 'INAPPROPRIATE', (
                'NUMERIC_RANGE_OPTIONS requires bands that partition the scale, and '
                'no band receives values between these pairs: ' +
                '; '.join(a + ' / ' + b for a, b in gaps) +
                '. A respondent whose true value falls in the uncovered range cannot '
                'answer the item. Close the gap or add the missing band.')
        return 'APPROPRIATE', (
            'NUMERIC_RANGE_OPTIONS was declared with unit ' + repr(unit) + ' and '
            'every one of the ' + str(count) + ' options carries a lower and an upper '
            'bound in ascending order. The bands are disjoint and leave no value '
            'uncovered, so they partition the scale. A quantity whose bands are '
            'anchored is the case the standard assigns to NUMERIC_RANGE_OPTIONS.')

    if fmt == 'MULTIPLE_CHOICE':
        minimum, maximum = _limits(body)
        if maximum is None or int(maximum) < 2:
            return 'INAPPROPRIATE', (
                'MULTIPLE_CHOICE requires max_selections of at least two; this '
                'proposal records ' + repr(maximum) + ', which describes a '
                'single-selection item.')
        return 'APPROPRIATE', (
            'MULTIPLE_CHOICE was declared with ' + str(minimum) + ' to ' +
            str(maximum) + ' selections across ' + str(count) + ' options, so the '
            'item admits more than one applicable answer. That is the case the '
            'standard assigns to MULTIPLE_CHOICE.')

    if fmt == 'SINGLE_CHOICE':
        if is_degree:
            return 'INAPPROPRIATE', (
                'SINGLE_CHOICE was declared, but the labels (' + ', '.join(labels) +
                ') form an ordinal family. The standard forbids flattening a genuine '
                'degree into unordered categories; ORDERED_SCALE is the format that '
                'preserves the order the labels already carry.')
        if count < 3:
            return 'INAPPROPRIATE', (
                'SINGLE_CHOICE requires at least three alternatives to be the '
                'simpler-than-scale choice; this proposal carries ' + str(count) +
                '.')
        return 'APPROPRIATE', (
            'SINGLE_CHOICE was declared with ' + str(count) + ' labelled alternatives '
            'and no ordinal family among them, so the item is a choice between named '
            'options rather than a degree.')

    return 'UNDETERMINED', ('The declared format ' + repr(fmt) +
                            ' is not one this renderer has a rule for.')


def stem_alignment(body: dict) -> tuple[str, str]:
    """Can the stem be answered by selecting one of the supplied options?"""
    stem = str(body.get('question') or '').strip()
    labels = _labels(body)
    if not stem:
        return 'UNDETERMINED', 'The proposal carries no stem, so alignment cannot be judged.'
    if not labels:
        return 'UNDETERMINED', 'The proposal carries no option set, so alignment cannot be judged.'

    if _OPEN_STEM.search(stem):
        verb = _OPEN_STEM.search(stem).group(0)
        return 'MISALIGNED', (
            'The stem asks the respondent to ' + repr(verb) + ', which invites free '
            'text that a closed option set cannot receive. The standard requires a '
            'closed stem whose answer is one of the supplied options.')

    bundled = _BUNDLED_STEM.search(stem)
    if bundled:
        return 'MISALIGNED', (
            'The stem joins a second question with ' + repr(bundled.group(0).strip()) +
            ', so a single selection cannot answer both. The standard requires one '
            'thing per item.')

    if _UNANCHORED_MAGNITUDE.search(stem) and not _anchored_bands(_options(body)):
        return 'MISALIGNED', (
            'The stem asks for a magnitude ("how much ...") with no anchor, and the '
            'option set supplies labelled categories rather than an amount. The '
            'standard treats an unanchored magnitude as a free-text invitation.')

    normalised_stem = _normalise(stem)
    enumerated = [l for l in labels if _normalise(l) and _normalise(l) in normalised_stem]
    if len(enumerated) >= 2:
        return 'MISALIGNED', (
            'The stem enumerates ' + str(len(enumerated)) + ' of its own option labels '
            '(' + ', '.join(enumerated) + '). The standard requires the stem to ask the '
            'question and the option set to hold the answers, so repeating the answers '
            'in the stem leads the respondent.')

    if '?' not in stem and not _QUESTION_START.match(stem):
        return 'MISALIGNED', (
            'The stem is not phrased as a question (no interrogative opening and no '
            'question mark), so it does not ask for one of the supplied answers.')

    return 'ALIGNED', (
        'The stem is a closed interrogative and names none of its own option labels, '
        'so a single selection from the ' + str(len(labels)) + ' supplied options '
        'answers it.')


def _requirement(requirement_id: str, title: str, status: str, *, code: str = '',
                 bearing: str = '', source: str = 'PERSISTED_STATUS') -> RequirementFinding:
    return RequirementFinding(requirement_id=requirement_id, title=title,
                              status=status, code=code, bearing=bearing,
                              source=source)


_TITLES = {
    'MV-01': 'Applicable measurement specification exists',
    'MV-02': 'Measurement construct matches the objective',
    'MV-03': 'Intended respondent population defined',
    'MV-04': 'Supported fixed-option response format',
    'MV-05': 'Measurement-source reference recorded',
    'MV-06': 'Required business-context parameters supplied',
    'MV-07': 'Reference period recorded where applicable',
    'MV-08': 'Interpretation limitations recorded',
    'MV-09': 'Selection constraints coherent',
    'MV-10': 'Scientific approval state',
    'MV-11': 'Measurement version bound',
}

_STATUS_MAP = {'PASS': 'PASS', 'FAIL': 'FAIL', 'STRUCTURALLY_VALID': 'PASS',
               'SEMANTICALLY_VALID': 'PASS', 'SOURCE_BOUND': 'PASS',
               'UNDER_REVIEW': 'UNVERIFIED', 'ABSTAINED': 'UNVERIFIED'}


def requirement_findings(input_: QGExplanationInput, body: dict) -> list[RequirementFinding]:
    """The eleven requirements, from the strongest record available.

    A persisted ``ValidationReport`` wins. Otherwise a finding is derived from the
    column the validator wrote, and only where such a column exists. The rest are
    ``UNVERIFIED`` with a code naming the absent record — which is the truth, and
    the reason ``measurement_requirements_satisfied`` is False for every stored
    candidate: no MV report is persisted alongside a candidate, so seven of the
    eleven requirements cannot be cited at all.
    """
    report = input_.measurement_report or {}
    checks = report.get('checks') if isinstance(report, dict) else None
    if isinstance(checks, list) and checks:
        findings = []
        for check in checks:
            if not isinstance(check, dict):
                continue
            check_id = str(check.get('check_id') or '')
            if check_id not in _TITLES:
                continue
            findings.append(_requirement(
                check_id, str(check.get('title') or _TITLES[check_id]),
                str(check.get('status') or 'UNVERIFIED'),
                code=str(check.get('reason_code') or ''),
                source='PERSISTED_REPORT'))
        if findings:
            return sorted(findings, key=lambda f: f.requirement_id)

    findings = []
    # MV-01 — a specification exists and is approved.
    if input_.measurement_id:
        findings.append(_requirement('MV-01', _TITLES['MV-01'], 'PASS',
                                     bearing=('The item names measurement ' +
                                              str(input_.measurement_id) + '.')))
    elif input_.measurement_basis == 'PROPOSED_NOT_CONFIRMED':
        findings.append(_requirement(
            'MV-01', _TITLES['MV-01'], 'UNVERIFIED',
            code='MEASUREMENT_PROPOSED_NOT_CONFIRMED',
            bearing=('The measurement basis is PROPOSED_NOT_CONFIRMED: the item '
                     'proposes a measurement rather than using an approved one.')))
    else:
        findings.append(_requirement(
            'MV-01', _TITLES['MV-01'], 'UNVERIFIED', code='MEASUREMENT_NOT_RECORDED',
            bearing='No measurement specification is recorded for this item.'))

    # MV-02 — construct match, from the semantic verdict the validator wrote.
    findings.append(_requirement(
        'MV-02', _TITLES['MV-02'],
        _STATUS_MAP.get(input_.semantic_status, 'UNVERIFIED'),
        code='' if input_.semantic_status in ('PASS', 'SEMANTICALLY_VALID')
        else 'SEMANTIC_' + (input_.semantic_status or 'NOT_RECORDED'),
        bearing='Recorded semantic verdict: ' + (input_.semantic_status or 'none') + '.'))

    # MV-03 — population. Not persisted in any column this module can read.
    findings.append(_requirement(
        'MV-03', _TITLES['MV-03'], 'UNVERIFIED', code='POPULATION_NOT_RECORDED',
        bearing=('The intended respondent population is not recorded on the candidate '
                 'row, so this requirement cannot be established from the record.')))

    # MV-04 — supported format, from the structural verdict.
    findings.append(_requirement(
        'MV-04', _TITLES['MV-04'],
        _STATUS_MAP.get(input_.structural_status, 'UNVERIFIED'),
        code='' if input_.structural_status in ('PASS', 'STRUCTURALLY_VALID')
        else 'STRUCTURAL_' + (input_.structural_status or 'NOT_RECORDED'),
        bearing='Recorded structural verdict: ' + (input_.structural_status or 'none') + '.'))

    # MV-05 — source reference, from the provenance verdict.
    findings.append(_requirement(
        'MV-05', _TITLES['MV-05'],
        _STATUS_MAP.get(input_.provenance_status, 'UNVERIFIED'),
        code='' if input_.provenance_status in ('PASS', 'SOURCE_BOUND')
        else 'PROVENANCE_' + (input_.provenance_status or 'NOT_RECORDED'),
        bearing='Recorded provenance verdict: ' + (input_.provenance_status or 'none') + '.'))

    # MV-06 — business-context parameters. Not persisted per parameter.
    findings.append(_requirement(
        'MV-06', _TITLES['MV-06'], 'UNVERIFIED', code='PARAMETERS_NOT_RECORDED',
        bearing=('The required business-context parameters are not recorded on the '
                 'candidate row, so this requirement cannot be established.')))

    # MV-07 — reference period.
    period = str(body.get('reference_period') or '').strip()
    findings.append(_requirement(
        'MV-07', _TITLES['MV-07'], 'PASS' if period else 'UNVERIFIED',
        code='' if period else 'REFERENCE_PERIOD_ABSENT',
        bearing=('A reference period is recorded: ' + repr(period[:160]) + '.')
        if period else 'No reference period is recorded on the proposal.'))

    # MV-08 — limitations.
    limitations = str(body.get('limitations') or '').strip()
    findings.append(_requirement(
        'MV-08', _TITLES['MV-08'], 'PASS' if len(limitations) >= 20 else 'FAIL',
        code='' if len(limitations) >= 20 else 'LIMITATIONS_INCOMPLETE',
        bearing=('Limitations are recorded (' + str(len(limitations)) +
                 ' characters).') if limitations else 'No limitations are recorded.'))

    # MV-09 — selection constraints, from the structural verdict.
    findings.append(_requirement(
        'MV-09', _TITLES['MV-09'],
        _STATUS_MAP.get(input_.structural_status, 'UNVERIFIED'),
        code='' if input_.structural_status in ('PASS', 'STRUCTURALLY_VALID')
        else 'SELECTION_NOT_VERIFIED',
        bearing=('Selection constraints are coherent as far as the structural verdict '
                 'records.')))

    # MV-10 — scientific approval. No generated candidate has one, ever.
    findings.append(_requirement(
        'MV-10', _TITLES['MV-10'], 'UNVERIFIED',
        code='SCIENTIFIC_APPROVAL_NOT_RECORDED',
        bearing=('No scientific approval is recorded for a generated candidate. This '
                 'is the requirement that keeps every stored candidate short of '
                 'satisfying the full set, and it is not a defect in the question.')))

    # MV-11 — version bound.
    version = str(input_.measurement_version or '').strip()
    findings.append(_requirement(
        'MV-11', _TITLES['MV-11'], 'PASS' if version else 'UNVERIFIED',
        code='' if version else 'MEASUREMENT_VERSION_NOT_BOUND',
        bearing=('Measurement version ' + version + ' is bound.') if version
        else 'No measurement version is bound to the item.'))

    return sorted(findings, key=lambda f: f.requirement_id)


def supporting_facts(input_: QGExplanationInput, body: dict) -> list[SupportingFact]:
    """Which confirmed facts the proposal actually rests on.

    Only what the proposal cites. A fact that merely happens to be true and
    unused is not support, and listing it would inflate the grounding.
    """
    facts: ConfirmedFacts = input_.confirmed_facts
    cited = [str(f) for f in (body.get('used_confirmed_facts') or [])]
    fields = {
        'question': str(body.get('question') or ''),
        'response_options': ' '.join(_labels(body)),
        'construct_interpretation': str(body.get('construct_interpretation') or ''),
        'denominator_specification': str(body.get('denominator_specification') or ''),
        'reference_period': str(body.get('reference_period') or ''),
    }
    out: list[SupportingFact] = []
    for value in cited:
        if value in facts.source_refs:
            kind = 'SOURCE_REF'
        elif value in facts.confirmed_numbers:
            kind = 'CONFIRMED_NUMBER'
        elif value in facts.confirmed_currency:
            kind = 'CONFIRMED_CURRENCY'
        elif any(value.lower() == str(o).lower() for o in facts.confirmed_offers):
            kind = 'CONFIRMED_OFFER'
        else:
            # The validator would have refused this. Reporting it here rather than
            # dropping it keeps the discrepancy visible.
            kind = 'SOURCE_REF'
        used_in = [name for name, text in fields.items() if value and value in text]
        out.append(SupportingFact(value=value, kind=kind, used_in=used_in))
    return out


def _abstention_verdict(body: dict) -> tuple[str, str]:
    """Whether the recorded abstention is justified by its own reason code."""
    code = str(body.get('abstention_code') or '')
    missing = [str(m) for m in (body.get('missing_business_facts') or [])]
    if code == 'QG_OBJECTIVE_NOT_RESEARCH_SUITABLE':
        if missing:
            return 'REVISE', (
                'The abstention names QG_OBJECTIVE_NOT_RESEARCH_SUITABLE, which means '
                'nothing is missing and the objective is the defect, but it also names '
                'missing facts (' + ', '.join(missing) + '). The two contradict.')
        return 'ABSTAIN', (
            'The abstention is justified as recorded: the objective is not a customer '
            'question, nothing is missing from the packet, and the objective is the '
            'defect. No wording or option set could rescue it.')
    if code == 'QG_OBJECTIVE_NOT_MEASURABLE':
        if not missing:
            return 'REVISE', (
                'The abstention names QG_OBJECTIVE_NOT_MEASURABLE but lists no missing '
                'fact, so it does not say what would make the objective measurable.')
        return 'ABSTAIN', (
            'The abstention is justified as recorded: a legitimate research aim that '
            'these confirmed facts cannot measure in the supported formats, missing ' +
            ', '.join(missing) + '.')
    if not code:
        # Payloads written before the V6-SAFE encoding carry no code and are still
        # valid under the rule that preceded it. Refusing them here would report a
        # correctly recorded abstention as a defect, so the legacy shape is
        # accepted and the missing code is reported as a data-quality note.
        if missing:
            return 'ABSTAIN', (
                'The abstention is valid under the rule that preceded the reason-code '
                'encoding: it names the missing facts (' + ', '.join(missing) + ') that '
                'made the objective unmeasurable. The payload records no reason code, '
                'because it predates the encoding; the abstention itself stands.')
        return 'REVISE', (
            'The abstention carries no reason code and names no missing fact, so it '
            'cannot be distinguished from a model that gave up.')
    return 'REVISE', ('The abstention code ' + repr(code) + ' is not one of the two '
                      'supported reasons.')


def explain(input_: QGExplanationInput) -> QGExplanationOutput:
    """Render the explanation for one proposal. Deterministic and side-effect free."""
    body = dict(input_.candidate or {})
    try:
        QGCandidate.model_validate(body)
    except Exception as exc:  # noqa: BLE001 - reported, never raised onward
        return insufficient_input_output(
            input_=input_,
            reason='The recorded proposal does not satisfy the QG candidate contract ('
                   + type(exc).__name__ + '), so it cannot be explained as a candidate.')

    construct = (str(body.get('construct_interpretation') or '').strip()
                 or str(body.get('measurement_description') or '').strip()
                 or str(input_.confirmed_facts.objective_text or '').strip())
    if not construct:
        return insufficient_input_output(
            input_=input_,
            reason='The proposal records no construct interpretation, no measurement '
                   'description and no objective text, so the intended construct cannot '
                   'be stated.')

    adequacy, adequacy_reason = format_fit(input_.response_format, body)
    alignment, alignment_reason = stem_alignment(body)
    findings = requirement_findings(input_, body)
    facts = supporting_facts(input_, body)
    failed = [f for f in findings if f.status == 'FAIL']
    satisfied = bool(findings) and all(f.status == 'PASS' for f in findings)

    unverified: list[str] = [str(a) for a in (body.get('unresolved_assumptions') or [])]
    if not input_.confirmed_facts.bdj_findings:
        unverified.append(
            'No BDJ finding is attached to this candidate, so no earlier evidence '
            'finding corroborates the construct.')
    unverified.append(
        'No pretest, pilot or fielding is recorded for a generated candidate; nothing '
        'here has been answered by a respondent.')
    if input_.response_format == 'ORDERED_SCALE':
        unverified.append(
            'The direction of the ordinal scale is not established by the record: the '
            'standard requires order 0 to be the lowest degree, and whether this '
            'construct counts up or down is an owner decision.')

    corrections: list[str] = []
    if adequacy == 'INAPPROPRIATE':
        corrections.append(
            'Change the response format: ' + adequacy_reason)
    if alignment == 'MISALIGNED':
        corrections.append(
            'Rewrite the stem: ' + alignment_reason)
    for finding in findings:
        if finding.status == 'FAIL' and finding.code:
            corrections.append(
                finding.requirement_id + ' ' + finding.title + ' failed with ' +
                finding.code + '. ' + finding.bearing)
    # Grounding corrections the validator would apply, reported rather than assumed.
    facts_obj = input_.confirmed_facts
    unsourced = _numbers(str(body.get('question') or '')) - set(facts_obj.confirmed_numbers)
    if unsourced:
        corrections.append(
            'Remove or confirm the unsourced number(s) ' + ', '.join(sorted(unsourced)) +
            ' in the stem; the entrepreneur has confirmed only ' +
            (', '.join(facts_obj.confirmed_numbers) or 'none') + '.')
    offered = _currency(str(body.get('question') or ''))
    if not offered <= set(facts_obj.confirmed_currency):
        corrections.append(
            'Remove or confirm the unsourced amount(s) ' +
            ', '.join(sorted(offered - set(facts_obj.confirmed_currency))) + '.')

    if input_.decision == 'ABSTAIN_NEEDS_REVIEW':
        action, action_reason = _abstention_verdict(body)
    elif adequacy == 'INAPPROPRIATE' or alignment == 'MISALIGNED':
        action, action_reason = 'REVISE', (
            'The proposal is answerable but not as declared: ' +
            '; '.join(corrections[:2]))
    elif failed:
        # A correction is already emitted for every FAILED requirement, and
        # recommending DRAFT beside a correction is a self-contradicting payload.
        # The structural/semantic branch below reads the *recorded* verdict; this
        # one reads the findings this renderer just computed, which is where a
        # requirement can fail without the recorded status saying so — MV-08 is
        # derived from the proposal's own limitations text.
        action, action_reason = 'REVISE', (
            'A requirement failed (' + ', '.join(
                f.requirement_id for f in failed) + '), so the item is not a candidate '
            'until the failing requirement is corrected. The failing requirement is '
            'named in the corrections; this is a defect in the proposal, not a '
            'missing governance record.')
    elif input_.structural_status == 'FAIL' or input_.semantic_status == 'FAIL':
        action, action_reason = 'REVISE', (
            'A recorded validator verdict failed, so the item is not a candidate until '
            'the failing requirement is corrected.')
    else:
        action, action_reason = 'DRAFT', (
            'No proposal-level defect is recorded: the format matches the construct, '
            'the stem is answerable from the option set, and no requirement failed. '
            'The item remains a draft for owner review, not an approved measurement.')

    limitations = [
        'This explanation reports the recorded proposal. It does not measure, approve, '
        'admit or field anything, and it carries no authority.',
        'A missing governance record is reported as unverified, not as a defect in the '
        'question. The two are different problems with different owners.',
    ]
    if not satisfied:
        blocked = [f.requirement_id for f in findings if f.status != 'PASS']
        limitations.append(
            'The full requirement set is not satisfied: ' + ', '.join(blocked) +
            ' are not PASS. No generated candidate can satisfy MV-10, because no '
            'scientific approval is recorded for one.')
    if input_.decision == 'ABSTAIN_NEEDS_REVIEW' and not str(body.get('abstention_code') or ''):
        limitations.append(
            'This abstention payload predates the reason-code encoding, so it carries '
            'no abstention_code. It is valid under the rule that preceded the encoding, '
            'and it is reported as such rather than as a defect.')

    return QGExplanationOutput(
        candidate_id=input_.candidate_id,
        assessment_id=input_.assessment_id,
        output_sha256=input_.output_sha256,
        response_format=input_.response_format,
        decision=input_.decision,
        intended_construct=construct,
        format_adequacy=adequacy,
        format_rationale=adequacy_reason,
        stem_option_alignment=alignment,
        stem_option_rationale=alignment_reason,
        measurement_requirements_satisfied=satisfied,
        requirement_findings=findings,
        supporting_facts=facts,
        unverified_assumptions=unverified,
        recommended_action=action,
        action_rationale=action_reason,
        corrections=corrections,
        limitations=limitations,
        origin='DETERMINISTIC_TEMPLATE',
    )
