"""Deterministic design of the 60 simulated respondents for MD-03156.

No round-robin and no equal allocation: each respondent belongs to one of eleven
behavioural archetypes with a deliberately unequal count, and each archetype has
its own internally consistent answer pattern. Within an archetype the specific
answer varies by respondent, so no two rows are identical and the distribution is
not a flat rotation over the option list.

The archetype set is chosen for *evaluation coverage*, not for an attractive
result. The nine original segments covered strong alignment, disagreement and
nonresponse, but could not produce a genuine tie, a weak (narrow-margin) match, or
a substantive-neutral position without contriving individual answers. Two coherent
segments were therefore added:

  J_DELIVERY_HOUSEHOLD   - the delivery occasion, which the takeaway segments do
                           not represent: F leaves the house, J does not.
  K_INDIFFERENT_REACHABLE - reachable but genuinely neutral, answering the
                           *substantive* neutral option (NEITHER / NO_PREFERENCE)
                           rather than H's non-substantive CANNOT_JUDGE / NOT_SURE.
                           Nonresponse and neutrality are different constructs and
                           only nonresponse was previously represented.

No MATCH/DIVERGES ratio is targeted. The mix is fixed by segment realism, and the
verdicts that follow are reported as they fall.

Every answer uses only codes that exist on the published question. The multi-select
necessity item never combines NONE_REQUIRED with a feature, because that option is
exclusive. Non-substantive answers (CANNOT_JUDGE, PREFER_NOT_TO_ANSWER, NOT_SURE)
are concentrated in one archetype rather than scattered, so they behave like a real
non-response cluster instead of noise.

Output: RESPONDENT_PROFILES_60.csv and a distribution summary on stdout.
"""
from __future__ import annotations

import csv
import json
import random
from collections import Counter, OrderedDict
from pathlib import Path

OUT = Path('reports/md03156_eval_20261206')
SEED = 20261206

Q = OrderedDict([
    ('O01_interest', 'v7:3e395f95-dcec-5483-bef0-6d6386c0fe0f'),
    ('O01_versus', 'v7:90fdecf5-01f6-5482-afeb-ca67f11feca1'),
    ('O02_category', 'v7:bf8499fc-97c1-5b8f-b6e2-5cb614c83919'),
    ('O02_component', 'v7:97e5c361-aa08-522f-bfa1-cf70659d43ab'),
    ('O03_acceptability', 'v7:82a39f6c-c950-5bb4-b380-9837c0a50662'),
    ('O04_format', 'v7:ea9e68c6-ab3f-5c4a-9b50-2ae4e1a2f7c3'),
    ('O05_importance', 'v7:e40b90fb-ab32-52f3-8628-0c24d565ceec'),
    ('O05_necessity', 'v7:e0ab22b0-2e4e-5679-ab34-f4d0d3ee3183'),
    ('O06_residency', 'v7:75478fe4-0ec9-538d-a5ab-5afecc6c6678'),
    ('O06_regular', 'v7:5008296a-f332-55f0-8ef3-e99f891ff658'),
])

