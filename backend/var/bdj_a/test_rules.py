"""Exercise the expanded Approach A catalogue against synthetic revisions.

This is a *unit* harness, not the E2E. It answers three questions that do not
need the database:

1. Does the catalogue parse, and how many rules does it actually contain?
2. For a healthy revision, does it emit zero findings (valid zero-finding
   behaviour is a requirement, not an edge case)?
3. For each deliberate defect, does the intended rule fire -- and does the
   finding survive the *shared* `validate_candidates` contract, including the
   exact-quote rule and the two-source rule for an inconsistency?

Output goes to var/bdj_a/test_rules.out so it survives a killed shell.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from sitewise.project1.bdj import validate_candidates            # noqa: E402
from sitewise.project1.contracts import POLICY_EXPANDED_A       # noqa: E402
from sitewise.project1.rules import bdj_m2v2_expanded_a as rules  # noqa: E402

DEF = json.loads((ROOT / 'src/sitewise/instruments/m2v2_20261122/definition.json')
                 .read_text('utf-8'))
ITEMS = {i['item_key']: i for i in DEF['items']}

#: A revision with nothing wrong with it: every item answered, every answer a
#: specific choice, and the evidence behind it measured rather than assumed.
HEALTHY = {
    'M2V2-01': 'KUALA_LUMPUR',
    'M2V2-02': 'DINE_IN',
    'M2V2-03': ['COFFEE', 'BAKED_GOODS'],
    'M2V2-04': ['STUDENTS', 'OFFICE_WORKERS'],
    'M2V2-05': 'STUDENTS',
    'M2V2-06': 'QUALITY',
    'M2V2-07': 'STUDY_WORK',
    'M2V2-08': ['CUSTOMER_INTERVIEWS', 'CUSTOMER_SURVEY'],
    'M2V2-09': ['CONCEPT_INTEREST', 'PRICE_ACCEPTABILITY'],
    'M2V2-10': 'CONCEPT_INTEREST',
    'M2V2-11': 'VALIDATE_CHOICE',
    'M2V2-12': {'review_status': 'CONFIRMED', 'title': 'Quiet study cafe'},
    'M2V2-13': {'categories': ['COFFEE', 'BAKED_GOODS'],
                'products': [{'name': 'Filter coffee', 'category': 'COFFEE'}]},
    'M2V2-14': {'decision': 'PRICED', 'product_ref': 'Filter coffee',
                'size_quantity': 'Regular 12oz', 'amount_myr': 12.5},
    'M2V2-15': ['DINE_IN'],
    'M2V2-16': {'features': ['QUIET_WORK_SPACE', 'SPECIALTY_EQUIPMENT']},
    'M2V2-17': {'segments': [{'group': 'STUDENTS', 'description': 'near campus'}]},
    'M2V2-18': {'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
                'hypothesis_text': 'Students want a quiet place to study.'},
    'M2V2-19': {'stage': 'PLANNING'},
}


def revision(overrides=None, drop=()):
    values = dict(HEALTHY)
    values.update(overrides or {})
    for key in drop:
        values.pop(key, None)
    decls = []
    for key in sorted(values):
        decls.append({
            'item_key': key,
            'answer_revision_id': f'rev-{key}',
            'item_version_id': f'iv-{key}',
            'answer_state': 'ANSWERED',
            'value': values[key],
        })
    return decls


def packet(decls):
    return {
        'assessment_id': '00000000-0000-0000-0000-000000000000',
        'assessment_revision': 1,
        'source_fingerprint': 'f' * 64,
        'instrument_version': 'M2V2-20261122-1',
        'schema_version': 'M2V2-PROJECTION-1',
        'declarations': decls,
    }


SCENARIOS = [
    ('S0 healthy revision', {}, ()),
    ('S1 area undecided', {'M2V2-01': 'UNDECIDED'}, ()),
    ('S2 format undecided', {'M2V2-02': 'UNDECIDED'}, ()),
    ('S3 categories undecided', {'M2V2-03': ['UNDECIDED']}, ()),
    ('S4 price not decided', {'M2V2-14': {'decision': 'PRICE_NOT_DECIDED'}}, ()),
    ('S5 features OTHER only', {'M2V2-16': {'features': ['OTHER']}}, ()),
    ('S6 hypothesis not established',
     {'M2V2-18': {'hypothesis_status': 'NOT_ESTABLISHED'}}, ()),
    ('S7 no specific problem',
     {'M2V2-18': {'hypothesis_status': 'NO_SPECIFIC_PROBLEM'}}, ()),
    ('S8 observation-only evidence',
     {'M2V2-08': ['PERSONAL_OBSERVATION', 'INFORMAL_FEEDBACK']}, ()),
    ('S9 no evidence at all', {'M2V2-08': ['NONE']}, ()),
    ('S10 delivery format + in-venue feature',
     {'M2V2-02': 'DELIVERY', 'M2V2-15': ['DELIVERY']}, ()),
    ('S11 research intention NONE', {'M2V2-09': ['NONE']}, ()),
    ('S12 everything undecided',
     {'M2V2-01': 'UNDECIDED', 'M2V2-02': 'UNDECIDED',
      'M2V2-03': ['UNDECIDED'], 'M2V2-04': ['UNDECIDED']}, ()),
    ('S13 segment names a group code not in the target list',
     {'M2V2-04': ['STUDENTS'],
      'M2V2-17': {'segments': [{'group': 'VISITORS'}]}}, ()),
    # M2V2-17's ``group`` is TEXT, so this is free text that happens to mean the
    # same thing as a code. It must not be reported as a contradiction.
    ('S14 segment free text that is not a group code',
     {'M2V2-04': ['STUDENTS'],
      'M2V2-17': {'segments': [{'group': 'students'}]}}, ()),
    # Delivery-only established from M2V2-15 alone, with M2V2-02 unanswered.
    # PI-02 must still cite two declarations or the contract refuses it.
    ('S15 in-venue occasion, delivery-only, format unanswered',
     {'M2V2-15': ['DELIVERY'], 'M2V2-07': 'STUDY_WORK'}, ('M2V2-02',)),
    ('S16 composite categories outside the selected range',
     {'M2V2-13': {'categories': ['DESSERTS'],
                  'products': [{'name': 'Tiramisu', 'category': 'DESSERTS'}]}}, ()),
    ('S17 several groups, no primary named',
     {'M2V2-04': ['STUDENTS', 'OFFICE_WORKERS'], 'M2V2-05': 'UNDECIDED'}, ()),
]


def main():
    lines = []
    say = lines.append

    say(f'RULE_VERSION={rules.RULE_VERSION}')
    say(f'STATUS={rules.STATUS} ADOPTED={rules.ADOPTED}')
    say(f'catalogue size={len(rules.RULE_CATALOGUE)}')
    by_kind = {}
    by_disp = {}
    for r in rules.RULE_CATALOGUE:
        by_kind[r['kind']] = by_kind.get(r['kind'], 0) + 1
        by_disp[r['disposition']] = by_disp.get(r['disposition'], 0) + 1
    say(f'by category={json.dumps(by_kind, sort_keys=True)}')
    say(f'by disposition={json.dumps(by_disp, sort_keys=True)}')
    say(f'duplicate rule ids={len(rules.RULE_CATALOGUE) - len(rules.RULE_BY_ID)}')
    say('')

    total_ok = total_bad = 0
    for name, overrides, drop in SCENARIOS:
        say('=' * 70)
        say(name)
        try:
            decls = revision(overrides, drop)
            findings, omitted = rules.evaluate_findings(decls)
            stripped = []
            for f in findings:
                g = dict(f)
                g.pop('_construct', None)
                stripped.append(g)
            say(f'  emitted={len(stripped)} omitted_by_limit={omitted}')
            for f in stripped:
                say(f"   - {f['rule_id']:16} {f['kind']:24} {f['disposition']:28} "
                    f"refs={[r['item_key'] for r in f['source_refs']]}")
            # The same contract the model path uses. A deterministic finding that
            # cannot survive it is a defect in the catalogue, not in the check.
            try:
                out = validate_candidates(
                    {'issues': stripped,
                     'overall_note': 'harness'},
                    packet(decls),
                    {f['rule_id'] for f in stripped},
                    policy=POLICY_EXPANDED_A)
                say(f'  validate_candidates: ACCEPTED ({len(out.issues)} findings)')
                total_ok += 1
            except Exception as exc:                      # noqa: BLE001
                say(f'  validate_candidates: REJECTED -> {type(exc).__name__}: {exc}')
                total_bad += 1
        except Exception:                                  # noqa: BLE001
            say('  EXCEPTION')
            say(traceback.format_exc())
            total_bad += 1

    say('=' * 70)
    say(f'scenarios accepted={total_ok} rejected/errored={total_bad}')
    (ROOT / 'var/bdj_a/test_rules.out').write_text('\n'.join(lines), encoding='utf-8')
    print('\n'.join(lines))


if __name__ == '__main__':
    main()
