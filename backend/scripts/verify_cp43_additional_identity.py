"""CP-ARD-43 — synthetic evidence classification and additional-question identity.

Four things were wrong and each is checked here rather than described:

1. A TEST ONLY rule routed ``Q05``, a governed fixed-core question, so the report
   showed two show conditions for one question and the additional one was never
   honoured by the runtime.
2. The rule's objective was ``TEST-OBJ-A4``, which is not in the fixed registry,
   and the card rendered it with an empty name — indistinguishable from a failed
   lookup.
3. R4-03 appeared with a title that reads like a real design, and nothing on the
   card said it was pretest evidence.
4. ``test_only: false`` conflated "not a fixture" with "real evidence".

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_cp43_additional_identity.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))

PROFILE = BACKEND / 'var' / 'e2e' / 'pg18' / 'app_pg18.env'
CUST03 = (BACKEND / 'src' / 'sitewise' / 'customer_contracts' / 'reference'
          / 'CUST_RECOVERY_20261027'
          / 'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json')
POPULATED_M2 = '8244699e-36d1-4274-abde-45a6f89c94bc'

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _load_profile() -> None:
    for line in PROFILE.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())


_load_profile()

from sitewise.project1 import adaptive_design_cards as cards  # noqa: E402
from sitewise.project1 import routing_design_store as store  # noqa: E402

# ---------------------------------------------------------------------------
# 1. The store's fixed-core list cannot drift from the contract
# ---------------------------------------------------------------------------
contract = json.loads(CUST03.read_text(encoding='utf-8'))
contract_ids = frozenset(i['id'] for i in contract['items'])
record('the store\'s fixed-core list equals the contract\'s item ids',
       store.GOVERNED_FIXED_CORE_QUESTION_IDS == contract_ids,
       f'{len(contract_ids)} ids, identical sets')

# ---------------------------------------------------------------------------
# 2. The store refuses an adoption onto a governed question
# ---------------------------------------------------------------------------
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

engine = create_engine(os.environ['DATABASE_URL'], future=True)
refused = None
try:
    with Session(engine) as session:
        # A candidate that is adoptable in every other respect. Rolled back, so
        # the probe leaves nothing behind.
        probe_id = str(uuid.uuid4())
        session.execute(text("""
            INSERT INTO project1.routing_design_candidates
                (id, call_id, configuration_id, candidate_id, contract_version,
                 prompt_version, prompt_fingerprint, context_digest, request_sha256,
                 source, answer_origin, assessment_id, assessment_revision,
                 business_context_id, objective_id, question_id, question_version,
                 decision, payload, conditions, logical_operator, routing_effects,
                 rule_fingerprint, semantic_state, status, reviewed_by,
                 reviewed_at, review_receipt)
            VALUES (CAST(:id AS uuid), 'CP43-PROBE', 'CP43', 'CP43-PROBE', '1.0',
                    'v1', :fp, 'ctx', 'req', 'TEST_ONLY_FIXTURE',
                    'TEST_ONLY_FIXTURE', CAST(:m2 AS uuid), 1, 'ctx-1', 'O1',
                    'AQ-PROBE', 'v1', 'PROPOSE', '{}'::jsonb, '[]'::jsonb, 'ALL',
                    '[]'::jsonb, :fp, 'VALID', 'UNDER_REVIEW', 'probe', now(),
                    'PROBE-REVIEW')
        """), {'id': probe_id, 'fp': 'a' * 64, 'm2': POPULATED_M2})
        binding = {
            'assessment_id': POPULATED_M2, 'assessment_revision': 1,
            'business_context_id': 'ctx-1', 'objective_id': 'O1',
            'question_id': 'Q05', 'question_version': 'v1',
        }
        try:
            store.adopt(session, probe_id, actor='probe',
                        receipt='TESTONLY-CP43-PROBE', binding=binding,
                        test_only=True)
        except store.WorkflowHeld as exc:
            refused = getattr(exc, 'code', None) or str(exc)
        finally:
            session.rollback()
finally:
    engine.dispose()
record('the store refuses an adoption naming a governed question',
       refused == store.FIXED_CORE_NOT_ROUTABLE,
       f'raised {refused}')

# ---------------------------------------------------------------------------
# 3. The database holds no ACTIVE rule on a governed question
# ---------------------------------------------------------------------------
import principal_counts  # noqa: E402

conn = principal_counts.connect('superuser')
try:
    cur = conn.cursor()
    cur.execute("""
        SELECT count(*) FROM project1.routing_design_rules
         WHERE status = 'ACTIVE' AND question_id = ANY(%s)
    """, (sorted(contract_ids),))
    active_fixed = cur.fetchone()[0]

    cur.execute("""
        SELECT question_id, status, superseded_by IS NOT NULL, adoption_receipt
          FROM project1.routing_design_rules
         WHERE question_id = 'Q05'
    """)
    retired = cur.fetchall()

    cur.execute("""
        SELECT question_id, status, adoption_receipt, question_version
          FROM project1.routing_design_rules WHERE status = 'ACTIVE'
    """)
    active_rules = cur.fetchall()

    cur.execute("""
        SELECT candidate_id, question_id, status, semantic_state
          FROM project1.routing_design_candidates
         WHERE candidate_id = 'TESTQ-A4-1-ROUTING'
    """)
    r4_03 = cur.fetchall()

    cur.execute("""
        SELECT count(*) FROM project1.routing_design_events
         WHERE receipt LIKE 'SUPERSEDE-%'
    """)
    supersede_events = cur.fetchone()[0]
finally:
    conn.close()

record('no ACTIVE rule routes a governed fixed-core question',
       active_fixed == 0, f'{active_fixed} found')
record('the retired Q05 rule still exists as history',
       len(retired) == 1 and retired[0][1] == 'SUPERSEDED',
       f'{retired}')
record('the retired rule points at its replacement',
       bool(retired) and retired[0][2] is True,
       'superseded_by is set, so the chain is followable')
record('the retired rule keeps its adoption receipt',
       bool(retired) and retired[0][3] == 'TESTONLY-ARD-20261129-01',
       'nothing was rewritten to hide the old adoption')
# `>= 1`, not `== 1`: this fixture shares the database with the CP-ARD-48
# harness, which adopts its own TEST ONLY rule. What the check is about is that no
# ACTIVE rule ever names a governed fixed-core question, not how many test
# fixtures happen to be active.
record('every ACTIVE rule names an additional question',
       len(active_rules) >= 1 and all(r[0] not in contract_ids for r in active_rules),
       f'{active_rules}')
record('the supersession is recorded as an event',
       supersede_events >= 1, f'{supersede_events} supersession event(s)')
record('R4-03 is retained as an unadopted pretest candidate',
       len(r4_03) == 1 and r4_03[0][2] == 'CANDIDATE'
       and r4_03[0][3] == 'UNRESOLVED',
       f'{r4_03}')

# ---------------------------------------------------------------------------
# 4. The report says what each design actually is
# ---------------------------------------------------------------------------
spec = importlib.util.spec_from_file_location(
    'verify_test_only_fixtures', BACKEND / 'scripts' / 'verify_test_only_fixtures.py')
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)

client, engine2, app = module._client('32ef694a-69b0-4863-a77f-b9cf6c056b56')
response = client.get(f'/api/v1/routing-design/assessments/{POPULATED_M2}/designs')
record('the designs read succeeds', response.status_code == 200,
       f'{response.status_code}')
body = response.json() if response.status_code == 200 else {'designs': []}
additional = [d for d in body['designs'] if d['kind'] == 'ADDITIONAL']

# `>= 2`: the CP-ARD-48 harness contributes a third TEST ONLY design on the same
# database. The property is that the two pre-existing designs are still reported,
# not that the count never grows.
record('the additional designs are reported',
       len(additional) >= 2, f'{len(additional)}')
record('no additional design routes a governed fixed-core question',
       all(not (set(d['questions']) & contract_ids) for d in additional),
       '; '.join(f'{d["design_id"]}: {d["questions"]}' for d in additional))

classes = {d['design_id']: d['evidence_class'] for d in additional}
record('every additional design carries an evidence class',
       all(c and c != cards.EVIDENCE_UNCLASSIFIED for c in classes.values()),
       str(classes))
record('the pretest candidate is classified as cloud pretest evidence',
       any(c == cards.EVIDENCE_CLOUD_PRETEST for c in classes.values()),
       'R4-03 is not reported as a design proposed for this assessment')
record('the TEST ONLY rule is classified as a synthetic fixture',
       any(c == cards.EVIDENCE_SYNTHETIC for c in classes.values()),
       'and is not applied')

pretest = [d for d in additional if d['evidence_class'] == cards.EVIDENCE_CLOUD_PRETEST]
record('the pretest card says in words what it is',
       bool(pretest) and 'not a design adopted for this assessment' in pretest[0]['not_applied_reason'],
       pretest[0]['not_applied_reason'] if pretest else 'missing')
record('the pretest card is not applied',
       bool(pretest) and pretest[0]['applied'] is False,
       'applied=False')
record('no additional design claims to be applied',
       all(d['applied'] is False for d in additional),
       'applied_additional is 0')

record('an objective outside the registry is named, not left blank',
       all(o['name'] for d in additional for o in d['objectives']),
       '; '.join(o['name'] for d in additional for o in d['objectives']))
record('an objective outside the registry is marked as such',
       all(o.get('fixed_objective') is False
           for d in additional for o in d['objectives']),
       'fixed_objective=False')
record('a fixed-core card still names a fixed objective',
       all(o.get('fixed_objective') is True
           for d in body['designs'] if d['kind'] == 'FIXED_CORE'
           for o in d['objectives']),
       'the field distinguishes the two cases')

# The fixed core must still be intact: the constraint must not have removed a card.
record('the fixed core still reports thirteen designs',
       body['counts']['fixed_core'] == 13, str(body['counts']))

passed = sum(1 for _, ok, _ in results if ok)
for name, ok, detail in results:
    print(f'  {"PASS" if ok else "FAIL"}  {name}')
    if detail:
        print(f'        {detail}')
print(f'\n{passed}/{len(results)} checks passed')
sys.exit(0 if passed == len(results) else 1)
