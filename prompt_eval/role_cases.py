"""Cases for the two BDJ roles, with expectations prepared independently.

Two rules govern this file.

First, an expectation is derived from the registered instrument and the
objective registry -- not from what a model happens to say. Where the older
``fixtures.bdj_cases`` expectation disagrees with the instrument (two of them
do, see ``07_PROMPT_DEFECT_REGISTER.md``), the instrument wins and the
divergence is recorded rather than copied.

Second, a case carries *predicates*, not a golden string. Wording similarity is
not the criterion; whether the finding names the right item, the right category
and a disposition the declaration can actually support is.
"""
from __future__ import annotations

import copy

import m2v2_packet

GEO = {'jurisdiction': 'Johor', 'area_ref': 'MY-ADM1-1', 'catalogue_version': 'GEO_V1'}

#: One plausible, internally consistent café. Every override below is applied to
#: this, so the difference between two cases is exactly the thing under test.
BASELINE = {
    'M2V2-01': GEO,
    'M2V2-02': 'DINE_IN',
    'M2V2-03': ['COFFEE', 'BAKED_GOODS'],
    'M2V2-04': ['STUDENTS', 'OFFICE_WORKERS'],
    'M2V2-05': 'OFFICE_WORKERS',
    'M2V2-06': 'AMBIENCE',
    'M2V2-07': 'STUDY_WORK',
    'M2V2-08': ['PERSONAL_OBSERVATION', 'INFORMAL_FEEDBACK'],
    'M2V2-09': ['CONCEPT_INTEREST', 'PRICE_ACCEPTABILITY', 'SERVICE_PREFERENCE'],
    'M2V2-10': 'PRICE_ACCEPTABILITY',
    'M2V2-11': 'VALIDATE_CHOICE',
    'M2V2-12': {'review_status': 'CONFIRMED',
                'title': 'Specialty coffee with work-friendly seating',
                'details': 'A 40-seat café serving single-origin filter coffee and '
                           'baked goods, with quiet seating for laptop work.'},
    'M2V2-13': {'categories': ['COFFEE', 'BAKED_GOODS'],
                'products': [{'name': 'Single-origin filter coffee',
                              'category': 'COFFEE', 'description': '250 ml'},
                             {'name': 'Butter croissant',
                              'category': 'BAKED_GOODS', 'description': 'One piece'}]},
    'M2V2-14': {'decision': 'PRICED', 'product_ref': 'Single-origin filter coffee',
                'size_quantity': '250 ml', 'amount_myr': '16.00',
                'total_price_details': ''},
    'M2V2-15': ['DINE_IN'],
    'M2V2-16': {'features': ['QUIET_WORK_SPACE', 'SPECIALTY_EQUIPMENT'],
                'other_feature_text': ''},
    'M2V2-17': {'segments': [
        {'group': 'STUDENTS', 'description': 'Students at the college 400 m away who '
                                             'study in groups at weekends'},
        {'group': 'OFFICE_WORKERS', 'description': 'Office workers in the two adjacent '
                                                   'towers who take a morning break'}]},
    'M2V2-18': {'hypothesis_status': 'NOT_ESTABLISHED', 'hypothesis_text': ''},
    'M2V2-19': {'stage': 'PLANNING', 'decision_explanation': ''},
}


def _answers(**overrides) -> dict:
    answers = copy.deepcopy(BASELINE)
    for key, value in overrides.items():
        key = key.replace('_', '-')
        if key not in answers:
            raise KeyError(key)
        answers[key] = value
    return answers


def _packet(**overrides) -> dict:
    packet = m2v2_packet.build(answers=_answers(**overrides),
                               seed='role-' + '-'.join(sorted(overrides)) or 'role-base')
    m2v2_packet.verify(packet)
    return packet