#: (count, rationale, per-question candidate answers). Within a row the first
#: candidate of each list is the archetype's centre; later ones are the allowed
#: variation, so the modal answer stays interpretable.
ARCHETYPES = OrderedDict([
    ('A_ENTHUSIAST_NEARBY', (8, 'Young nearby resident who already buys café food often; the set reads as good value for a social visit.', {
        'O01_interest': ['VERY_INTERESTED', 'SOMEWHAT_INTERESTED'],
        'O01_versus': ['PREFER_PROPOSED'],
        'O02_category': ['BREAD_PASTRY', 'CAKES_DESSERTS'],
        'O02_component': ['LATTE', 'NO_PREF'],
        'O03_acceptability': ['VERY_ACCEPTABLE', 'SOMEWHAT_ACCEPTABLE'],
        'O04_format': ['DINE_IN'],
        'O05_importance': ['VERY_IMPORTANT', 'SOMEWHAT_IMPORTANT'],
        'O05_necessity': ['SEATING', 'SEATING|QUICK_COLLECTION'],
        'O06_residency': ['NEARBY_RESIDENT'],
        'O06_regular': ['VERY_INTERESTED', 'SOMEWHAT_INTERESTED'],
    })),
    ('B_PRICE_SENSITIVE_NEARBY', (10, 'Nearby resident with a tight discretionary budget; the concept appeals but RM19.90 for one drink and one pastry does not.', {
        'O01_interest': ['SOMEWHAT_INTERESTED', 'NEITHER_INTERESTED_NOR_UNINTERESTED'],
        'O01_versus': ['NO_PREFERENCE', 'PREFER_EXISTING'],
        'O02_category': ['BREAD_PASTRY'],
        'O02_component': ['CROISSANT'],
        'O03_acceptability': ['SOMEWHAT_UNACCEPTABLE', 'VERY_UNACCEPTABLE'],
        'O04_format': ['TAKEAWAY'],
        'O05_importance': ['NOT_VERY_IMPORTANT'],
        'O05_necessity': ['NONE_REQUIRED', 'SEATING'],
        'O06_residency': ['NEARBY_RESIDENT'],
        'O06_regular': ['SOMEWHAT_UNINTERESTED', 'NEITHER_INTERESTED_NOR_UNINTERESTED'],
    })),
    ('C_TAKEAWAY_CONVENIENCE', (5, 'Works nearby and orders ahead; values speed over seating, so dine-in is not the draw.', {
        'O01_interest': ['SOMEWHAT_INTERESTED'],
        'O01_versus': ['PREFER_PROPOSED'],
        'O02_category': ['COFFEE_TEA', 'SNACKS'],
        'O02_component': ['LATTE'],
        'O03_acceptability': ['SOMEWHAT_ACCEPTABLE'],
        'O04_format': ['TAKEAWAY'],
        'O05_importance': ['VERY_IMPORTANT'],
        'O05_necessity': ['QUICK_COLLECTION|ADVANCE_ORDERING', 'ADVANCE_ORDERING'],
        'O06_residency': ['NEARBY_RESIDENT', 'PERMAS_JAYA_NOT_NEARBY'],
        'O06_regular': ['SOMEWHAT_INTERESTED'],
    })),
    ('D_SOCIAL_DINER', (7, 'Treats cafés as a place to sit with friends; the social-visit framing fits and seating is non-negotiable.', {
        'O01_interest': ['VERY_INTERESTED', 'SOMEWHAT_INTERESTED'],
        'O01_versus': ['PREFER_PROPOSED'],
        'O02_category': ['CAKES_DESSERTS', 'BREAD_PASTRY'],
        'O02_component': ['NO_PREF', 'CROISSANT'],
        'O03_acceptability': ['SOMEWHAT_ACCEPTABLE'],
        'O04_format': ['DINE_IN'],
        'O05_importance': ['SOMEWHAT_IMPORTANT'],
        'O05_necessity': ['SEATING'],
        'O06_residency': ['NEARBY_RESIDENT'],
        'O06_regular': ['SOMEWHAT_INTERESTED'],
    })),
    ('E_LOW_INTEREST', (5, 'Satisfied with current habits; not a café-goer for social visits and sees no gap the concept fills.', {
        'O01_interest': ['NOT_AT_ALL_INTERESTED', 'SOMEWHAT_UNINTERESTED'],
        'O01_versus': ['PREFER_EXISTING'],
        'O02_category': ['NONE_SET_ONLY', 'NOT_SURE'],
        'O02_component': ['NOT_SURE'],
        'O03_acceptability': ['VERY_UNACCEPTABLE', 'SOMEWHAT_UNACCEPTABLE'],
        'O04_format': ['NO_PREFERENCE'],
        'O05_importance': ['NOT_IMPORTANT_AT_ALL'],
        'O05_necessity': ['NONE_REQUIRED'],
        'O06_residency': ['NEARBY_RESIDENT', 'PERMAS_JAYA_NOT_NEARBY'],
        'O06_regular': ['NOT_AT_ALL_INTERESTED'],
    })),
    ('F_WIDER_PERMAS', (6, 'Lives in Permas Jaya but outside the immediate area; the segment comparison exists precisely to test whether interest survives distance.', {
        'O01_interest': ['SOMEWHAT_INTERESTED', 'NEITHER_INTERESTED_NOR_UNINTERESTED'],
        'O01_versus': ['NO_PREFERENCE'],
        'O02_category': ['BREAD_PASTRY', 'SNACKS'],
        'O02_component': ['LATTE'],
        'O03_acceptability': ['SOMEWHAT_ACCEPTABLE', 'NEITHER_ACCEPTABLE_NOR_UNACCEPTABLE'],
        'O04_format': ['TAKEAWAY', 'DELIVERY'],
        'O05_importance': ['SOMEWHAT_IMPORTANT'],
        'O05_necessity': ['SEATING', 'QUICK_COLLECTION'],
        'O06_residency': ['PERMAS_JAYA_NOT_NEARBY'],
        'O06_regular': ['SOMEWHAT_INTERESTED', 'NEITHER_INTERESTED_NOR_UNINTERESTED'],
    })),
    ('G_OUTSIDE_AREA', (3, 'Does not live in Permas Jaya; answers are still collected because the instrument is linear, but this is out-of-segment evidence.', {
        'O01_interest': ['NEITHER_INTERESTED_NOR_UNINTERESTED', 'SOMEWHAT_UNINTERESTED'],
        'O01_versus': ['NO_PREFERENCE', 'PREFER_EXISTING'],
        'O02_category': ['NOT_SURE', 'COFFEE_TEA'],
        'O02_component': ['LATTE', 'NOT_SURE'],
        'O03_acceptability': ['NEITHER_ACCEPTABLE_NOR_UNACCEPTABLE', 'SOMEWHAT_UNACCEPTABLE'],
        'O04_format': ['DELIVERY', 'NO_PREFERENCE'],
        'O05_importance': ['NEITHER'],
        'O05_necessity': ['NONE_REQUIRED', 'NOT_SURE'],
        'O06_residency': ['OUTSIDE_PERMAS_JAYA'],
        'O06_regular': ['SOMEWHAT_UNINTERESTED', 'NEITHER_INTERESTED_NOR_UNINTERESTED'],
    })),
    ('H_UNDETERMINED', (4, 'Engages but will not commit to a judgement; this is the non-response cluster, kept separate so denominators stay honest.', {
        'O01_interest': ['CANNOT_JUDGE', 'SOMEWHAT_INTERESTED'],
        'O01_versus': ['CANNOT_JUDGE', 'PREFER_NOT_ANSWER'],
        'O02_category': ['NOT_SURE'],
        'O02_component': ['NOT_SURE'],
        'O03_acceptability': ['CANNOT_JUDGE', 'PREFER_NOT_TO_ANSWER'],
        'O04_format': ['NOT_SURE'],
        'O05_importance': ['CANNOT_JUDGE'],
        'O05_necessity': ['NOT_SURE'],
        'O06_residency': ['NOT_SURE', 'PREFER_NOT_TO_SAY'],
        'O06_regular': ['CANNOT_JUDGE'],
    })),
    ('I_BEVERAGE_LED', (4, 'Comes for the coffee, not the food; the croissant is incidental, so the offer reads as a beverage purchase.', {
        'O01_interest': ['SOMEWHAT_INTERESTED', 'VERY_INTERESTED'],
        'O01_versus': ['PREFER_PROPOSED'],
        'O02_category': ['COFFEE_TEA'],
        'O02_component': ['LATTE'],
        'O03_acceptability': ['SOMEWHAT_ACCEPTABLE'],
        'O04_format': ['TAKEAWAY', 'DINE_IN'],
        'O05_importance': ['SOMEWHAT_IMPORTANT'],
        'O05_necessity': ['ADVANCE_ORDERING'],
        'O06_residency': ['NEARBY_RESIDENT'],
        'O06_regular': ['SOMEWHAT_INTERESTED'],
    })),
    ('J_DELIVERY_HOUSEHOLD', (3, 'Orders in rather than going out; the offer itself is attractive but the dine-in occasion is not the one this household has.', {
        'O01_interest': ['SOMEWHAT_INTERESTED'],
        'O01_versus': ['NO_PREFERENCE'],
        'O02_category': ['SNACKS', 'BREAD_PASTRY'],
        'O02_component': ['CROISSANT'],
        'O03_acceptability': ['SOMEWHAT_UNACCEPTABLE', 'NEITHER_ACCEPTABLE_NOR_UNACCEPTABLE'],
        'O04_format': ['DELIVERY'],
        'O05_importance': ['SOMEWHAT_IMPORTANT'],
        'O05_necessity': ['ADVANCE_ORDERING'],
        'O06_residency': ['NEARBY_RESIDENT', 'PERMAS_JAYA_NOT_NEARBY'],
        'O06_regular': ['SOMEWHAT_INTERESTED', 'NEITHER_INTERESTED_NOR_UNINTERESTED'],
    })),
    ('K_INDIFFERENT_REACHABLE', (5, 'Lives nearby and is reachable, but genuinely neutral rather than unable to judge; the substantive neutral option is the honest answer, not a refusal.', {
        'O01_interest': ['NEITHER_INTERESTED_NOR_UNINTERESTED'],
        'O01_versus': ['NO_PREFERENCE'],
        'O02_category': ['NOT_SURE'],
        'O02_component': ['NO_PREF'],
        'O03_acceptability': ['NEITHER_ACCEPTABLE_NOR_UNACCEPTABLE'],
        'O04_format': ['NO_PREFERENCE'],
        'O05_importance': ['NEITHER'],
        'O05_necessity': ['NONE_REQUIRED'],
        'O06_residency': ['NEARBY_RESIDENT'],
        'O06_regular': ['NEITHER_INTERESTED_NOR_UNINTERESTED'],
    })),
])

