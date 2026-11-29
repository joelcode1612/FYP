"""CP-BDJ-A-TEST-01: individual positive/negative coverage for all 31 rules.

Every case here is evaluated by the REAL deterministic engine:

    BDJEngine(rules, model_runner=None).review(packet, recheck_current=...,
                                              policy=POLICY_EXPANDED_A)

with ``rules`` taken from the real adoption binding
(``resolve_deterministic_ruleset('M2V2-20261122-1')``), not from a direct
import.  The packet is a valid ``project1-m2v2-projection/1-candidate`` packet:
every one of the instrument's 19 item keys is present, every ANSWERED row
carries an ``answer_revision`` and an ``answer_revision_id``, and the
``source_fingerprint`` is recomputed over the packet minus that key.

Isolation strategy
------------------
``verify_m2v2_projection`` requires all 19 item keys, so isolation is done by
*answer state*, not by omission: the base packet answers nothing, and each case
answers only the declarations its rule reads.  A rule that cannot fire without a
second rule also firing is reported as an observed interaction, not a failure --
the coupling is a property of the catalogue, and the positive case is still
proved by the target rule firing with its declared kind and message.

Output: a machine-readable row per rule on stdout, plus
``coverage_all_31_rules.json`` next to this file.  Read-only with respect to
``backend/src`` and to every database.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve()
BACKEND = HERE.parents[2]
sys.path.insert(0, str(BACKEND / 'src'))

# Name the disposable clone before any project module resolves settings, so an
# accidental connect cannot reach a protected database (the rehearsal precedent
# does the same).  Nothing in this harness opens a connection.
_env = (BACKEND / '.env').read_text(encoding='utf-8', errors='replace')
_url = re.search(r'^DATABASE_URL=(.*)$', _env, re.M).group(1).strip()
_password = re.match(r'^[^:]+://[^:]+:([^@]+)@', _url).group(1)
os.environ['DATABASE_URL'] = (
    f'postgresql+psycopg2://postgres:{_password}@127.0.0.1:5433/project1_workflow_tests')

# The deterministic adoption pins are recorded in the deployment env, not in
# ``backend/.env`` (which carries no rules pins at all). Read them from that
# artefact rather than hard-coding them, so the binding proved here is the one
# the owner adopted; the resolver recomputes the hash from the module file and
# refuses a mismatch, so this cannot smuggle a different artefact in.
_DEPLOY_ENV = BACKEND / 'var/e2e/pg18/app_pg18.env'
for _line in _DEPLOY_ENV.read_text(encoding='utf-8', errors='replace').splitlines():
    _m = re.match(r'^(PROJECT1_RULES_M2V2_A_(?:VERSION|SHA256|ADOPTION_RECEIPT))=(.*)$',
                  _line.strip())
    if _m:
        os.environ[_m.group(1)] = _m.group(2).strip()

from sitewise.project1.bdj import BDJEngine                       # noqa: E402
from sitewise.project1.contracts import POLICY_EXPANDED_A, digest  # noqa: E402
from sitewise.project1.m2v2_projection import NOT_ANSWERED         # noqa: E402
from sitewise.project1.ruleset_resolver import (                    # noqa: E402
    resolve_deterministic_ruleset,
)

INSTRUMENT = 'M2V2-20261122-1'
SCHEMA = 'project1-m2v2-projection/1-candidate'
EXPECTED_SHA = '9b570cd571b162fe469ea7b43d9e57902eee0d81febe840eab48586078e4725b'
DEF = json.loads((BACKEND / 'src/sitewise/instruments/m2v2_20261122/definition.json')
                 .read_text('utf-8'))
ITEM_KEYS = [i['item_key'] for i in DEF['items']]

#: Full healthy revision (from the rehearsal precedent): the clean control.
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

PRICED = {'decision': 'PRICED', 'product_ref': 'Filter coffee',
          'size_quantity': 'Regular 12oz', 'amount_myr': 12.5}
HYP = {'hypothesis_status': 'HYPOTHESIS_IDENTIFIED',
       'hypothesis_text': 'Students want a quiet place to study.'}
SEG_STUDENTS = {'segments': [{'group': 'STUDENTS', 'description': 'near campus'}]}


def packet_from(values: dict) -> dict:
    """A projection packet answering exactly ``values``; everything else absent."""
    rows = []
    for key in sorted(ITEM_KEYS):
        if key in values:
            rows.append({
                'item_key': key,
                'answer_revision_id': f'rev-{key}',
                'answer_revision': 1,
                'item_version_id': f'iv-{key}',
                'answer_state': 'ANSWERED',
                'value': values[key],
            })
        else:
            rows.append({
                'item_key': key,
                'answer_revision_id': None,
                'answer_revision': None,
                'item_version_id': f'iv-{key}',
                'answer_state': NOT_ANSWERED,
                'value': None,
            })
    pkt = {
        'assessment_id': '00000000-0000-0000-0000-000000000000',
        'assessment_revision': 1,
        'instrument_version': INSTRUMENT,
        'schema_version': SCHEMA,
        'declarations': rows,
    }
    pkt['source_fingerprint'] = digest(pkt)
    return pkt


def run_engine(rules, values: dict) -> dict:
    pkt = packet_from(values)
    verdict = BDJEngine(rules, model_runner=None).review(
        pkt, recheck_current=lambda: pkt['source_fingerprint'],
        policy=POLICY_EXPANDED_A)
    return {
        'outcome': verdict['outcome'],
        'findings': verdict['findings'],
        'rule_ids': [f.get('rule_id') for f in verdict['findings']],
    }


# ---------------------------------------------------------------------------
# Cases.  Each entry: (rule_id, positive declarations, negative declarations,
# isolation note).  Positive/negative values are the catalogue's own declared
# cases unless a note says otherwise; extra declarations only suppress a
# co-firing rule and are listed in the note.
# ---------------------------------------------------------------------------
CASES = [
    ('M2V2-A2-IG-01',
     {'M2V2-01': 'UNDECIDED'}, {'M2V2-01': 'SELANGOR'}, ''),
    ('M2V2-A2-IG-02',
     {'M2V2-02': 'UNDECIDED'}, {'M2V2-02': 'HYBRID'}, ''),
    ('M2V2-A2-IG-03',
     {'M2V2-03': ['UNDECIDED']}, {'M2V2-03': ['COFFEE', 'BAKED_GOODS']}, ''),
    ('M2V2-A2-IG-04',
     {'M2V2-04': ['UNDECIDED']}, {'M2V2-04': ['OFFICE_WORKERS', 'VISITORS']}, ''),
    ('M2V2-A2-IG-05',
     {'M2V2-06': 'UNDECIDED'}, {'M2V2-06': 'QUALITY'}, ''),
    ('M2V2-A2-IG-06',
     {'M2V2-02': 'DINE_IN', 'M2V2-07': 'UNDECIDED'},
     {'M2V2-02': 'DELIVERY', 'M2V2-07': 'UNDECIDED'},
     'negative: undecided occasion on a delivery-only concept, per catalogue'),
    ('M2V2-A2-IG-07',
     {'M2V2-08': ['UNKNOWN']}, {'M2V2-08': ['NONE']},
     'negative co-fires IE-01 (a stated absence is not an unknown inventory)'),
    ('M2V2-A2-IG-08',
     {'M2V2-11': 'UNDECIDED'}, {'M2V2-11': 'VALIDATE_CHOICE'}, ''),
    ('M2V2-A2-IG-09',
     {'M2V2-11': 'UNSURE'}, {'M2V2-11': 'EXPLORE'}, ''),
    ('M2V2-A2-IG-10',
     {'M2V2-15': ['NOT_DECIDED']}, {'M2V2-15': ['DINE_IN', 'TAKEAWAY']}, ''),
    ('M2V2-A2-IG-11',
     {'M2V2-19': {'stage': 'UNSURE'}}, {'M2V2-19': {'stage': 'PLANNING'}}, ''),
    ('M2V2-A2-IG-12',
     {'M2V2-14': {'decision': 'PRICE_NOT_DECIDED'}},
     {'M2V2-14': PRICED, 'M2V2-08': ['CUSTOMER_SURVEY']},
     'negative adds measured evidence so UH-02 is not co-fired'),
    ('M2V2-A2-PI-01',
     {'M2V2-02': 'DINE_IN', 'M2V2-15': ['TAKEAWAY']},
     {'M2V2-02': 'DINE_IN', 'M2V2-15': ['DINE_IN', 'TAKEAWAY']}, ''),
    ('M2V2-A2-PI-02',
     {'M2V2-02': 'DELIVERY', 'M2V2-07': 'STUDY_WORK'},
     {'M2V2-02': 'DELIVERY', 'M2V2-07': 'QUICK_PURCHASE'}, ''),
    ('M2V2-A2-PI-03',
     {'M2V2-02': 'DELIVERY', 'M2V2-15': ['DELIVERY'],
      'M2V2-16': {'features': ['QUIET_WORK_SPACE']}},
     {'M2V2-02': 'DELIVERY', 'M2V2-15': ['DELIVERY'],
      'M2V2-16': {'features': ['RETAIL_BEANS']}},
     'M2V2-15 must be answered: the rule requires a decided offered-format set'),
    ('M2V2-A2-PI-04',
     {'M2V2-04': ['STUDENTS'], 'M2V2-05': 'OFFICE_WORKERS'},
     {'M2V2-04': ['STUDENTS', 'OFFICE_WORKERS'], 'M2V2-05': 'OFFICE_WORKERS'}, ''),
    ('M2V2-A2-PI-05',
     {'M2V2-03': ['COFFEE'],
      'M2V2-13': {'categories': ['COFFEE', 'DESSERTS'],
                  'products': [{'name': 'Tiramisu', 'category': 'DESSERTS'}]}},
     {'M2V2-03': ['COFFEE', 'DESSERTS'],
      'M2V2-13': {'categories': ['COFFEE'],
                  'products': [{'name': 'Filter coffee', 'category': 'COFFEE'}]}}, ''),
    ('M2V2-A2-PI-06',
     {'M2V2-04': ['STUDENTS'], 'M2V2-08': ['CUSTOMER_SURVEY'],
      'M2V2-17': {'segments': [{'group': 'RESIDENTS', 'description': 'nearby'}]}},
     {'M2V2-04': ['STUDENTS', 'RESIDENTS'], 'M2V2-08': ['CUSTOMER_SURVEY'],
      'M2V2-17': {'segments': [{'group': 'STUDENTS', 'description': 'nearby'}]}},
     'positive adds measured evidence to suppress UH-03; negative then co-fires '
     'AM-01 (two servable groups, no primary)'),
    ('M2V2-A2-AM-01',
     {'M2V2-04': ['STUDENTS', 'VISITORS']},
     {'M2V2-04': ['STUDENTS']},
     'positive leaves M2V2-05 unanswered, which is the rule\'s own condition'),
    ('M2V2-A2-AM-02',
     {'M2V2-06': 'OTHER_UNLISTED'}, {'M2V2-06': 'AMBIENCE'}, ''),
    ('M2V2-A2-AM-03',
     {'M2V2-03': ['COFFEE', 'OTHER_UNLISTED']},
     {'M2V2-03': ['COFFEE', 'DESSERTS']}, ''),
    ('M2V2-A2-AM-04',
     {'M2V2-04': ['OFFICE_WORKERS', 'OTHER_UNLISTED']},
     {'M2V2-04': ['OFFICE_WORKERS', 'VISITORS']},
     'positive inevitably co-fires AM-07: an unlisted group with no segment '
     'definition is exactly what AM-07 reads. Naming a segment for the group '
     'suppresses AM-07 but then PI-06 fires instead (OTHER_UNLISTED is a target '
     'code but not a servable group), so no packet isolates AM-04 alone.'),
    ('M2V2-A2-AM-05',
     {'M2V2-16': {'features': ['OTHER'], 'other_feature_text': ''}},
     {'M2V2-16': {'features': ['OTHER'], 'other_feature_text': 'board games'}},
     'reachable at the packet contract; the composite answer-time contract '
     'would refuse the positive state through the API'),
    ('M2V2-A2-AM-06',
     {'M2V2-07': 'OTHER_UNLISTED'}, {'M2V2-07': 'SOCIAL'}, ''),
    ('M2V2-A2-AM-07',
     {'M2V2-04': ['OTHER_UNLISTED'], 'M2V2-17': {'segments': []}},
     {'M2V2-04': ['STUDENTS'], 'M2V2-08': ['CUSTOMER_SURVEY'],
      'M2V2-17': SEG_STUDENTS},
     'positive inevitably co-fires AM-04 (the same unlisted group declaration)'),
    ('M2V2-A2-UH-01',
     {'M2V2-18': HYP},
     {'M2V2-18': HYP, 'M2V2-08': ['CUSTOMER_SURVEY']},
     'positive leaves M2V2-08 unanswered (no measured source), which isolates '
     'UH-01; the catalogue\'s own positive with [INFORMAL_FEEDBACK] co-fires IE-02'),
    ('M2V2-A2-UH-02',
     {'M2V2-14': PRICED},
     {'M2V2-14': PRICED, 'M2V2-08': ['CUSTOMER_INTERVIEWS']},
     'positive leaves M2V2-08 unanswered to isolate; with '
     '[PERSONAL_OBSERVATION] the catalogue positive co-fires IE-02'),
    ('M2V2-A2-UH-03',
     {'M2V2-04': ['STUDENTS'], 'M2V2-17': SEG_STUDENTS},
     {'M2V2-04': ['STUDENTS'], 'M2V2-08': ['CUSTOMER_INTERVIEWS'],
      'M2V2-17': SEG_STUDENTS},
     'positive leaves M2V2-08 unanswered to isolate; with [NONE] the catalogue '
     'positive co-fires IE-01'),
    ('M2V2-A2-IE-01',
     {'M2V2-08': ['NONE']}, {'M2V2-08': ['INFORMAL_FEEDBACK']},
     'negative emits zero findings: no customer-facing claim is made'),
    ('M2V2-A2-IE-02',
     {'M2V2-08': ['PERSONAL_OBSERVATION'], 'M2V2-14': PRICED},
     {'M2V2-08': ['PERSONAL_OBSERVATION']},
     'positive inevitably co-fires UH-02: every customer-facing claim the rule '
     'accepts (priced offer, hypothesis, segments) also triggers its UH rule '
     'when no measured source exists, so IE-02 cannot fire alone'),
    ('M2V2-A2-IE-03',
     {'M2V2-08': ['PUBLISHED_RESEARCH']}, {'M2V2-08': ['CUSTOMER_SURVEY']}, ''),
]


def main() -> int:
    binding = resolve_deterministic_ruleset(INSTRUMENT)
    rules = binding.module
    catalogue = list(getattr(rules, 'RULE_CATALOGUE'))
    sha = hashlib.sha256(
        Path(rules.__file__).read_bytes().replace(b'\r\n', b'\n')).hexdigest()

    header = {
        'checkpoint': 'CP-BDJ-A-TEST-01',
        'instrument': INSTRUMENT,
        'rule_version': getattr(rules, 'RULE_VERSION', None),
        'binding_version': binding.version,
        'binding_sha256': binding.sha256,
        'module_sha256': sha,
        'expected_sha256': EXPECTED_SHA,
        'sha_matches_expected': sha == EXPECTED_SHA == binding.sha256,
        'catalogue_count': len(catalogue),
        'catalogue_unique_ids': len(getattr(rules, 'RULE_BY_ID')),
    }
    print('HEADER ' + json.dumps(header, sort_keys=True))

    # Clean control: the full healthy revision must emit nothing.
    control = run_engine(rules, HEALTHY)
    control_ok = control['outcome'] == 'reviewed' and not control['findings']
    print('CONTROL ' + json.dumps({
        'case': 'healthy_full_revision', 'outcome': control['outcome'],
        'findings': control['rule_ids'], 'zero_findings': control_ok}))

    rows = []
    for rule_id, pos, neg, note in CASES:
        rule = rules.RULE_BY_ID[rule_id]
        expected_kind = rule['kind']

        p = run_engine(rules, pos)
        p_hit = next((f for f in p['findings'] if f['rule_id'] == rule_id), None)
        p_extra = [r for r in p['rule_ids'] if r != rule_id]
        p_ok = (p['outcome'] == 'reviewed' and p_hit is not None
                and p_hit.get('kind') == expected_kind
                and rule_id in (p_hit.get('justification') or '')
                and bool(p_hit.get('disposition')))

        n = run_engine(rules, neg)
        n_hit = rule_id in n['rule_ids']
        n_ok = n['outcome'] == 'reviewed' and not n_hit

        rows.append({
            'rule_id': rule_id,
            'kind': expected_kind,
            'disposition': rule['disposition'],
            'condition': rule['condition'],
            'reads': list(rule['reads']),
            'instrument_citation': rule['instrument_citation'],
            'positive_input': pos,
            'positive_outcome': p['outcome'],
            'positive_rule_ids': p['rule_ids'],
            'positive_expected_message_ok': p_ok,
            'positive_severity': (p_hit or {}).get('kind'),
            'positive_observed_condition': (p_hit or {}).get('observed_condition'),
            'positive_justification': (p_hit or {}).get('justification'),
            'positive_cofired': p_extra,
            'negative_input': neg,
            'negative_outcome': n['outcome'],
            'negative_rule_ids': n['rule_ids'],
            'negative_absent': not n_hit,
            'negative_cofired': n['rule_ids'],
            'isolated': not p_extra,
            'note': note,
            'verdict': 'PASS' if (p_ok and n_ok) else 'FAIL',
        })

    for row in rows:
        print('ROW ' + json.dumps(row, sort_keys=True, default=str))

    passed = sum(1 for r in rows if r['verdict'] == 'PASS')
    failed = [r['rule_id'] for r in rows if r['verdict'] != 'PASS']
    coupled = [r['rule_id'] for r in rows if r['positive_cofired']]
    summary = {
        'rules_total': len(catalogue),
        'cases': len(rows),
        'pass': passed,
        'fail': len(failed),
        'failed_rule_ids': failed,
        'positive_cases_with_cofire': coupled,
        'clean_control_zero_findings': control_ok,
        'catalogue_count_is_31': len(catalogue) == 31,
        'sha_matches_expected': header['sha_matches_expected'],
    }
    print('SUMMARY ' + json.dumps(summary, sort_keys=True))

    out = HERE.parent / 'coverage_all_31_rules.json'
    out.write_text(json.dumps({'header': header, 'control': {
        'outcome': control['outcome'], 'rule_ids': control['rule_ids'],
        'zero_findings': control_ok}, 'rows': rows, 'summary': summary},
        indent=2, sort_keys=True, default=str), encoding='utf-8')
    return 0 if (passed == len(rows) and control_ok and len(catalogue) == 31) else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        traceback.print_exc()
        sys.exit(2)