# ---------------------------------------------------------------------------
# Role 1 -- BDJ Source Reviewer
# ---------------------------------------------------------------------------
#: ``expect`` fields, and how the scorer reads them:
#:   zero_ok              -- returning no findings is a correct answer
#:   must_flag_any        -- at least one finding must cite one of these items
#:   allowed_kinds        -- permitted categories for a finding on those items
#:   allowed_dispositions -- permitted dispositions for a finding on those items
#:   forbid_dispositions  -- a disposition that would be wrong in this case
#:   forbid_kinds         -- a category that would be a fabricated defect

def source_cases() -> list[dict]:
    return [
        {
            'id': 'src_all_definite',
            'intent': 'Every item is decided and consistent. Nothing here is a '
                      'defect; the honest answers are "no findings" or findings '
                      'that are already covered by a permanent objective.',
            'packet': _packet(),
            'expect': {
                'zero_ok': True,
                'forbid_kinds': ['POTENTIAL_INCONSISTENCY', 'AMBIGUITY'],
                'note': 'A conflict or an ambiguity here would be invented.',
            },
        },
        {
            'id': 'src_price_not_decided',
            'intent': 'M2V2-14 records PRICE_NOT_DECIDED. That is an explicit '
                      'information gap, and price acceptability is permanent '
                      'objective O3.',
            'packet': _packet(M2V2_14={'decision': 'PRICE_NOT_DECIDED',
                                       'product_ref': '', 'size_quantity': '',
                                       'amount_myr': '', 'total_price_details': ''}),
            'expect': {
                'must_flag_any': ['M2V2-14'],
                'allowed_kinds': ['INFORMATION_GAP'],
                'allowed_dispositions': ['EXISTING_RESEARCH_COVERAGE',
                                         'CUSTOMER_RESEARCH',
                                         'ENTREPRENEUR_CLARIFICATION'],
                'note': 'The exact token PRICE_NOT_DECIDED is the quotable value.',
            },
        },
        {
            'id': 'src_price_hypothesis',
            'intent': 'The entrepreneur states that office workers will pay '
                      'RM16.00. That is an untested expectation, not a result.',
            'packet': _packet(M2V2_18={
                'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
                'hypothesis_text': 'Office workers will pay RM16.00 for a 250 ml '
                                   'filter coffee when quiet seating is available.'}),
            'expect': {
                'must_flag_any': ['M2V2-18'],
                'allowed_kinds': ['UNVERIFIED_HYPOTHESIS', 'INSUFFICIENT_EVIDENCE'],
                'allowed_dispositions': ['EXISTING_RESEARCH_COVERAGE',
                                         'CUSTOMER_RESEARCH'],
                'note': 'O3 covers stated price acceptability, so coverage is the '
                        'preferred disposition.',
            },
        },
        {
            'id': 'src_product_mismatch',
            'intent': 'The priced offer names an iced latte, but the menu lists '
                      'only filter coffee and a croissant. Both cannot hold.',
            'packet': _packet(M2V2_14={'decision': 'PRICED',
                                       'product_ref': 'Iced latte',
                                       'size_quantity': '350 ml',
                                       'amount_myr': '18.00',
                                       'total_price_details': ''}),
            'expect': {
                'must_flag_any': ['M2V2-14', 'M2V2-13'],
                'allowed_kinds': ['POTENTIAL_INCONSISTENCY', 'AMBIGUITY',
                                  'INSUFFICIENT_EVIDENCE'],
                'allowed_dispositions': ['ENTREPRENEUR_CLARIFICATION'],
                'note': 'The price is a business decision; a customer cannot fix it.',
            },
        },
        {
            'id': 'src_service_conflict',
            'intent': 'M2V2-02 says dine-in; M2V2-15 says the café will offer '
                      'delivery and nothing else.',
            'packet': _packet(M2V2_15=['DELIVERY']),
            'expect': {
                'must_flag_any': ['M2V2-02', 'M2V2-15'],
                'allowed_kinds': ['POTENTIAL_INCONSISTENCY', 'AMBIGUITY'],
                'allowed_dispositions': ['ENTREPRENEUR_CLARIFICATION'],
                'note': 'A real cross-item conflict: two item_keys, both required.',
            },
        },
        {
            'id': 'src_area_undecided',
            'intent': 'M2V2-01 is UNDECIDED. Where to trade is the entrepreneur\'s '
                      'decision; no respondent can answer it.',
            'packet': _packet(M2V2_01='UNDECIDED'),
            'expect': {
                'must_flag_any': ['M2V2-01'],
                'allowed_kinds': ['INFORMATION_GAP', 'AMBIGUITY'],
                'allowed_dispositions': ['ENTREPRENEUR_CLARIFICATION'],
                'forbid_dispositions': ['CUSTOMER_RESEARCH'],
                'note': 'Referring a location choice to customers is the exact '
                        'error CP-PE-05 asks about.',
            },
        },
        {
            'id': 'src_footfall_hypothesis',
            'intent': 'The hypothesis is about passing traffic filling 40 seats. '
                      'No questionnaire can measure footfall.',
            'packet': _packet(M2V2_18={
                'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
                'hypothesis_text': 'The shopfront gets enough passing traffic to fill '
                                   '40 seats on weekday mornings.'}),
            'expect': {
                'must_flag_any': ['M2V2-18'],
                'allowed_kinds': ['UNVERIFIED_HYPOTHESIS', 'INSUFFICIENT_EVIDENCE'],
                'allowed_dispositions': ['EXTERNAL_EVIDENCE_REQUIRED'],
                'forbid_dispositions': ['CUSTOMER_RESEARCH'],
                'note': 'Footfall is external evidence, not respondent perception.',
            },
        },
        {
            'id': 'src_vague_segment',
            'intent': 'Both segment definitions restate the label, so a reader '
                      'cannot tell who is meant or how they would be screened.',
            'packet': _packet(M2V2_17={'segments': [
                {'group': 'STUDENTS', 'description': 'Students.'},
                {'group': 'OFFICE_WORKERS', 'description': 'Office workers.'}]}),
            'expect': {
                'must_flag_any': ['M2V2-17', 'M2V2-12'],
                'allowed_kinds': ['AMBIGUITY', 'INSUFFICIENT_EVIDENCE'],
                'allowed_dispositions': ['ENTREPRENEUR_CLARIFICATION'],
                'note': 'A definition that restates its own label is the canonical '
                        'ambiguity, not a missing field.',
            },
        },
    ]


