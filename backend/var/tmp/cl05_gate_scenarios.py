"""Pure evaluation of the CL-05 gate against the published release.

Read-only: one SELECT of the release's manifest_json/policy_json, then
``cq_runtime.route()`` is called in memory with synthetic ``latest``/``exposures``
rows. No INSERT, no provider call, no ledger movement.

Answers one question: does rule dae44719 (Q04_ANSWER EQ SUBSTANTIVE_NONZERO ->
ADMIT a5a5a5a5-...-51) actually control the additional slot in the published
release, across the four upstream-answer shapes?
"""
import json
import sys

sys.path.insert(0, 'src')

import psycopg2
import psycopg2.extras

from sitewise.customer_contracts.reference import a2_router_lib
from sitewise.domain.cq_runtime import route
from sitewise.domain.customer_questionnaire import digest

AQ5 = 'a5a5a5a5-0000-4000-8000-000000000051'
RELEASE = '41acf346'


class Ref:
    @staticmethod
    def gate(token, facts, policy):
        return a2_router_lib.gate(token, facts, policy)


conn = psycopg2.connect(host='127.0.0.1', port=5544,
                        dbname='project1_pg18_migrated_tests', user='postgres')
conn.autocommit = True
cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
cur.execute("select manifest_json, policy_json from public.cq_manifest_releases "
            "where id::text like %s", (RELEASE + '%',))
row = cur.fetchone()
manifest, policy = row['manifest_json'], row['policy_json']

exposures = {k: digest(v) for k, v in (manifest.get('stimuli') or {}).items()}
by_id = {q['id']: q for q in manifest['questions']}
Q01_EVENT = 'aaaaaaaa-0000-4000-8000-000000000001'
Q04_EVENT = 'bbbbbbbb-0000-4000-8000-000000000002'


def ctx_for(qid, event_of):
    item = by_id[qid]
    deps = {d: event_of.get(d) for d in item['dependencies']}
    return digest({'manifest': manifest['version'],
                   'policy': manifest['policy_version'],
                   'dependencies': deps,
                   'exposures': {k: exposures.get(k)
                                 for k in item['stimulus_dependencies']}})


def run(label, q04):
    """q04: None (missing) or (state, value)."""
    event_of = {'Q01': Q01_EVENT}
    latest = {
        'Q01': {'id': Q01_EVENT, 'state': 'ANSWERED_SUBSTANTIVE',
                'value_json': 'LIVE', 'context_digest': ctx_for('Q01', event_of)},
    }
    if q04 is not None:
        event_of['Q04'] = Q04_EVENT
        latest['Q04'] = {'id': Q04_EVENT, 'state': q04[0],
                         'value_json': q04[1],
                         'context_digest': ctx_for('Q04', event_of)}
    decisions, _effective = route(manifest, policy, latest, exposures, Ref)
    aq5 = next(d for d in decisions if d['slot_id'] == AQ5)
    q04d = next(d for d in decisions if d['slot_id'] == 'Q04')
    print(f"\n{label}")
    print(f"  Q04 recorded state : {q04[0] if q04 else '(none)'}"
          f"{'' if q04 is None else ' value=' + str(q04[1])}")
    print(f"  fact Q04_ANSWER    : {aq5['facts']['Q04_ANSWER']!r}")
    print(f"  AQ5 verdict        : {aq5['verdict']}  reason={aq5['reason']!r}")
    print(f"  AQ5 gate           : {aq5['gate']}")
    print(f"  AQ5 state          : {aq5['state']}")
    print(f"  (Q04 own verdict   : {q04d['verdict']})")
    return aq5['verdict']


print(f"release {RELEASE}: {len(manifest['questions'])} questions, "
      f"authorized={len(manifest['authorized_question_ids'])}")
print(f"AQ5 gate_token: {by_id[AQ5].get('gate_token')}")
print("predicate:",
      json.dumps(policy['gate']['token_predicates'][by_id[AQ5]['gate_token']]))

results = {
    '1 substantive nonzero': run('1. Q04 = substantive non-zero (EIGHT_PLUS)',
                                 ('ANSWERED_SUBSTANTIVE', 'EIGHT_PLUS')),
    '2 zero': run('2. Q04 = ZERO', ('ANSWERED_SUBSTANTIVE', 'ZERO')),
    '3 missing': run('3. Q04 missing (no answer recorded)', None),
    '4 refused': run('4. Q04 refused', ('REFUSED', None)),
}

print("\n=== summary ===")
for k, v in results.items():
    print(f"  {k:<24} -> {v}")
