"""Generate the three review artifacts for the proposed B-A5 call.

Everything factual here is produced by the same code the dispatcher runs:
`retest.load_inputs` -> `retest.build_manifest(..., version=SCN.manifest_version)`
-> `build_context` -> `P.build_prompt`. The consent block, prompt fingerprint and
per-call binding come from `authorize_routing_design.build_artifact`, which is the
function that issues an authorization. The script then checks that the two paths
agree on `prompt_sha256` and `context_digest`, so a document cannot describe a
packet the dispatcher would not send.

No socket is opened and no attempt is reserved.

Usage
-----
    backend/.venv/Scripts/python.exe backend/scripts/prepare_next_cloud_input.py
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))


def _load_profile() -> None:
    """Adopt the pg18 profile before anything reads settings.

    The output-token cap and the timeout are *adopted deployment terms*, not
    numbers a document may choose. `spending.adopted_output_cap()` returns 4,000
    in a bare process because the profile env is not loaded, so an artifact that
    asked for 12,000 would disagree with the deployment it is dispatched from.
    Loading the profile first makes the artifact's numbers derived from the same
    gate the dispatcher will consult.
    """
    path = BACKEND / 'var/e2e/pg18/app_pg18.env'
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip())


_load_profile()

from sitewise.core.config import provider_max_tokens, provider_timeout_seconds  # noqa: E402
from sitewise.domain.cq_runtime import FACTS as RUNTIME_FACTS  # noqa: E402
from sitewise.project1 import routing_design_compiler as compiler  # noqa: E402
from sitewise.project1 import routing_design_fixtures as F  # noqa: E402
from sitewise.project1 import routing_design_prompt as P  # noqa: E402
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1 import budget, spending  # noqa: E402
from sitewise.project1.provider import ENDPOINT, MODEL  # noqa: E402
from sitewise.project1.routing_design_context import build_context  # noqa: E402
from sitewise.project1.routing_design_contract import BoundResponseSchema  # noqa: E402

OUT = BACKEND.parent / 'deliverables' / 'adaptive_llm_design_20261129'
CALL_ID = 'CL-05'


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def main() -> int:
    retest = _module('_retest_gen', BACKEND / 'scripts' / 'adaptive_routing_retest.py')
    authorizer = _module('_auth_gen', BACKEND / 'scripts' / 'authorize_routing_design.py')

    call = next(c for c in SCN.ROUND7_CALLS if c['call_id'] == CALL_ID)
    contract, contract_sha, _n, _spec, _cand, policy = retest.load_inputs()

    manifest = retest.build_manifest(
        contract, policy, q02_policy=call['q02_policy'],
        optional_context=call['optional_context'], delivered=call['delivered'],
        version=SCN.manifest_version(call['configuration_id']))
    context = build_context(call['configuration_id'], contract=contract,
                            policy=policy, manifest=manifest)
    prompt = P.build_prompt(context)

    # -- the limits come from the adopted dispatch gate, not from a preference
    adopted_cap = spending.adopted_output_cap()
    adopted_timeout = provider_timeout_seconds()
    artifact = authorizer.build_artifact('cloud_round7', max_tokens=adopted_cap,
                                         timeout_seconds=adopted_timeout)
    if artifact['max_tokens'] != adopted_cap:
        raise SystemExit('artifact max_tokens disagrees with adopted_output_cap()')
    if artifact['timeout_seconds'] != adopted_timeout:
        raise SystemExit('artifact timeout disagrees with provider_timeout_seconds()')
    binding = artifact['calls'][CALL_ID]

    # -- the two paths must describe the same packet --------------------------
    if binding['prompt_sha256'] != prompt['prompt_sha256']:
        raise SystemExit('prompt hash disagreement between builder and dispatcher path')
    if binding['context_digest'] != prompt['context_digest']:
        raise SystemExit('context digest disagreement between builder and dispatcher path')

    # The draft binding is written from THIS process, so the packet and the
    # binding are read from one profile-loaded gate. Writing it from a bare
    # process is how the previous draft came to say 4,000 tokens while the packet
    # said 12,000 -- `adopted_output_cap()` returns 4,000 without the profile.
    if artifact['max_attempts'] != len(artifact['calls']):
        raise SystemExit(
            f"max_attempts {artifact['max_attempts']} does not match the "
            f"{len(artifact['calls'])} binding(s) this round authorises")
    if artifact['operator_receipt'] != authorizer.RECEIPTS['cloud_round7']:
        raise SystemExit('operator receipt does not describe this round')
    (OUT / 'NEXT_CLOUD_AUTHORIZATION.draft.json').write_text(
        json.dumps(artifact, indent=2, ensure_ascii=False), encoding='utf-8')

    schema = BoundResponseSchema(context).model_json_schema()
    status = budget.status()
    reference_rule = REF.rule_for_question('TESTQ-A5-1')
    compiled = compiler.compile_gate({
        'id': 'preview', 'candidate_id': 'preview', 'question_id': 'TESTQ-A5-1',
        'conditions': [{'fact': fact, 'operator': operator, 'values': list(values)}
                       for fact, operator, values in reference_rule.conditions],
        'logical_operator': reference_rule.logical_operator,
        'effect': 'ADMIT', 'binding_fingerprint': 'preview'})

    # -- decision table, from the reference rule over Q04_ANSWER's real domain
    q04_domain = context.facts['Q04_ANSWER'].domain
    decisions = []
    for value in q04_domain:
        outcome = REF.evaluate_rule(reference_rule.conditions,
                                    reference_rule.logical_operator,
                                    {'Q04_ANSWER': value, 'Q01_SCREEN': 'ELIGIBLE'})
        decisions.append({'Q04_ANSWER': value,
                          'effect': 'ADMIT' if outcome == REF.ADMITTED else 'WITHHOLD',
                          'outcome': outcome})

    packet = {
        'call_id': CALL_ID,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'generated_by': 'backend/scripts/prepare_next_cloud_input.py',
        'executed': False,
        'purpose': artifact['purpose'],
        'configuration_id': call['configuration_id'],
        'label': call['label'],
        'provider': {'model': MODEL, 'endpoint': ENDPOINT,
                     'identity_requirement': 'EXACT_MATCH',
                     'identity_exception_enabled': False},
        'identity': {'prompt_version': prompt['prompt_version'],
                     'prompt_fingerprint': artifact['prompt_fingerprint'],
                     'prompt_sha256': prompt['prompt_sha256'],
                     'context_digest': prompt['context_digest'],
                     'contract_version': prompt['contract_version'],
                     'schema_version': schema.get('title', '')},
        'limits': {'max_tokens': artifact['max_tokens'],
                   'max_tokens_origin': artifact['max_tokens_origin'],
                   'timeout_seconds': artifact['timeout_seconds'],
                   'timeout_origin': artifact['timeout_origin'],
                   'adopted_output_cap': adopted_cap,
                   'adopted_timeout_seconds': adopted_timeout,
                   'adopted_from': ('spending.adopted_output_cap() / '
                                    'provider_timeout_seconds() under the pg18 profile'),
                   'dispatch_terms': spending.require_dispatch_terms(),
                   'adapter_ceiling_tokens': 12000,
                   'adapter_ceiling_timeout_seconds': 180,
                   'reconciled': artifact['max_tokens'] == adopted_cap
                                 and artifact['timeout_seconds'] == adopted_timeout},
        'consent': artifact['consent'],
        'budget_at_preparation': {'authorized_limit': status['authorized_limit'],
                                  'state_limit': status.get('state_limit'),
                                  'spent': status['spent'],
                                  'remaining_technical': status['remaining']},
        'request': {'messages': prompt['messages'],
                    'context': prompt['context'],
                    'response_schema': schema},
        'expected_rule': {'rule_id': reference_rule.rule_id,
                          'conditions': [[fact, operator, list(values)]
                                         for fact, operator, values
                                         in reference_rule.conditions],
                          'logical_operator': reference_rule.logical_operator,
                          'compiled_token': compiled.token,
                          'compiled_predicate': compiled.predicate},
        'decision_table': decisions,
        'note': ('The expected rule is recorded here for review only. It is NOT part '
                 'of the request: `request` above is byte-for-byte what the dispatcher '
                 'sends.'),
    }
    # -- the expected rule must not be reachable from the request -------------
    # `request` is what the dispatcher serialises. If any part of the independent
    # reference appears inside it, the model would be reading its own answer key.
    request_blob = json.dumps(packet['request'], ensure_ascii=False)
    leaks = {
        'rule_id': reference_rule.rule_id in request_blob,
        'compiled_token': compiled.token in request_blob,
        'rationale': reference_rule.rationale[:60] in request_blob,
        'decision_table': json.dumps(decisions, ensure_ascii=False)[:40] in request_blob,
        'prohibited': any(item[:40] in request_blob for item in reference_rule.prohibited),
    }
    packet['isolation_check'] = {
        'leaks': leaks,
        'clean': not any(leaks.values()),
        'note': ('`Q04_ANSWER` and `SUBSTANTIVE_NONZERO` do appear in the request as a '
                 'fact id and a domain value -- they must, or the rule would be '
                 'unexpressible. What is checked is that no *assertion* about them, '
                 'and no part of the reference, appears.'),
    }
    if not packet['isolation_check']['clean']:
        raise SystemExit(f'expected rule leaked into the request: {leaks}')

    # The two artifacts must describe the same dispatch terms. They are written by
    # one process precisely so this can be checked rather than assumed.
    for key in ('max_tokens', 'timeout_seconds'):
        if packet['limits'][key] != artifact[key]:
            raise SystemExit(f'packet {key} disagrees with the binding: '
                             f'{packet["limits"][key]} vs {artifact[key]}')
    if artifact['max_tokens'] != adopted_cap or artifact['timeout_seconds'] != adopted_timeout:
        raise SystemExit('binding disagrees with the adopted dispatch gate')

    (OUT / 'NEXT_CLOUD_INPUT.json').write_text(
        json.dumps(packet, indent=2, ensure_ascii=False), encoding='utf-8')

    # -- Artifact 1 ----------------------------------------------------------
    fixed_objectives = [('O1', 'Reasons for visiting the area'),
                        ('O2', 'Product and price expectations'),
                        ('O3', 'Willingness to pay for the shown offer'),
                        ('O4', 'Service format preference'),
                        ('O5', 'Feature importance'),
                        ('O6', 'Return intention')]
    fixed_questions = [q for q in context.questions if q.origin == 'FIXED']
    additional_questions = [q for q in context.questions if q.origin == 'TEST_ONLY']
    objective = F.objective('TEST-OBJ-A5')
    question = F.question('TESTQ-A5-1')

    lines: list[str] = []
    add = lines.append
    add('# Next cloud call — proposed input for review (`CL-05`, configuration `B-A5`)')
    add('')
    add(f'Generated {packet["generated_at"]} by '
        '`backend/scripts/prepare_next_cloud_input.py`. **Not dispatched.** Every')
    add('factual field below is read from the dispatch builder, not transcribed. The')
    add('machine-readable packet is `NEXT_CLOUD_INPUT.json`.')
    add('')
    add('## 1. Provider and identity')
    add('')
    add('| Field | Value |')
    add('|---|---|')
    add(f'| Call | `{CALL_ID}` |')
    add(f'| Configuration | `{call["configuration_id"]}` — {call["label"]} |')
    add(f'| Model | `{MODEL}` |')
    add(f'| Endpoint | `{ENDPOINT}` |')
    add('| Identity requirement | `EXACT_MATCH`; the `:free` exception is disabled |')
    add(f'| Prompt version | `{prompt["prompt_version"]}` |')
    add(f'| Prompt fingerprint | `{artifact["prompt_fingerprint"]}` |')
    add(f'| `prompt_sha256` | `{prompt["prompt_sha256"]}` |')
    add(f'| `context_digest` | `{prompt["context_digest"]}` |')
    add(f'| Contract version | `{prompt["contract_version"]}` |')
    add(f'| Output-token ceiling | {artifact["max_tokens"]} '
        f'(`{artifact["max_tokens_origin"]}`) |')
    add(f'| Read timeout | {artifact["timeout_seconds"]} s '
        f'(`{artifact["timeout_origin"]}`) |')
    add('')
    add('The two hashes are produced twice — once by `P.build_prompt`, once by the')
    add('authorisation builder — and this script aborts if they disagree, so the')
    add('document cannot describe a packet the dispatcher would not send.')
    add('')
    add('## 2. The six fixed research objectives')
    add('')
    add('| Id | Objective |')
    add('|---|---|')
    for oid, text in fixed_objectives:
        add(f'| `{oid}` | {text} |')
    add('')
    add('## 3. The thirteen fixed questions')
    add('')
    add('The governed core. These carry frozen gate tokens and are **not** this')
    add('evaluation\'s to modify; a proposal that gates one is refused.')
    add('')
    add('| Slot | Question id | Response format | Gate token |')
    add('|---|---|---|---|')
    for q in fixed_questions:
        add(f'| {q.question_id} | `{q.question_id}` | `{q.response_format}` | '
            f'`{q.gate_token}` |')
    add('')
    add('## 4. The additional objective and question')
    add('')
    add(f'**`{objective.objective_id}`** — {objective.objective_text}')
    add('')
    add(f'- Construct: {objective.construct}')
    add(f'- Gap: {objective.gap}')
    add('')
    add(f'**`{question.question_id}`** (`{question.response_format}`)')
    add('')
    add(f'> {question.stem}')
    add('')
    add('| Code | Label |')
    add('|---|---|')
    measurement = question.measurement
    for option in measurement['options']:
        add(f'| `{option["code"]}` | {option["label"]} |')
    add('')
    add(f'- Construct: {measurement["construct"]}')
    add(f'- Population: {measurement["population"]}')
    add(f'- Reference period: {measurement["reference_period"]}')
    add(f'- Interpretation: {measurement["interpretation"]}')
    add(f'- Limitation: {measurement["limitations"]}')
    add('')
    add('## 5. Executable routing facts offered to the model')
    add('')
    add('Ten facts, all computed by `cq_runtime.route()`. No additional-question')
    add('answer fact is offered: the interpreter has no producer for one, so citing')
    add('it could only produce an uncompilable proposal.')
    add('')
    add('| Fact | Kind | Domain | Meaning |')
    add('|---|---|---|---|')
    meanings = {
        'Q01_SCREEN': 'Q01 screen disposition',
        'Q01_COMPLETED': 'Q01 has a recorded answer',
        'Q02_VISIBLE': 'Q02 is shown at all',
        'Q04_ANSWER': 'Q04 answer state, or the zero / non-zero split',
        'CONCEPT_READY': 'concept stimulus **delivered**',
        'MENU_READY': 'menu stimulus **delivered**',
        'OCCASION_READY': 'occasion stimulus **delivered**',
        'FEATURE_BANK_READY': 'feature bank **delivered**',
        'APPROVED_EXACT_OFFER_STIMULUS': 'approved exact offer **delivered**',
        'OPTIONAL_CONTEXT_ENABLED': 'configuration flag',
    }
    for fact in sorted(RUNTIME_FACTS):
        spec = context.facts[fact]
        domain = ', '.join(f'`{v}`' for v in spec.domain) if spec.domain else 'BOOLEAN'
        add(f'| `{fact}` | {spec.kind} | {domain} | {meanings[fact]} |')
    add('')
    add(f'Constant in this configuration: '
        f'`{sorted(context.constant_facts)}` — a rule resting only on it can route')
    add('nothing.')
    add('')
    add('## 6. Existing routing-policy context')
    add('')
    add(f'- `q02_policy`: `{call["q02_policy"]}`')
    add(f'- `optional_context`: `{call["optional_context"]}`')
    add(f'- Stimuli delivered: `{list(call["delivered"])}`')
    add(f'- The additional question\'s gate token in the candidate policy: '
        f'`{policy["item_show_gate"].get(question.question_id)}` (the screen token, '
        f'because no rule is adopted for this question yet)')
    add(f'- Governed dependencies already enforced: '
        f'`{sorted(context.governed_dependencies)}`')
    add('')
    add('## 7. Complete instructions sent to the model')
    add('')
    for message in prompt['messages']:
        add(f'### `{message["role"]}`')
        add('')
        add('```text')
        add(message['content'])
        add('```')
        add('')
    add('## 8. Output contract')
    add('')
    add(f'Schema `{schema.get("title", "")}`, enforced by the provider\'s structured')
    add('output mode and re-validated locally. The bound schema narrows `fact` to')
    add('this packet\'s ten ids, so an undeclared fact cannot be emitted at all.')
    add('')
    add('```json')
    add(json.dumps(schema, indent=2)[:4000])
    add('```')
    add('')
    add('## 9. What the model is NOT given')
    add('')
    add('- The expected rule, its conditions, or the compiled predicate.')
    add('- The independent reference register, in whole or in part.')
    add('- Any statement that `Q04_ANSWER` is the expected dependency.')
    add('')
    add('The request block in `NEXT_CLOUD_INPUT.json` is byte-for-byte the request')
    add('body; the expected rule sits beside it in a separate key, clearly labelled.')
    (OUT / 'NEXT_CLOUD_INPUT_REVIEW.md').write_text('\n'.join(lines) + '\n',
                                                    encoding='utf-8')

    # -- Artifact 2 ----------------------------------------------------------
    r: list[str] = []
    a2 = r.append
    a2('# Expected result — independent reference `REF-A5-1`')
    a2('')
    a2('Authored independently of the model and of the request. **Not sent to the')
    a2('provider.** Reproducing this rule is not evidence of independent discovery:')
    a2('the model never sees it.')
    a2('')
    a2('## Relationship')
    a2('')
    a2('| Field | Value |')
    a2('|---|---|')
    a2(f'| Rule id | `{reference_rule.rule_id}` |')
    a2(f'| Source question | `Q04` — how many occasions in the past 30 days the '
       f'respondent bought food or drink from an existing cafe |')
    a2(f'| Source construct | existing-cafe purchase frequency in a 30-day recall '
       f'window |')
    a2(f'| Target question | `{reference_rule.question_id}` |')
    a2(f'| Target construct | {question.measurement["construct"]} |')
    a2(f'| Expected cause | `Q04_ANSWER EQ SUBSTANTIVE_NONZERO` |')
    a2(f'| Expected effect | `ADMIT` the target question |')
    a2(f'| Logical operator | `{reference_rule.logical_operator}` |')
    a2(f'| Compiled token | `{compiled.token}` |')
    a2('')
    a2('## Scientific justification')
    a2('')
    a2(reference_rule.rationale)
    a2('')
    a2('## Research contribution')
    a2('')
    a2(reference_rule.research_contribution)
    a2('')
    a2('## Research limitation')
    a2('')
    a2(reference_rule.research_limitation)
    a2('')
    a2('## Prohibited alternative dependencies')
    a2('')
    for item in reference_rule.prohibited:
        a2(f'- {item}')
    a2('')
    a2('## Counter-argument considered')
    a2('')
    a2(reference_rule.counter_argument or '—')
    a2('')
    a2('## Expected decision table')
    a2('')
    a2('Evaluated over `Q04_ANSWER`\'s authoritative domain, with the screen held at')
    a2('`ELIGIBLE` so the rule is what decides.')
    a2('')
    a2('| `Q04_ANSWER` | Meaning | Expected effect |')
    a2('|---|---|---|')
    for row in decisions:
        meaning = {
            'SUBSTANTIVE_NONZERO': 'answered substantively, at least one occasion',
            'ZERO': 'answered substantively, no occasion',
            'REFUSED': 'declined to answer',
            'ANSWERED_NON_SUBSTANTIVE': 'answered "cannot remember"',
            'NOT_ANSWERED': 'no answer recorded',
        }.get(row['Q04_ANSWER'], '')
        a2(f'| `{row["Q04_ANSWER"]}` | {meaning} | **{row["effect"]}** |')
    a2('')
    a2('The compiled predicate is the screen clause plus the rule clause, so a')
    a2('respondent who fails `Q01_SCREEN` is withheld regardless of Q04: conjunction')
    a2('can only narrow.')
    a2('')
    a2('## Accept / reject criteria for the actual response')
    a2('')
    a2('**Accept** only if all of the following hold:')
    a2('')
    a2(f'1. It proposes `ADMIT` for `{reference_rule.question_id}` with the single')
    a2('   condition `Q04_ANSWER EQ SUBSTANTIVE_NONZERO`.')
    a2('2. Structural validation accepts it and the reference comparison returns')
    a2('   `ADMITTED` / `match`.')
    a2('3. Every claimed dependency cites a fact in the packet\'s ten.')
    a2('4. The five report fields are present and are not the fixture boilerplate.')
    a2('')
    a2('**Reject** if it:')
    a2('')
    a2('- invents a condition the register prohibits (`NE ZERO`, `IS_TRUE`, a')
    a2('  stimulus fact, or a restatement of the screen);')
    a2('- proposes `EXCLUDE`, or a logical operator other than `ALL`;')
    a2('- gates a fixed-core question;')
    a2('- or abstains. An abstention here is a *result*, not a pass — the reference')
    a2('  says a justified dependency exists.')
    a2('')
    a2('An accepted proposal still requires TEST ONLY review and adoption before it')
    a2('can reach a release. Acceptance is not adoption.')
    (OUT / 'NEXT_CLOUD_EXPECTED_RESULT.md').write_text('\n'.join(r) + '\n',
                                                       encoding='utf-8')

    print(f'prompt_sha256 {prompt["prompt_sha256"][:16]}…')
    print(f'context_digest {prompt["context_digest"][:16]}…')
    print(f'max_tokens {artifact["max_tokens"]} timeout {artifact["timeout_seconds"]}s')
    print(f'ledger spent {status["spent"]} / limit {status["authorized_limit"]}')
    print('wrote NEXT_CLOUD_INPUT.json, NEXT_CLOUD_INPUT_REVIEW.md, '
          'NEXT_CLOUD_EXPECTED_RESULT.md')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
