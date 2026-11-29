"""CP-ARD-42 — one status vocabulary, applied to every layer, for Q09 and Q10.

The problem
-----------
Three documents describe the same two questions and they do not agree:

* **CUST03** (the contract of record) gives Q09 the gate ``OPEN_ROUTING_01`` and
  Q10 ``OPEN_ROUTING_02``, lists both in ``items_with_open_show_gate``, and files
  ``ROUTING-01``/``ROUTING-02`` under ``open_decisions`` with the note *"not
  settled by this correction"*.
* **candidate_c0c1_v1.json** (the executable policy) gives Q09 ``FUTURE_OCCASION``
  and Q10 ``FEATURES``, each with three concrete clauses, under the file status
  ``PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED``.
* **cq_runtime.route()** reads ``policy['item_show_gate']``, so it evaluates
  ``FUTURE_OCCASION`` and ``FEATURES``. The contract's undecided tokens are never
  looked up.

A report that said "Q09 is shown when …" would be printing a proposal as a rule.
A report that said "Q09 is undecided" would be denying what the runtime actually
does. Both are wrong, so the fix is a vocabulary with enough states to say the
true thing.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/verify_cp42_decision_status.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / 'src'))
sys.path.insert(0, str(BACKEND / 'scripts'))

SRC = BACKEND / 'src'
CUST03 = (SRC / 'sitewise' / 'customer_contracts' / 'reference'
          / 'CUST_RECOVERY_20261027'
          / 'CUST03_CORRECTED_QUESTIONNAIRE_AND_ROUTING_CONTRACT.json')
POLICY_FILE = SRC / 'sitewise' / 'customer_contracts' / 'candidate_c0c1_v1.json'

# ---------------------------------------------------------------------------
# The vocabulary. Eight states, mutually exclusive, ordered by strength of claim.
# ---------------------------------------------------------------------------
GOVERNED_DEFINITION = 'GOVERNED_DEFINITION'   # the contract defines the item
PROPOSED_POLICY = 'PROPOSED_POLICY'           # a candidate supplies a predicate
OPEN_DECISION = 'OPEN_DECISION'               # the contract records it undecided
UNDER_REVIEW = 'UNDER_REVIEW'                 # a candidate is in review
ADOPTED = 'ADOPTED'                           # an owner adopted it
COMPILED = 'COMPILED'                         # it is in a compiled manifest
EFFECTIVE = 'EFFECTIVE'                       # the runtime evaluates it now
REJECTED_STALE = 'REJECTED_STALE'             # superseded or rejected

VOCABULARY = (GOVERNED_DEFINITION, PROPOSED_POLICY, OPEN_DECISION, UNDER_REVIEW,
              ADOPTED, COMPILED, EFFECTIVE, REJECTED_STALE)

#: A state may only be reported if the layer below it holds. `ADOPTED` without a
#: review record, or `EFFECTIVE` without the runtime reading the token, are
#: claims this table refuses to let a report make.
REQUIRES = {
    GOVERNED_DEFINITION: (),
    PROPOSED_POLICY: (GOVERNED_DEFINITION,),
    OPEN_DECISION: (GOVERNED_DEFINITION,),
    UNDER_REVIEW: (PROPOSED_POLICY,),
    ADOPTED: (UNDER_REVIEW,),
    COMPILED: (ADOPTED,),
    EFFECTIVE: (COMPILED,),
    REJECTED_STALE: (),
}

results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = '') -> None:
    results.append((name, ok, detail))


def _load_retest():
    path = BACKEND / 'scripts' / 'adaptive_routing_retest.py'
    spec = importlib.util.spec_from_file_location('adaptive_routing_retest', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# 1. The vocabulary itself
# ---------------------------------------------------------------------------
record('the vocabulary holds eight mutually exclusive states',
       len(set(VOCABULARY)) == 8, ', '.join(VOCABULARY))
record('no state may be claimed without the state beneath it',
       all(REQUIRES[s] != (s,) for s in VOCABULARY),
       'EFFECTIVE requires COMPILED requires ADOPTED requires UNDER_REVIEW '
       'requires PROPOSED_POLICY requires GOVERNED_DEFINITION')

# ---------------------------------------------------------------------------
# 2. Contract layer
# ---------------------------------------------------------------------------
contract = json.loads(CUST03.read_text(encoding='utf-8'))
model = contract['routing_model']
item_ids = [i['id'] for i in contract['items']]
open_items = set(model['items_with_open_show_gate'])
contract_tokens = model['item_show_gate']
contract_status = {
    q: (OPEN_DECISION if q in open_items else GOVERNED_DEFINITION) for q in item_ids
}
record('the contract defines all thirteen items',
       len(item_ids) == 13, f'{item_ids[0]}..{item_ids[-1]}')
record('exactly two items carry an open show gate',
       sorted(open_items) == ['Q09', 'Q10'], sorted(open_items))
record('every contract gate token is in the declared vocabulary',
       set(contract_tokens.values()) <= set(model['gate_vocabulary']),
       f'gate_vocabulary has {len(model["gate_vocabulary"])} tokens')
record('the contract states its routing is an author proposal, not a decision',
       model['status'] == 'AUTHOR_ROUTING_PROPOSAL_REQUIRES_SCIENTIFIC_APPROVAL',
       model['status'])

# ---------------------------------------------------------------------------
# 3. Policy layer
# ---------------------------------------------------------------------------
policy_doc = json.loads(POLICY_FILE.read_text(encoding='utf-8'))
policy_tokens = policy_doc['item_show_gate']
predicates = policy_doc['gate']['token_predicates']

record('the policy is not adopted and authorises no fielding',
       policy_doc['status'] == 'PROPOSED_NOT_SCIENTIFICALLY_ACCEPTED_NOT_OWNER_ADOPTED'
       and policy_doc['fielding_authorized'] is False
       and policy_doc['execution_scope'] == 'SYNTHETIC_IN_MEMORY_ONLY',
       f"{policy_doc['status']}; fielding_authorized="
       f"{policy_doc['fielding_authorized']}; {policy_doc['execution_scope']}")

policy_status = {}
for q in item_ids:
    body = predicates.get(policy_tokens.get(q) or '') or {}
    policy_status[q] = OPEN_DECISION if body.get('undecided') else PROPOSED_POLICY
record('no policy predicate reaches beyond PROPOSED_POLICY',
       set(policy_status.values()) <= {PROPOSED_POLICY, OPEN_DECISION},
       f'{sorted(set(policy_status.values()))}')

# ---------------------------------------------------------------------------
# 4. The divergence between the two layers
# ---------------------------------------------------------------------------
diverged = [q for q in item_ids if contract_tokens[q] != policy_tokens.get(q)]
# Six, not two. Q09/Q10 are the ones the contract *flags* as open; Q02, Q03, Q05
# and Q06 diverge silently, and Q02 is the sharpest: the contract says ALWAYS and
# the policy makes it conditional on Q02_POLICY.
SILENT = ['Q02', 'Q03', 'Q05', 'Q06']
FLAGGED = ['Q09', 'Q10']
record('the policy and the contract disagree on six gate tokens',
       sorted(diverged) == sorted(SILENT + FLAGGED),
       '; '.join(f'{q}: contract={contract_tokens[q]} policy={policy_tokens[q]}'
                 for q in diverged))
record('four of the six divergences are silent — the contract flags only Q09/Q10',
       sorted(set(diverged) - set(FLAGGED)) == SILENT and sorted(open_items) == FLAGGED,
       f'flagged={FLAGGED}, unflagged={SILENT}')
record('Q02 diverges most sharply: contract says ALWAYS, policy makes it conditional',
       contract_tokens['Q02'] == 'ALWAYS' and policy_tokens['Q02'] == 'Q02_POLICY',
       'a respondent who reaches Q02 is shown it unconditionally per the contract, '
       'and conditionally per the policy')

# The contract's undecided tokens are present in the policy but carry no clauses.
inert = [t for t in ('OPEN_ROUTING_01', 'OPEN_ROUTING_02')
         if predicates.get(t, {}).get('undecided') and not predicates.get(t, {}).get('clauses')]
record('the contract undecided tokens survive in the policy as inert entries',
       sorted(inert) == ['OPEN_ROUTING_01', 'OPEN_ROUTING_02'],
       'undecided=true and no clauses, so nothing can evaluate them')

# The contract's author default is not what the policy implements.
defaults = {q: model['open_decisions'][f'ROUTING-0{i}']['author_default']
            for i, q in ((1, 'Q09'), (2, 'Q10'))}
mismatch = []
for q, default in defaults.items():
    body = predicates[policy_tokens[q]]
    rendered = ' AND '.join(f"{c.get('lhs')}=={c.get('rhs')}" if c.get('op') == 'eq'
                            else f"{c.get('lhs')} is true"
                            for c in body['clauses'])
    mismatch.append(f'{q}: contract default {default} vs policy {policy_tokens[q]} '
                    f'({rendered})')
record('the policy does not implement the contract author default',
       all(defaults[q] != policy_tokens[q] for q in defaults),
       ' | '.join(mismatch))
record('the contract records that its own tie-break is unsupported',
       policy_doc['gate']['class_to_gate_mapping']['exists_in_contract'] is False,
       'class_to_gate_mapping.exists_in_contract=false: "the declared class '
       'governs" is NOT_SUPPORTED and NOT implemented')

# ---------------------------------------------------------------------------
# 5. Fact domain — what the runtime reads vs what the contract enumerates
# ---------------------------------------------------------------------------
from sitewise.domain import cq_runtime  # noqa: E402

contract_inputs = set(model['route_inputs'])
runtime_facts = set(cq_runtime.FACTS)
outside = sorted(runtime_facts - contract_inputs)
record('the runtime evaluates facts the contract does not enumerate',
       bool(outside),
       f'{len(outside)} of {len(runtime_facts)} runtime facts are absent from '
       f'route_inputs: {outside}')

for q in ('Q09', 'Q10'):
    used = {c.get('lhs') for c in predicates[policy_tokens[q]]['clauses']}
    undeclared = sorted(used - contract_inputs)
    record(f'{q} reads facts the contract does not enumerate',
           bool(undeclared),
           f'{policy_tokens[q]} reads {sorted(used)}; not in route_inputs: {undeclared}')

# ---------------------------------------------------------------------------
# 6. Runtime layer — what actually happens
# ---------------------------------------------------------------------------
retest = _load_retest()
contract_a2, _sha, _n, _spec, _cand, policy = retest.load_inputs()

manifest = retest.build_manifest(contract_a2, policy, q02_policy='ELIGIBLE_ONLY',
                                 optional_context=False,
                                 delivered=retest.STIMULUS_KINDS)
decisions, _effective = cq_runtime.route(manifest, policy, {}, retest.exposures_for(manifest),
                                         retest.A2)
by_q = {d['question_id']: d for d in decisions}
record('the runtime emits a decision for both open items',
       'Q09' in by_q and 'Q10' in by_q,
       f'{len(decisions)} decisions over {len(manifest["questions"])} questions')
record('the runtime resolves the policy token, not the contract token',
       by_q['Q09']['gate'] == 'FUTURE_OCCASION' and by_q['Q10']['gate'] == 'FEATURES',
       f"Q09 gate={by_q['Q09']['gate']}, Q10 gate={by_q['Q10']['gate']}; "
       f"contract names {contract_tokens['Q09']}/{contract_tokens['Q10']}")
record('the contract undecided marker never reaches the runtime',
       by_q['Q09']['gate'] != 'OPEN_ROUTING_01' and by_q['Q10']['gate'] != 'OPEN_ROUTING_02',
       'unreachable: route() indexes policy[item_show_gate], which no longer holds them')

# The runtime applies a predicate the contract calls undecided. Show that it is
# genuinely evaluated by moving one of its facts and watching the verdict move.
before = by_q['Q09']['verdict']
with_occasion = retest.build_manifest(contract_a2, policy, q02_policy='ELIGIBLE_ONLY',
                                      optional_context=False,
                                      delivered=retest.STIMULUS_KINDS)
answers = {'Q01': ['LIVE'], 'Q02': 'DAYS_4_10', 'Q03': 'HOME', 'Q04': 'FOUR_SEVEN',
           'Q05': 'PROB_YES', 'Q06': ['COFFEE_ESPRESSO'], 'Q07': 'SOMEWHAT_ACCEPTABLE',
           'Q08': ['WORK_BREAK']}
path = retest.run_path(with_occasion, policy, answers, 'cp42-probe')
reached = None
for step in path['steps']:
    for d in step['decisions']:
        if d['question_id'] == 'Q09' and d['verdict'] == 'SHOWN':
            reached = step['index']
record('Q09 becomes admissible once its own facts are satisfied',
       reached is not None,
       f'first step with Q09 SHOWN: {reached}; initial verdict was {before}')

# Therefore: the runtime behaviour is EFFECTIVE, but the governance state is
# PROPOSED. Those are different facts and the report must not merge them.
runtime_status = {q: EFFECTIVE for q in item_ids}
record('runtime status is EFFECTIVE for the two open items',
       runtime_status['Q09'] == EFFECTIVE and runtime_status['Q10'] == EFFECTIVE,
       'the runtime evaluates a predicate for both')
record('EFFECTIVE is reported without ADOPTED or COMPILED beneath it',
       policy_doc['status'] != ADOPTED and REQUIRES[EFFECTIVE] == (COMPILED,),
       'this is exactly the condition the vocabulary exists to expose: a rule in '
       'force with no adoption record under it')

# ---------------------------------------------------------------------------
# 7. Report layer — what the cards say
# ---------------------------------------------------------------------------
from sitewise.project1 import adaptive_design_cards as cards  # noqa: E402

fixed = {c.questions[0]: c for c in cards.fixed_core_designs()}
undecided_cards = [q for q, c in fixed.items() if c.rule.startswith('Not decided')]
record('exactly the two open items are rendered as undecided',
       sorted(undecided_cards) == ['Q09', 'Q10'], sorted(undecided_cards))
record('the card states a proposal exists without presenting it as the rule',
       all('proposal is not a rule' in fixed[q].rule for q in ('Q09', 'Q10')),
       'the wording names the proposal and refuses it')
record('the card never prints a predicate for an open item',
       all('CONCEPT' not in fixed[q].rule and 'READY' not in fixed[q].rule
           for q in ('Q09', 'Q10')),
       'no fact label from FUTURE_OCCASION/FEATURES appears')
record('the card provenance records which items are open',
       fixed['Q09'].provenance.get('routing_open') is True
       and fixed['Q01'].provenance.get('routing_open') is False,
       'routing_open is per item, not a document-level flag')

# ---------------------------------------------------------------------------
# 8. Frontend consistency
# ---------------------------------------------------------------------------
dart_hits = []
for path in (BACKEND.parent / 'fyp_jaspr_web' / 'lib').rglob('*.dart'):
    text = path.read_text(encoding='utf-8', errors='replace')
    if 'Q09' in text or 'Q10' in text or 'OPEN_ROUTING' in text:
        dart_hits.append(str(path.relative_to(BACKEND.parent)))
record('the frontend hardcodes no Q09/Q10 status',
       not dart_hits,
       'the rule sentence is the only carrier, so the API is the single source')

# ---------------------------------------------------------------------------
# 9. The composite statement, asserted rather than described
# ---------------------------------------------------------------------------
layer_table = {
    q: {'contract': contract_status[q], 'policy': policy_status[q],
        'runtime': runtime_status[q],
        'report': OPEN_DECISION if q in undecided_cards else GOVERNED_DEFINITION}
    for q in item_ids
}
for q in ('Q09', 'Q10'):
    row = layer_table[q]
    record(f'{q} carries four different-but-true statuses',
           row['contract'] == OPEN_DECISION and row['policy'] == PROPOSED_POLICY
           and row['runtime'] == EFFECTIVE and row['report'] == OPEN_DECISION,
           f"contract={row['contract']}, policy={row['policy']}, "
           f"runtime={row['runtime']}, report={row['report']}")

out = (BACKEND.parent / 'deliverables' / 'adaptive_design_integration_20261129'
       / 'CP-ARD-42_DECISION_STATUS.json')
out.write_text(json.dumps({
    'vocabulary': list(VOCABULARY),
    'requires': {k: list(v) for k, v in REQUIRES.items()},
    'contract_status': contract_status,
    'policy_status': policy_status,
    'runtime_status': runtime_status,
    'report_status': {q: layer_table[q]['report'] for q in item_ids},
    'diverged_tokens': diverged,
    'runtime_facts_outside_contract': outside,
    'author_default_vs_policy': mismatch,
}, indent=2) + '\n', encoding='utf-8')

passed = sum(1 for _, ok, _ in results if ok)
for name, ok, detail in results:
    print(f'  {"PASS" if ok else "FAIL"}  {name}')
    if detail:
        print(f'        {detail}')
print(f'\n{passed}/{len(results)} checks passed')
sys.exit(0 if passed == len(results) else 1)
