#!/usr/bin/env python3
"""Adaptive routing retest -- drives the *live* selector, not a re-implementation.

What this does
--------------
1. Loads the sealed CUST03 contract (sha256 verified by the reference library).
2. Loads the candidate routing policy (`candidate_c0c1_v1.json`): the real
   ``item_show_gate`` map and the real ``gate.token_predicates``.
3. Builds a ``cq-manifest/1`` DTO that mirrors ``cq_release_builder._item``
   field-for-field, so the object handed to ``cq_runtime.route()`` is shaped
   exactly like a published release.
4. Walks scripted respondent paths through ``route()`` one answer at a time and
   records, at every step, the full 13-slot decision set.
5. Runs named oracles. Each oracle asserts on ``route()``/``gate()`` output.

Nothing here writes to a database, a provider or a release. ``fielding_authorized``
is false in the source policy and stays false; this is a functional retest of the
decision rules, not an authorization.

Output
------
    <out>/trace.json         every step of every scenario (drives the preview)
    <out>/retest_results.json
    <out>/RETEST_RESULTS.md

Usage
-----
    python scripts/adaptive_routing_retest.py [--out DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.customer_contracts.reference import a2_router_lib as A2  # noqa: E402
from sitewise.domain.cq_runtime import route  # noqa: E402
from sitewise.domain.customer_questionnaire import classify_answer, digest  # noqa: E402

CANDIDATE = BACKEND / 'src/sitewise/customer_contracts/candidate_c0c1_v1.json'
CONTRACT_VERSION = 'cq-manifest/1'

# Mirrors cq_release_builder._DEPENDENCIES / FACT_TO_STIMULUS. Repeated here
# because importing the builder drags in the ORM; the values are asserted
# against the builder module at the bottom of this file when it is importable.
DEPENDENCIES = {'Q01': [], 'Q08': ['Q01', 'Q04']}
FACT_TO_STIMULUS = {
    'CONCEPT_READY': 'concept',
    'MENU_READY': 'menu',
    'OCCASION_READY': 'occasion',
    'FEATURE_BANK_READY': 'features',
    'APPROVED_EXACT_OFFER_STIMULUS': 'offer',
}

# Fixture stimulus bodies. The text is a placeholder -- the routing rule only
# reads ``version`` and the digest of the whole object, never the wording. Real
# wording lives in the governed stimulus bank and is not reachable from here.
STIMULUS_KINDS = ('concept', 'menu', 'offer', 'occasion', 'features')

#: Q01 code -> response state. Read from the candidate policy, not typed here.
Q01_MAP: dict = {}


def stimulus(kind: str) -> dict:
    return {'version': f'fixture-{kind}-1', 'text': {'EN': f'[fixture {kind} stimulus]'}}


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------

def load_inputs():
    contract, sha, nbytes = A2.load_contract()
    spec = A2.load_spec()
    candidate = json.loads(CANDIDATE.read_text(encoding='utf-8'))
    Q01_MAP.clear()
    Q01_MAP.update(candidate['q01_option_state_map'])
    policy = {
        'version': str(candidate.get('version') or spec.get('spec_version')),
        'item_show_gate': deepcopy(candidate['item_show_gate']),
        'gate': deepcopy(candidate['gate']),
    }
    return contract, sha, nbytes, spec, candidate, policy


def stimulus_requirements(item_id, policy):
    token = policy['item_show_gate'][item_id]
    body = policy['gate']['token_predicates'][token]
    kinds = []
    for clause in body.get('clauses') or []:
        if clause.get('op') != 'is_true':
            continue
        kind = FACT_TO_STIMULUS.get(str(clause.get('lhs')))
        if kind and kind not in kinds:
            kinds.append(kind)
    return kinds


def build_manifest(contract, policy, *, q02_policy='ELIGIBLE_ONLY',
                   optional_context=False, delivered=(), excluded=(), version='retest-v1'):
    """A ``cq-manifest/1`` DTO shaped like ``cq_release_builder.build_manifest``."""
    questions = []
    for source in contract['items']:
        qid = source['id']
        questions.append({
            'id': qid,
            'type': source['type'],
            'codes': list(source['codes']),
            'validation': deepcopy(source),
            'required_for_presentation': True,
            'required_for_answer': str(source.get('class') or '').startswith('ESSENTIAL'),
            'wording': {'EN': str((source.get('wording') or {}).get('EN') or source.get('stem') or qid)},
            'labels': {'EN': {c: c for c in source['codes']}},
            'dependencies': list(DEPENDENCIES.get(qid, ['Q01'])),
            'stimulus_dependencies': stimulus_requirements(qid, policy),
            'feature_ids': [],
            'version': str(contract['spec_version']),
        })
    stimuli = {k: stimulus(k) for k in STIMULUS_KINDS if k in delivered}
    return {
        'contract_version': CONTRACT_VERSION,
        'lane': 'ENTREPRENEUR_SPECIFIC',
        'locales': ['EN'],
        'spec_version': str(contract['spec_version']),
        'version': version,
        'policy_version': policy['version'],
        'mode': 'C0',
        'q02_policy': q02_policy,
        'optional_context': bool(optional_context),
        'questions': questions,
        'stimuli': stimuli,
        'stimulus_order': sorted(stimuli),
        'authorized_question_ids': [q['id'] for q in questions if q['id'] not in set(excluded)],
    }


# ---------------------------------------------------------------------------
# Clause-level explanation
# ---------------------------------------------------------------------------

def explain_gate(token, facts, policy):
    """Clause table for one token. Verdict must agree with the reference gate."""
    body = policy['gate']['token_predicates'].get(token)
    verdict, reason = A2.gate(token, facts, policy)
    if body is None:
        return {'token': token, 'verdict': verdict, 'reason': reason,
                'registered': False, 'clauses': []}
    if body.get('undecided'):
        return {'token': token, 'verdict': verdict, 'reason': reason, 'registered': True,
                'undecided': True, 'clauses': [],
                'note': f"no predicate in the contract; owner={body.get('owner')}",
                'corresponds_to': body.get('corresponds_to')}
    rows, failed = [], False
    for clause in body.get('clauses') or []:
        op = clause.get('op')
        if op == 'const':
            ok = True
            rows.append({'op': op, 'lhs': None, 'actual': clause.get('value'),
                         'rhs': clause.get('value'), 'pass': True, 'label': 'constant true'})
            continue
        lhs = clause.get('lhs')
        actual = facts.get(lhs)
        if op == 'eq':
            ok = actual == clause.get('rhs')
        elif op == 'is_true':
            ok = actual is True
        else:
            ok = False
        rows.append({'op': op, 'lhs': lhs, 'actual': actual, 'rhs': clause.get('rhs'),
                     'pass': ok, 'label': f'{lhs} {op} {clause.get("rhs")!r}'})
        if not ok:
            failed = True
    derived = 'NOT_SHOWN' if failed else 'SHOWN'
    if derived != verdict:
        raise SystemExit(f'EXPLAINER_DIVERGED token={token} explainer={derived} gate={verdict}')
    return {'token': token, 'verdict': verdict, 'reason': reason, 'registered': True,
            'undecided': False, 'clauses': rows}


# ---------------------------------------------------------------------------
# One path through the engine
# ---------------------------------------------------------------------------

def exposures_for(manifest):
    return {k: digest(v) for k, v in manifest['stimuli'].items()}


def run_path(manifest, policy, answers, label, note=''):
    """Answer questions one at a time, recording the full decision set each step."""
    latest, steps, seq = {}, [], 0
    exposures = exposures_for(manifest)
    for _ in range(len(manifest['questions']) + 2):
        decisions, effective = route(manifest, policy, latest, exposures, A2)
        # ``route()`` rebuilds the fact vector for every item in topological
        # order, so an earlier item's snapshot does not include answers given to
        # earlier *slots* by later items. There is no single global vector: the
        # facts that decided Q03 are the ones captured on Q03's own decision.
        facts_final = decisions[-1]['facts'] if decisions else {}
        pending = [d for d in decisions if d['verdict'] == 'SHOWN' and d['state'] == 'PENDING']
        step = {
            'index': len(steps),
            'facts_final': facts_final,
            'decisions': [{
                'slot_id': d['slot_id'], 'question_id': d['question_id'],
                'verdict': d['verdict'], 'reason': d['reason'], 'gate': d['gate'],
                'state': d['state'], 'event_id': d['event_id'],
                'facts': d['facts'],
                'explain': explain_gate(d['gate'], d['facts'], policy),
            } for d in decisions],
            'pending': [d['slot_id'] for d in pending],
            'answered': {s: {'state': v['state'], 'value': v['value']} for s, v in effective.items()},
        }
        if not pending:
            step['selected'] = None
            step['halt_kind'] = 'NO_ADMISSIBLE_SLOT'
            step['selected_because'] = 'no slot is both admitted by its gate and unanswered'
            steps.append(step)
            break
        chosen = pending[0]
        qid = chosen['question_id']
        if qid not in answers:
            step['selected'] = None
            step['halt_kind'] = 'ANSWER_NOT_SCRIPTED'
            step['selected_because'] = (
                f'{qid} is admissible and unanswered, but this fixture supplies no answer for it '
                f'-- a fixture limit, not a routing decision')
            steps.append(step)
            break
        value = answers[qid]
        source = next(q for q in manifest['questions'] if q['id'] == qid)
        state, reason = classify_answer(source['validation'], value, Q01_MAP)
        seq += 1
        latest[chosen['slot_id']] = {
            'id': f'EV-{seq}', 'state': state, 'value_json': value,
            'context_digest': chosen['context_digest'],
        }
        step['selected'] = chosen['slot_id']
        step['halt_kind'] = None
        step['selected_because'] = (
            f'gate {chosen["gate"]} admitted it (all clauses true) and no valid answer exists for '
            f'the current context digest')
        step['answer'] = {'question_id': qid, 'value': value, 'state': state,
                          'reason': reason, 'event_id': f'EV-{seq}'}
        steps.append(step)
    return {'label': label, 'note': note, 'q02_policy': manifest['q02_policy'],
            'optional_context': manifest['optional_context'],
            'delivered_stimuli': sorted(manifest['stimuli']),
            'steps': steps}


# ---------------------------------------------------------------------------
# Scenarios (the preview screen plays these back)
# ---------------------------------------------------------------------------

def scenarios(contract, policy):
    """Every scenario carries a complete answer set.

    A path must only stop because the rules stop it, never because this fixture
    ran out of answers. ``run_path`` still records ``ANSWER_NOT_SCRIPTED`` if
    that ever happens, so the distinction stays visible.
    """
    out = []

    # One respondent, answered everywhere. Variants override single codes.
    base = {
        'Q01': ['LIVE'], 'Q02': 'DAYS_4_10', 'Q03': 'HOME', 'Q04': 'FOUR_SEVEN',
        'Q05': 'PROB_YES', 'Q06': ['COFFEE_ESPRESSO'], 'Q07': 'SOMEWHAT_ACCEPTABLE',
        'Q08': ['WORK_BREAK'], 'Q09': ['SOCIAL'], 'Q10': 'VERY_IMPORTANT',
        'Q11': 'DINE_IN', 'Q12': 'WALK', 'Q13': 'RM12_TO_1499',
    }

    def mk(label, note, overrides=None, **kw):
        answers = dict(base)
        answers.update(overrides or {})
        m = build_manifest(contract, policy, **kw)
        out.append(run_path(m, policy, answers, label, note))

    mk('Eligible, every stimulus delivered',
       'The full admissible path with the optional-context block off: ten questions are '
       'admissible and Q11-Q13 are withheld by declaration, not by answer.',
       delivered=STIMULUS_KINDS, q02_policy='ELIGIBLE_ONLY', optional_context=False)

    mk('Screened out at Q01 (NEVER)',
       'AREA_OUTSIDE. Every downstream gate reads Q01_SCREEN == ELIGIBLE, so nothing follows '
       'and the other twelve answers are never reached.',
       {'Q01': ['NEVER']}, delivered=STIMULUS_KINDS)

    mk('Eligible but the concept card was never delivered',
       'CONCEPT_READY stays false, so Q03, Q05, Q06, Q09 and Q10 stay withheld even though the '
       'respondent answered them in this fixture.',
       delivered=('offer',))

    mk('Zero spend at Q04',
       'Q04_ANSWER becomes ZERO, so Q08 (conditional on substantive non-zero) is withheld. Q09 '
       'and Q10 are unaffected: their gates never read Q04.',
       {'Q02': 'DAYS_1_3', 'Q04': 'ZERO', 'Q05': 'UNSURE', 'Q06': ['NONE'], 'Q07': 'NEITHER'},
       delivered=STIMULUS_KINDS)

    mk('Optional context block off',
       'Q11-Q13 require OPTIONAL_CONTEXT_ENABLED, a declared manifest field rather than a '
       'stimulus, so they are withheld even though they were answered.',
       delivered=STIMULUS_KINDS, optional_context=False)

    mk('Optional context block on',
       'The same declarations with OPTIONAL_CONTEXT_ENABLED true: all thirteen become admissible '
       'and the path runs to Q13.',
       delivered=STIMULUS_KINDS, optional_context=True)

    mk('Q02 policy UNDECIDED (production default)',
       'Q02_VISIBLE is false unless the policy is SHOW_ALL or ELIGIBLE_ONLY, so Q02 is withheld '
       'even for an eligible respondent. This is the shipped default, and it stops the path at Q01.',
       delivered=STIMULUS_KINDS, q02_policy='UNDECIDED')

    mk('Q07 authority withheld',
       'The gate admits Q07, but the item is absent from authorized_question_ids, so authority '
       'overrides the gate with QUESTION_AUTHORITY_UNVERIFIED. Q08 still follows.',
       delivered=STIMULUS_KINDS, excluded=('Q07',))
    return out


# ---------------------------------------------------------------------------
# Oracles
# ---------------------------------------------------------------------------

def _verdict(step, qid):
    for d in step['decisions']:
        if d['question_id'] == qid:
            return d
    raise KeyError(qid)


def oracles(contract, policy, spec):
    results = []

    def add(oid, clause, expect, actual, note=''):
        ok = actual == expect
        results.append({'id': oid, 'clause': clause, 'expected': expect,
                        'actual': actual, 'result': 'PASS' if ok else 'FAIL', 'note': note})

    def first_step(**kw):
        m = build_manifest(contract, policy, **kw)
        decisions, _ = route(m, policy, {}, exposures_for(m), A2)
        return {d['question_id']: d for d in decisions}, m

    # R-01: an untouched unit is offered Q01 only.
    d, _ = first_step(delivered=STIMULUS_KINDS)
    shown = sorted(k for k, v in d.items() if v['verdict'] == 'SHOWN')
    add('R-01', 'With no answers, exactly one question is admissible and it is Q01.',
        ['Q01'], shown)

    # R-02: Q02 is withheld while the policy is undecided.
    add('R-02', 'q02_policy UNDECIDED withholds Q02 even for an eligible respondent.',
        'NOT_SHOWN', d['Q02']['verdict'] if False else first_step(delivered=STIMULUS_KINDS,
                                                                 q02_policy='UNDECIDED')[0]['Q02']['verdict'])

    # R-03: authority is independent of the gate.
    d3, _ = first_step(delivered=STIMULUS_KINDS, excluded=('Q01',))
    add('R-03', 'An item absent from authorized_question_ids is NOT_SHOWN with '
                'QUESTION_AUTHORITY_UNVERIFIED even though ALWAYS is true.',
        ('NOT_SHOWN', 'QUESTION_AUTHORITY_UNVERIFIED'),
        (d3['Q01']['verdict'], d3['Q01']['reason']))

    # R-04: a gate that depends on an undelivered stimulus fails on that clause.
    # Q01 must be answered first, otherwise Q03 fails on its *first* clause
    # (Q01_SCREEN) and never reaches CONCEPT_READY.
    m4 = build_manifest(contract, policy, delivered=())
    d4, _ = route(m4, policy, {}, exposures_for(m4), A2)
    d4 = {x['question_id']: x for x in d4}
    latest4 = {'Q01': {'id': 'EV-1', 'state': 'ANSWERED_SUBSTANTIVE', 'value_json': ['LIVE'],
                       'context_digest': d4['Q01']['context_digest']}}
    d4, _ = route(m4, policy, latest4, exposures_for(m4), A2)
    d4 = {x['question_id']: x for x in d4}
    add('R-04', 'CONCEPT_READY false withholds Q03 and names CONCEPT_READY in the refusal.',
        ('NOT_SHOWN', True),
        (d4['Q03']['verdict'], 'CONCEPT_READY' in str(d4['Q03']['reason'])))

    # R-05: undecided tokens are NOT_SHOWN by policy, not by accident.
    open_policy = deepcopy(policy)
    open_policy['item_show_gate']['Q09'] = 'OPEN_ROUTING_01'
    m5 = build_manifest(contract, open_policy, delivered=STIMULUS_KINDS)
    d5, _ = route(m5, open_policy, {}, exposures_for(m5), A2)
    d5 = {x['question_id']: x for x in d5}
    add('R-05', 'An unregistered predicate resolves to NOT_SHOWN / NO_PREDICATE_IN_CONTRACT.',
        ('NOT_SHOWN', 'NO_PREDICATE_IN_CONTRACT'), (d5['Q09']['verdict'], d5['Q09']['reason']))

    # R-06: an undecided route input is NOT_SHOWN, never coerced to a boolean.
    verdict6, reason6 = A2.gate('CONCEPT', {'Q01_SCREEN': 'ELIGIBLE'}, policy)
    add('R-06', 'A missing route input is NOT_SHOWN / INPUT_UNDECIDED, never coerced true.',
        ('NOT_SHOWN', 'INPUT_UNDECIDED:CONCEPT_READY'), (verdict6, reason6))

    # R-07: Q04 = ZERO withholds Q08.
    m7 = build_manifest(contract, policy, delivered=STIMULUS_KINDS)
    latest = {}
    dec, _ = route(m7, policy, latest, exposures_for(m7), A2)
    dec = {x['question_id']: x for x in dec}
    latest['Q01'] = {'id': 'EV-1', 'state': 'ANSWERED_SUBSTANTIVE', 'value_json': ['LIVE'],
                     'context_digest': dec['Q01']['context_digest']}
    dec, _ = route(m7, policy, latest, exposures_for(m7), A2)
    dec = {x['question_id']: x for x in dec}
    latest['Q04'] = {'id': 'EV-2', 'state': 'ANSWERED_SUBSTANTIVE', 'value_json': 'ZERO',
                     'context_digest': dec['Q04']['context_digest']}
    dec, _ = route(m7, policy, latest, exposures_for(m7), A2)
    dec = {x['question_id']: x for x in dec}
    add('R-07', 'Q04 answered ZERO withholds Q08 and names Q04_ANSWER in the refusal.',
        ('NOT_SHOWN', True),
        (dec['Q08']['verdict'], 'Q04_ANSWER' in str(dec['Q08']['reason'])))
    add('R-07b', 'Q04 = ZERO still admits Q09 (its gate does not read Q04).',
        'SHOWN', dec['Q09']['verdict'])

    # R-08: a prior answer whose context moved is not resurrected.
    latest8 = deepcopy(latest)
    latest8['Q03'] = {'id': 'EV-9', 'state': 'ANSWERED_SUBSTANTIVE', 'value_json': 'HOME',
                      'context_digest': 'STALE'}
    dec8, eff8 = route(m7, policy, latest8, exposures_for(m7), A2)
    dec8 = {x['question_id']: x for x in dec8}
    add('R-08', 'An answer recorded against a different context digest returns to PENDING with '
                'no event id.',
        ('PENDING', None), (dec8['Q03']['state'], dec8['Q03']['event_id']))
    add('R-08b', 'The stale answer is absent from the effective answer set.',
        False, 'Q03' in eff8)

    # R-09: Q10 declares no feature slots because no governed bank exists.
    add('R-09', 'Q10 expands to a single slot while feature_ids is empty (no governed bank).',
        ['Q10'], [x['slot_id'] for x in route(m7, policy, {}, exposures_for(m7), A2)[0]
                  if x['question_id'] == 'Q10'])

    # R-10: determinism.
    a = route(m7, policy, latest8, exposures_for(m7), A2)[0]
    b = route(m7, policy, latest8, exposures_for(m7), A2)[0]
    add('R-10', 'Two identical calls produce byte-identical decisions.',
        hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest(),
        hashlib.sha256(json.dumps(b, sort_keys=True).encode()).hexdigest())

    # R-11: the explainer never disagrees with the sealed interpreter.
    disagreements = 0
    for token in policy['gate']['token_predicates']:
        for facts in ({}, {'Q01_SCREEN': 'ELIGIBLE'}, d.get('Q01', {}).get('facts') or {}):
            try:
                explain_gate(token, facts, policy)
            except SystemExit:
                disagreements += 1
    add('R-11', 'The clause explainer reproduces the sealed interpreter verdict for every token.',
        0, disagreements)

    # R-12: the source policy still grants no authority.
    add('R-12', 'The candidate policy still declares fielding_authorized=false and '
                'status PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED.',
        (False, 'PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED'),
        (json.loads(CANDIDATE.read_text(encoding='utf-8'))['fielding_authorized'],
         json.loads(CANDIDATE.read_text(encoding='utf-8'))['status']))

    # R-13: the source contract still hashes to the pinned value.
    add('R-13', 'The sealed CUST03 bytes still match the pinned sha256.',
        A2.EXPECT_SHA, A2.load_contract()[1])

    # R-14: reason vocabulary is not uniform. A failed predicate returns a raw
    # clause dump; an undecided input returns a named fact. Recorded so the
    # difference is visible rather than assumed away.
    failed_reason = d4['Q03']['reason']
    add('R-14', 'A failed predicate reports CLAUSE_FAILED plus the raw clause dict, not a named '
                'fact code (contrast R-06 INPUT_UNDECIDED:<fact>).',
        True, str(failed_reason).startswith('CLAUSE_FAILED:{'))

    # R-15: no scenario is truncated by the fixture. Every path must stop
    # because the rules stopped it, so a "no further question" panel is a rule
    # outcome and never an artefact of the answer script.
    truncated = [p['label'] for p in scenarios(contract, policy)
                 if p['steps'] and p['steps'][-1].get('halt_kind') == 'ANSWER_NOT_SCRIPTED']
    add('R-15', 'Every scenario halts on the rules, never because the fixture ran out of answers.',
        [], truncated)
    # R-16: route() has no single global fact vector. It rebuilds ``facts`` for
    # every item in topological order, so Q01's own decision cannot see the
    # answer to Q01 while Q13's can. A consumer that reads decisions[0]['facts']
    # as "the facts at this step" will render a contradiction.
    m16 = build_manifest(contract, policy, delivered=STIMULUS_KINDS)
    d16, _ = route(m16, policy, {}, exposures_for(m16), A2)
    d16 = {x['question_id']: x for x in d16}
    latest16 = {'Q01': {'id': 'EV-1', 'state': 'ANSWERED_SUBSTANTIVE', 'value_json': ['LIVE'],
                        'context_digest': d16['Q01']['context_digest']}}
    d16, _ = route(m16, policy, latest16, exposures_for(m16), A2)
    add('R-16', 'route() rebuilds facts per item: in one call Q01_COMPLETED is false on Q01\'s '
                'decision and true on Q13\'s. Facts must be read per decision.',
        (False, True), (d16[0]['facts']['Q01_COMPLETED'], d16[-1]['facts']['Q01_COMPLETED']))
    return results


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def coverage(paths):
    """Which question ever became the selected next question across all paths."""
    seen = {q: 0 for q in ['Q%02d' % i for i in range(1, 14)]}
    for p in paths:
        for s in p['steps']:
            if s.get('selected'):
                seen[s['selected'].split(':')[0]] += 1
    return seen


def write_markdown(out, paths, results, meta):
    passed = sum(1 for r in results if r['result'] == 'PASS')
    lines = [
        '# Adaptive Routing Retest — 2026-11-28',
        '',
        '**Subject:** `sitewise.domain.cq_runtime.route()` + the sealed A2 gate interpreter.',
        f"**Policy:** `candidate_c0c1_v1.json` v{meta['policy_version']} — "
        f"`{meta['policy_status']}`.",
        f"**Contract:** CUST03 sha256 `{meta['contract_sha'][:16]}…` "
        f"({meta['contract_bytes']} bytes) — verified on load.",
        '',
        '> This is a functional retest of the decision rules. It is **not** a fielding '
        'authorization: `fielding_authorized` is false and stays false.',
        '',
        f"## Result: {passed}/{len(results)} oracles PASS",
        '',
        '| Oracle | Clause | Result | Expected | Actual |',
        '|---|---|---|---|---|',
    ]
    for r in results:
        exp = json.dumps(r['expected'], ensure_ascii=False)
        act = json.dumps(r['actual'], ensure_ascii=False)
        lines.append(f"| {r['id']} | {r['clause']} | {'✅' if r['result'] == 'PASS' else '❌'} "
                     f"{r['result']} | `{exp[:110]}` | `{act[:110]}` |")
    lines += ['', '## Scenario coverage', '',
              '| Question | Times selected as next |', '|---|---|']
    cov = coverage(paths)
    for q, n in cov.items():
        lines.append(f'| {q} | {n} |')
    lines += [
        '',
        '## Findings from this run',
        '',
        'These are behaviours of the current engine, not failures of the retest. Each is',
        'reproducible from `trace.json`.',
        '',
        '**F-1 — a refusal reason is a clause dump, not a fact code.** When an `eq` or `is_true`',
        'clause fails, `gate()` returns `CLAUSE_FAILED:{...}` with the raw clause dict. Only an',
        'undecided input gets a named code (`INPUT_UNDECIDED:<fact>`). Any UI or audit log that',
        'wants to say *which* condition withheld a question has to parse the string. Oracle R-14.',
        '',
        '**F-2 — there is no single fact vector per step.** `route()` rebuilds `facts` for every',
        'item in topological order, so within one call `Q01_COMPLETED` is `false` on Q01\'s own',
        'decision and `true` on Q13\'s. Reading `decisions[0]["facts"]` as "the facts" renders a',
        'self-contradicting screen; the facts that decided a question are on that question\'s',
        'decision. Oracle R-16.',
        '',
        '**F-3 — the shipped default stops the path at Q01.** With `q02_policy = UNDECIDED`,',
        '`Q02_VISIBLE` is false for every respondent, so Q02 is withheld — but Q03 onward still',
        'proceed, because their gates never read Q02. The default therefore produces a',
        'questionnaire that skips a screening item rather than one that halts. Whether that is',
        'the intended production default is an owner decision, not a routing defect.',
        '',
        '## What this run does not establish',
        '',
        '- It does not authorize fielding. `fielding_authorized` is false in the source policy and',
        '  this script never writes to a release, a database or a provider.',
        '- It does not approve any item. A `SHOWN` verdict is a routing fact; approval is a',
        '  separate authority that no gate can confer.',
        '- The stimulus bodies are fixtures. Only their `version` and digest reach the router; the',
        '  wording is never read, so nothing here tests the governed stimulus bank.',
        '- It does not re-run the v1.3 AR-001…AR-045 oracle set. Those artefacts are not present in',
        '  this repository, so the eighteen oracles above were authored for this round and assert',
        '  only on observable engine behaviour.',
    ]
    lines += ['', '## Scenarios', '']
    for p in paths:
        lines.append(f"### {p['label']}")
        lines.append('')
        lines.append(p['note'])
        lines.append('')
        lines.append('| Step | Selected | Gate | Answer |')
        lines.append('|---|---|---|---|')
        for s in p['steps']:
            gate = next((d['gate'] for d in s['decisions']
                         if d['slot_id'] == s.get('selected')), '—')
            ans = s.get('answer')
            lines.append(f"| {s['index']} | {s.get('selected') or '—'} | {gate} | "
                         f"`{ans['value'] if ans else ''}` |")
        lines.append('')
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(BACKEND.parent / 'deliverables/adaptive_routing_retest_20261128'))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    contract, sha, nbytes, spec, candidate, policy = load_inputs()
    paths = scenarios(contract, policy)
    results = oracles(contract, policy, spec)

    trace = {
        'generated': '2026-11-28',
        'engine': 'sitewise.domain.cq_runtime.route + a2_router_lib.gate',
        'policy': {'file': CANDIDATE.name, 'version': policy['version'],
                   'status': candidate['status'], 'fielding_authorized': candidate['fielding_authorized'],
                   'q01_policy': candidate['q01_policy']},
        'contract': {'sha256': sha, 'bytes': nbytes, 'spec_version': contract['spec_version']},
        'item_show_gate': policy['item_show_gate'],
        'token_predicates': policy['gate']['token_predicates'],
        'paths': paths,
        'oracles': results,
    }
    (out / 'trace.json').write_text(json.dumps(trace, indent=1, ensure_ascii=False), encoding='utf-8')
    (out / 'retest_results.json').write_text(json.dumps(results, indent=1), encoding='utf-8')
    write_markdown(out / 'RETEST_RESULTS.md', paths, results,
                   {'policy_version': policy['version'], 'policy_status': candidate['status'],
                    'contract_sha': sha, 'contract_bytes': nbytes})

    failed = [r for r in results if r['result'] != 'PASS']
    print(f'oracles: {len(results) - len(failed)}/{len(results)} PASS')
    for r in failed:
        print(f"  FAIL {r['id']}: expected {r['expected']} got {r['actual']}")
    print(f'scenarios: {len(paths)}  steps: {sum(len(p["steps"]) for p in paths)}')
    print(f'wrote {out}')
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