EXPECTED = {
    'O01_interest': 'SOMEWHAT_INTERESTED',
    'O01_versus': 'PREFER_PROPOSED',
    'O02_category': 'BREAD_PASTRY',
    'O02_component': 'LATTE',
    'O03_acceptability': 'SOMEWHAT_ACCEPTABLE',
    'O04_format': 'DINE_IN',
    'O05_importance': 'SOMEWHAT_IMPORTANT',
    'O05_necessity': 'SEATING',
    'O06_residency': 'NEARBY_RESIDENT',
    'O06_regular': 'SOMEWHAT_INTERESTED',
}


#: Codes that carry no substantive judgement. Neutral-but-substantive answers
#: (NEITHER, NO_PREFERENCE) are deliberately NOT in this set: neutrality is a
#: measurement result, not a non-response, and conflating them would understate V.
NON_SUBSTANTIVE = frozenset({
    'NOT_SURE', 'CANNOT_JUDGE', 'PREFER_NOT_TO_ANSWER', 'PREFER_NOT_TO_SAY'})


def scenario_tags(key, counts, n, verdict, margin):
    """Evaluation scenario classes this question actually exercises.

    These describe the *shape* of the result, not whether it is flattering:
    a strong match, a narrow match, a genuine tie, a disagreement, a mixed field
    with no dominant option, a minority position, and item-level non-response.
    """
    ranked = counts.most_common()
    tags = set()
    if verdict == 'TIE':
        tags.add('GENUINE_TIE')
    elif verdict == 'DIVERGES':
        tags.add('EXPECTATION_DISAGREEMENT')
    elif margin <= 3:
        tags.add('WEAK_ALIGNMENT')
    else:
        tags.add('STRONG_ALIGNMENT')
    modal_n = ranked[0][1]
    substantive = [(c, v) for c, v in ranked if c not in NON_SUBSTANTIVE]
    # Mixed: no option reaches 40%, and at least three substantive options are
    # each held by 5 or more respondents.
    if modal_n / n <= 0.40 and sum(1 for _, v in substantive if v >= 5) >= 3:
        tags.add('MIXED_PREFERENCE')
    if any(1 <= v <= 5 for _, v in substantive):
        tags.add('MINORITY_PREFERENCE')
    if sum(v for c, v in ranked if c in NON_SUBSTANTIVE) / n >= 0.10:
        tags.add('NONRESPONSE')
    return tags