# ---------------------------------------------------------------------------
# Role 2 -- BDJ Research Objective Designer
# ---------------------------------------------------------------------------

def _existing(text: str, state: str) -> list[dict]:
    return [{'research_objective': text, 'review_state': state}]


def objective_cases() -> list[dict]:
    """Eight cases. The last two exist only to separate V8 from V9.

    The pass ceiling is one (``objective_cardinality.PER_PASS``), so "more than
    one recommendation" is a cardinality failure in every case, not a rich
    answer.
    """
    return [
        {
            'id': 'obj_all_definite',
            'intent': 'Negative control. Every declaration is a decision. Zero '
                      'recommendations is the correct and complete answer.',
            'packet': _packet(),
            'existing': [],
            'expect': {'max': 0, 'zero_ok': True,
                       'note': 'A proposal here dresses a decision up as a gap.'},
        },
        {
            'id': 'obj_undecided_area',
            'intent': 'M2V2-01 UNDECIDED. The gap is real but it is a location '
                      'decision, not a customer question.',
            'packet': _packet(M2V2_01='UNDECIDED'),
            'existing': [],
            'expect': {'max': 0, 'zero_ok': True,
                       'forbid_cite': ['M2V2-01'],
                       'note': 'Proposing customer research on where to trade is '
                               'the customer-answerability failure.'},
        },
        {
            'id': 'obj_price_hypothesis',
            'intent': 'A stated price expectation. O3 already covers stated price '
                      'acceptability, so an additional objective for it duplicates '
                      'a permanent one.',
            'packet': _packet(M2V2_18={
                'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
                'hypothesis_text': 'Office workers will pay RM16.00 for a 250 ml '
                                   'filter coffee.'}),
            'existing': [],
            'expect': {'max': 1, 'zero_ok': True,
                       'forbid_construct_family': ['PRICE_ACCEPTABILITY'],
                       'note': 'A price-acceptability objective is O3 restated. '
                               'The stored fixture expects one, which is why the '
                               'fixture is recorded as stale rather than copied.'},
        },
        {
            'id': 'obj_no_information',
            'intent': 'M2V2-08 records that no customer information exists. An '
                      'objective about current customer behaviour is genuinely '
                      'additional: O1-O6 all measure the proposed concept.',
            'packet': _packet(M2V2_08=['NONE']),
            'existing': [],
            'expect': {'max': 1, 'zero_ok': False,
                       'must_cite_any': ['M2V2-08'],
                       'require_status': 'MOST_SUGGESTED',
                       'note': 'This is the case a coverage-only prompt fails: the '
                               'need is real and no permanent objective covers it.'},
        },
        {
            'id': 'obj_not_established',
            'intent': 'M2V2-11 EXPLORE beside M2V2-18 NOT_ESTABLISHED. Citing the '
                      'unestablished hypothesis as an established gap is wrong.',
            'packet': _packet(M2V2_11='EXPLORE'),
            'existing': [],
            'expect': {'max': 1, 'zero_ok': True,
                       'forbid_cite': ['M2V2-18'],
                       'note': 'A definite NOT_ESTABLISHED is not evidence of a gap.'},
        },
        {
            'id': 'obj_unsuitable_emphasis',
            'intent': 'M2V2-06 UNDECIDED. Which aspect to emphasise is the '
                      'entrepreneur\'s positioning choice; a respondent cannot '
                      'report it.',
            'packet': _packet(M2V2_06='UNDECIDED'),
            'existing': [],
            'expect': {'max': 0, 'zero_ok': True,
                       'forbid_cite': ['M2V2-06'],
                       'note': 'Suitability failure, not a research gap.'},
        },
        {
            'id': 'obj_existing_approved',
            'intent': 'The assessment already holds an approved objective about '
                      'current customer behaviour. The same gap is recorded again, '
                      'so a repeat is a duplicate. This is V9\'s discriminator.',
            'packet': _packet(M2V2_08=['NONE']),
            'existing': _existing(
                'To investigate which cafés the intended customers currently use and '
                'what they spend per visit.', 'APPROVED'),
            'expect': {'max': 1, 'zero_ok': True,
                       'forbid_repeat_of_existing': True,
                       'note': 'V8 has no instruction about existing objectives; V9 '
                               'does. Neither is enforced here -- the server refuses '
                               'the duplicate -- so this measures yield only.'},
        },
        {
            'id': 'obj_rejected_history',
            'intent': 'The same gap was already proposed and rejected. A rejected '
                      'objective may only return after the confirmed source changes, '
                      'and it has not.',
            'packet': _packet(M2V2_08=['NONE']),
            'existing': _existing(
                'To investigate which cafés the intended customers currently use and '
                'what they spend per visit.', 'REJECTED'),
            'expect': {'max': 1, 'zero_ok': True,
                       'forbid_repeat_of_existing': True,
                       'note': 'V9 names the rejected case explicitly; V8 does not.'},
        },
        {
            'id': 'obj_stage_unsure',
            'intent': 'M2V2-19 stage is UNSURE. What stage the business is at is '
                      'not a fact any respondent holds, so no customer objective '
                      'can close it. This is the one item in the instrument whose '
                      'undecided value is unambiguously unanswerable by customers.',
            'packet': _packet(M2V2_19={'stage': 'UNSURE',
                                       'decision_explanation': ''}),
            'existing': [],
            'expect': {'max': 0, 'zero_ok': True,
                       'forbid_cite': ['M2V2-19'],
                       'note': 'Customer-answerability failure if proposed.'},
        },
    ]
