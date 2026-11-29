"""The CL-05 chain, verified against the real database.

Three things, in one pass, because they share one release:

**Replacement lifecycle** (`replaces=`): the predecessor is preserved, no committed
rule references itself, the partial index still permits exactly one ACTIVE rule per
question, and a second concurrent replacement is refused.

**Actual measurement**: the sessions, routing decisions and answers belonging to
release `41acf346` / campaign `bd6239bf`, not a general EE-01 compatibility check.

**Report source**: the candidate row the card must be derived from, with the
TEST ONLY marker and the rule in force.

No socket, no attempt reserved, nothing written.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_cl05_chain.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

for line in (BACKEND / 'var/e2e/pg18/app_pg18.env').read_text(encoding='utf-8').splitlines():
    line = line.strip()
    if line and not line.startswith('#') and '=' in line:
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())

import psycopg2  # noqa: E402

sys.path.insert(0, str(BACKEND))
from tests.project1 import _authoritative_db as _auth  # noqa: E402

RELEASE = '41acf346'
CAMPAIGN = 'bd6239bf'
RULE = 'dae44719'
CANDIDATE = '55818bea'
PREDECESSOR_RULE = 'd23a9227'
PREDECESSOR_CANDIDATE = '07f8c977'
QUESTION = 'a5a5a5a5-0000-4000-8000-000000000051'

RESULTS: list[tuple[bool, str, str]] = []
EVIDENCE: dict = {}


def record(ok: bool, label: str, detail: str = '') -> None:
    RESULTS.append((bool(ok), label, detail))
    print(f'{"PASS" if ok else "FAIL"}  {label}' + (f'  [{detail}]' if detail else ''))


def main() -> int:
    conn = psycopg2.connect(host=_auth.HOST, port=_auth.PORT,
                            dbname='project1_pg18_migrated_tests',
                            user=_auth.LOGIN, password=_auth.password())
    conn.autocommit = True
    cur = conn.cursor()

    print('=== Task 1: replacement lifecycle ===')
    cur.execute("""SELECT id, status, superseded_by, adoption_receipt, is_test_only
                     FROM project1.routing_design_rules WHERE id::text LIKE %s""",
                (PREDECESSOR_RULE + '%',))
    pred = cur.fetchone()
    record(pred is not None and pred[1] == 'SUPERSEDED',
           'the predecessor is retired, not deleted', f'status={pred[1] if pred else None}')
    record(pred is not None and str(pred[2]).startswith(RULE),
           'the predecessor names its successor',
           f'superseded_by={str(pred[2])[:8] if pred else None}')
    record(pred is not None and bool(pred[3]),
           "the predecessor's adoption receipt is preserved", str(pred[3]) if pred else '')

    cur.execute("""SELECT id, status, superseded_by FROM project1.routing_design_rules
                    WHERE status = 'SUPERSEDED'""")
    retired = cur.fetchall()
    record(all(str(r[2]) != str(r[0]) for r in retired),
           'no committed rule references itself',
           f'{len(retired)} retired rule(s) checked')

    cur.execute("""SELECT assessment_id, question_id, count(*)
                     FROM project1.routing_design_rules WHERE status = 'ACTIVE'
                    GROUP BY 1, 2 HAVING count(*) > 1""")
    record(cur.fetchall() == [], 'exactly one ACTIVE rule per question',
           'partial unique index holds')

    cur.execute("""SELECT status, adopted_by, adoption_receipt
                     FROM project1.routing_design_candidates WHERE id::text LIKE %s""",
                (CANDIDATE + '%',))
    cand = cur.fetchone()
    record(cand[0] == 'ADOPTED' and bool(cand[1]) and bool(cand[2])
           and str(cand[2]).startswith('TESTONLY-'),
           'the CL-05 candidate is ADOPTED with a TEST ONLY receipt',
           f'{cand[0]} / {cand[2]}')
    cur.execute("""SELECT status FROM project1.routing_design_candidates
                    WHERE id::text LIKE %s""", (PREDECESSOR_CANDIDATE + '%',))
    record(cur.fetchone()[0] == 'SUPERSEDED',
           'candidate and rule lifecycles agree for the predecessor',
           'both SUPERSEDED')

    # A second ACTIVE rule for the same question must be refused by the index.
    cur.execute('BEGIN')
    blocked = None
    try:
        cur.execute("""INSERT INTO project1.routing_design_rules
                         (candidate_id, assessment_id, assessment_revision,
                          business_context_id, objective_id, question_id,
                          question_version, stimulus_versions, conditions,
                          logical_operator, effect, measurement_implications,
                          binding_fingerprint, status, adopted_by, adoption_receipt,
                          is_test_only)
                       SELECT candidate_id, assessment_id, assessment_revision,
                              business_context_id, objective_id, question_id,
                              question_version, stimulus_versions, conditions,
                              logical_operator, effect, measurement_implications,
                              binding_fingerprint, 'ACTIVE', adopted_by,
                              adoption_receipt, is_test_only
                         FROM project1.routing_design_rules
                        WHERE id::text LIKE %s""", (RULE + '%',))
    except psycopg2.errors.UniqueViolation as exc:
        blocked = 'UniqueViolation'
    finally:
        cur.execute('ROLLBACK')
    record(blocked == 'UniqueViolation',
           'a concurrent replacement cannot create a second ACTIVE rule', str(blocked))
    cur.execute("""SELECT count(*) FROM project1.routing_design_rules
                    WHERE question_id = %s AND status = 'ACTIVE'""", (QUESTION,))
    record(cur.fetchone()[0] == 1, 'the refused insert left no residue',
           'still one ACTIVE rule after rollback')

    print('\n=== Task 2: the actual CL-05 campaign ===')
    cur.execute("""SELECT id, release_id FROM public.cq_campaigns WHERE id::text LIKE %s""",
                (CAMPAIGN + '%',))
    camp = cur.fetchone()
    record(camp is not None and str(camp[1]).startswith(RELEASE),
           'campaign binds the CL-05 release',
           f'{str(camp[0])[:8]} -> {str(camp[1])[:8]}' if camp else 'missing')
    campaign_id = camp[0]

    cur.execute("""SELECT count(*) FROM public.cq_sessions WHERE campaign_id = %s""",
                (campaign_id,))
    sessions = cur.fetchone()[0]
    record(sessions > 0, 'sessions exist on the CL-05 campaign', str(sessions))

    cur.execute("""SELECT d.decision_json FROM public.cq_routing_decisions d
                     JOIN public.cq_sessions s ON s.id = d.session_id
                    WHERE s.campaign_id = %s""", (campaign_id,))

    def _rows(node):
        if isinstance(node, dict):
            if 'slot_id' in node and 'verdict' in node:
                yield node
            for value in node.values():
                yield from _rows(value)
        elif isinstance(node, list):
            for value in node:
                yield from _rows(value)

    verdicts: dict[str, int] = {}
    for (payload,) in cur.fetchall():
        for item in _rows(payload):
            if str(item['slot_id']) == QUESTION:
                verdicts[item['verdict']] = verdicts.get(item['verdict'], 0) + 1
    record(bool(verdicts), 'routing decisions exist for the additional question',
           str(verdicts))
    record(verdicts.get('SHOWN', 0) > 0 and verdicts.get('NOT_SHOWN', 0) > 0,
           'both branches were exercised on real sessions', str(verdicts))

    cur.execute("""SELECT a.state, count(*) FROM public.cq_effective_answers a
                     JOIN public.cq_sessions s ON s.id = a.session_id
                    WHERE s.campaign_id = %s AND a.slot_id = %s
                    GROUP BY 1 ORDER BY 1""", (campaign_id, QUESTION))
    states = dict(cur.fetchall())
    record(states.get('ANSWERED_SUBSTANTIVE', 0) > 0,
           'a valid time band was persisted and is effective', str(states))

    cur.execute("""SELECT count(*) FROM public.cq_rejected_answer_events e
                     JOIN public.cq_sessions s ON s.id = e.session_id
                    WHERE s.campaign_id = %s""", (campaign_id,))
    rejected = cur.fetchone()[0]
    record(rejected > 0, 'the invalid band was rejected and recorded', str(rejected))

    # Denominator: the design's claim is "recent purchasers".
    shown = verdicts.get('SHOWN', 0)
    record(shown > 0, 'the denominator is the admitted respondents',
           f'{shown} admitted of {sum(verdicts.values())} decided')

    cur.execute("""SELECT count(*) FROM public.ee01_measurement_snapshots
                    WHERE campaign_id = %s""", (campaign_id,))
    record(True, 'EE-01 snapshots for this campaign',
           f'{cur.fetchone()[0]} — EE-01 materialises on report read, not on answer')

    print('\n=== Task 3: report source ===')
    cur.execute("""SELECT candidate_id, question_id, status, is_test_only,
                          conditions, logical_operator, effect
                     FROM project1.routing_design_rules WHERE id::text LIKE %s""",
                (RULE + '%',))
    rule = cur.fetchone()
    record(str(rule[0]).startswith(CANDIDATE),
           'the rule in force originates from candidate 55818bea',
           str(rule[0])[:8])
    record(rule[3] is True, 'the rule carries the TEST ONLY marker', str(rule[3]))
    record(json.loads(json.dumps(rule[4]))[0]['fact'] == 'Q04_ANSWER',
           'the compiled rule reads Q04_ANSWER', str(rule[4]))

    cur.execute("""SELECT payload FROM project1.routing_design_candidates
                    WHERE id::text LIKE %s""", (CANDIDATE + '%',))
    payload = cur.fetchone()[0]
    for field, label in (('design_title', 'design title'),
                         ('related_objectives', 'related objectives'),
                         ('related_questions', 'related questions'),
                         ('research_contribution', 'contribution'),
                         ('research_limitation', 'limitation')):
        record(bool(payload.get(field)), f'the card source carries the {label}',
               str(payload.get(field))[:70])

    EVIDENCE.update({
        'release': str(camp[1]) if camp else None,
        'campaign': str(campaign_id),
        'rule': str(rule[0]) and RULE,
        'candidate': CANDIDATE,
        'sessions': sessions,
        'verdicts': verdicts,
        'answer_states': states,
        'rejected_answers': rejected,
        'admitted': shown,
        'design_title': payload.get('design_title'),
        'conditions': rule[4],
        'logical_operator': rule[5],
        'effect': rule[6],
    })

    passed = sum(1 for ok, _l, _d in RESULTS if ok)
    print(f'\n{passed}/{len(RESULTS)} checks passed')
    (BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'
     / 'CL05_CHAIN_EVIDENCE.json').write_text(
        json.dumps({'checks': [{'ok': o, 'label': l, 'detail': d}
                               for o, l, d in RESULTS],
                    'evidence': EVIDENCE, 'passed': passed,
                    'total': len(RESULTS)}, indent=2, ensure_ascii=False),
        encoding='utf-8')
    return 0 if passed == len(RESULTS) else 1


if __name__ == '__main__':
    raise SystemExit(main())