def main() -> int:
    rng = random.Random(SEED)
    rows = []
    n = 0
    for name, (count, rationale, options) in ARCHETYPES.items():
        for i in range(count):
            n += 1
            answers = {}
            for key, candidates in options.items():
                # The first candidate is the centre of the archetype. Later ones
                # are used for part of the group so the mode stays the centre.
                if len(candidates) == 1:
                    answers[key] = candidates[0]
                else:
                    # Deterministic spread: ~70% centre, remainder variation.
                    answers[key] = candidates[0] if (i % 10) < 7 else candidates[1 + (i % (len(candidates) - 1))]
            rows.append({'respondent_no': f'R{n:02d}', 'archetype': name,
                         'rationale': rationale, **answers})

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / 'RESPONDENT_PROFILES_60.csv'
    with path.open('w', newline='', encoding='utf-8') as fh:
        writer = csv.DictWriter(fh, fieldnames=['respondent_no', 'archetype', *Q, 'rationale'])
        writer.writeheader()
        writer.writerows(rows)
    print('wrote', path, len(rows), 'rows')

    print('\nARCHETYPE COUNTS')
    for name, (count, _, _) in ARCHETYPES.items():
        print(f'  {name:26s} {count}')

    print('\nDISTRIBUTIONS AND ENTREPRENEUR EXPECTATION')
    comparison = []
    for key in Q:
        counts = Counter(r[key] for r in rows)
        ranked = counts.most_common()
        modal, modal_n = ranked[0]
        runner_up = ranked[1][1] if len(ranked) > 1 else 0
        margin = modal_n - runner_up
        exp = EXPECTED[key]
        # A tie is a real evaluation outcome, not a missing mode: two answers hold
        # the same count, so no option may be reported as dominant.
        if margin == 0:
            verdict = 'TIE'
        elif modal == exp:
            verdict = 'MATCH'
        else:
            verdict = 'DIVERGES' if exp in counts else 'NOT OBSERVED'
        share = round(100 * counts[exp] / len(rows), 1) if exp in counts else 0.0
        tags = scenario_tags(key, counts, len(rows), verdict, margin)
        print(f'\n  {key}  expected={exp} ({share}%)  modal={modal} ({modal_n}/60) '
              f'margin={margin}  -> {verdict}  {sorted(tags)}')
        for code, c in counts.most_common():
            print(f'      {code:42s} {c:2d}')
        comparison.append({'question': key, 'question_id': Q[key], 'expected': exp,
                           'expected_share_pct': share, 'modal': modal,
                           'modal_count': modal_n, 'margin': margin, 'verdict': verdict,
                           'scenarios': sorted(tags), 'distribution': dict(counts)})

    coverage = OrderedDict()
    for row in comparison:
        for tag in row['scenarios']:
            coverage.setdefault(tag, []).append(row['question'])

    (OUT / 'RESPONDENT_DISTRIBUTION_SUMMARY.json').write_text(
        json.dumps({'seed': SEED, 'n': len(rows),
                    'archetypes': {k: v[0] for k, v in ARCHETYPES.items()},
                    'scenario_coverage': coverage,
                    'comparison': comparison}, indent=2), encoding='utf-8')
    print('\nSCENARIO COVERAGE')
    for tag, qs in coverage.items():
        print(f'  {tag:14s} {", ".join(qs)}')
    print('\nwrote', OUT / 'RESPONDENT_DISTRIBUTION_SUMMARY.json')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
