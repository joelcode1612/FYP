#!/usr/bin/env python3
"""Round 1: the four authorised routing-design cloud calls, and nothing else.

Two modes, deliberately separate:

    --authorize   write the execution-authorization artifact from the identities
                  the real contexts produce. Writes no other file, opens no
                  socket.
    --run         verify all six gates, claim four budget slots, dispatch the
                  four baseline calls, and record one JSON per call.

Why the two modes are separate
------------------------------
An authorization is a statement about a *specific* packet. If the same process
computed the identity and then approved it, the approval would be a tautology.
Splitting them means the artifact on disk can be read, diffed and refused before
any money is spent, and the run can then prove it dispatched only what the
artifact named.

What is recorded per call
-------------------------
The prompt identity (registry fingerprint *and* the per-call body hash), the
model requested and returned, the wire request hash, the provider receipt, the
raw content, the parsed candidates, per-candidate structural validation, the
set-level structural evaluation, the reference comparison, and the latency.

What is deliberately not done
-----------------------------
* No retry. A refusal consumes its slot, exactly as the ledger would.
* No adoption, publication or fielding. Every card says
  ``PRETEST_CANDIDATE_NOT_ADOPTED``.
* No revision of the prompt. If a call scores badly, that is the result; a
  corrected prompt would be a new version and a new round.

Usage (from the repo root):
    backend/.venv/Scripts/python.exe backend/scripts/run_routing_design_round1.py --authorize
    backend/.venv/Scripts/python.exe backend/scripts/run_routing_design_round1.py --run
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.core.config import settings  # noqa: E402
from sitewise.project1 import ai_processing_consent as consent  # noqa: E402
from sitewise.project1.ai_processing_consent import verify_rd_consent  # noqa: E402
from sitewise.project1 import budget  # noqa: E402
from sitewise.project1 import routing_design_prompt as P  # noqa: E402
from sitewise.project1 import routing_design_fixtures as FIX  # noqa: E402
from sitewise.project1 import routing_design_reference as REF  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.project1.contracts import WorkflowHeld, digest  # noqa: E402
from sitewise.project1.disclosure import (  # noqa: E402
    RD_PROMPT_VERSION, RD_PURPOSE, RD_SCHEMA_VERSION,
    SyntheticRoutingDesignAuthorization, SyntheticRoutingDesignDisclosure,
)
from sitewise.project1.prompts import PROMPTS  # noqa: E402
from sitewise.project1.provider import ENDPOINT, MODEL, TokenHarbor  # noqa: E402
from sitewise.project1.routing_design_context import build_context  # noqa: E402
from sitewise.project1.routing_design_cloud import (  # noqa: E402
    RoutingDesignDispatcher, load_authorization, read_evidence,
)
from sitewise.project1.routing_design_contract import (  # noqa: E402
    RoutingDesignResponse, evaluate_candidates, project_design_card,
    validate_design_candidate,
)

OUT_DIR = ROOT / 'deliverables' / 'adaptive_llm_design_20261129' / 'cloud_round1'
ARTIFACT = BACKEND / 'var' / 'routing_design_authorization.json'
RECEIPT = 'OWNER-DIRECTION-2026-11-29-CONTROLLED-CLOUD-ROUTING-DESIGN-EVALUATION'
RUN_ID = 'rd-round1-20261129'
TIMEOUT_SECONDS = 120
PROMPT_KEY = 'ROUTING_DESIGN'

#: Conservative floor for the gate that pairs an output ceiling with a read
#: timeout. The provider sustained roughly 157 tokens/second on R4-01; this floor
#: is well under half that, so the gate only refuses pairings that cannot finish.
MIN_THROUGHPUT_TOKENS_PER_SEC = 100

#: Which call set this invocation builds. Set by ``_configure``; round 4 is the
#: only round that uses ``ROUND4_CALLS``.
CALLS = SCN.BASELINE_CALLS


def _configure(round_name: str) -> None:
    """Point the module at one round's records and its own authorization.

    Each round keeps its own artifact rather than overwriting the previous one:
    an authorization that named ``AR-LT-PROMPT-1`` must remain readable after
    ``AR-LT-PROMPT-3`` exists, or the earlier evidence can no longer be checked
    against the authority it was issued under.
    """
    global OUT_DIR, ARTIFACT, RUN_ID, CALLS
    OUT_DIR = ROOT / 'deliverables' / 'adaptive_llm_design_20261129' / round_name
    ARTIFACT = BACKEND / 'var' / f'{round_name}_authorization.json'
    RUN_ID = f'{round_name}-20261129'
    CALLS = (SCN.ROUND4_CALLS if round_name.startswith('cloud_round4')
             else SCN.BASELINE_CALLS)


# ---------------------------------------------------------------------------
# Contexts
# ---------------------------------------------------------------------------

def _load_retest():
    spec = importlib.util.spec_from_file_location(
        '_retest18', BACKEND / 'scripts' / 'adaptive_routing_retest.py')
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def build_all(call_ids=None):
    """The contexts this round will send, each with the packet and prompt.

    ``call_ids`` restricts the build to the calls an artifact names. A
    re-authorization of a partly spent round names only the calls that remain
    (R4-01 was dispatched and cannot be repeated), so building the full round
    table would put a packet in front of the gates that no artifact approved —
    which the ``packet_binding`` gate would then correctly refuse.

    The manifest version is keyed by **configuration**, not by call, so the
    repeatability call in R4-04 produces a byte-identical context digest to the
    call it repeats. Keying it by call id would have made the two packets differ
    for a reason that has nothing to do with the model, and the repeat would
    then be measuring the version string.
    """
    retest = _load_retest()
    contract, contract_sha, _nbytes, _spec, _cand_policy, policy = retest.load_inputs()
    selected = CALLS
    if call_ids is not None:
        wanted = set(call_ids)
        unknown = sorted(wanted - {c['call_id'] for c in CALLS})
        if unknown:
            raise SystemExit(f'{unknown} are not calls of this round')
        selected = tuple(c for c in CALLS if c['call_id'] in wanted)
    built = []
    for call in selected:
        manifest = retest.build_manifest(
            contract, policy, q02_policy=call['q02_policy'],
            optional_context=call['optional_context'], delivered=call['delivered'],
            version=SCN.manifest_version(call['configuration_id']))
        context = build_context(call['configuration_id'], contract=contract,
                                policy=policy, manifest=manifest)
        path = retest.run_path(manifest, policy, call['answers'],
                               SCN.manifest_version(call['configuration_id']))
        facts = dict(path['steps'][-1]['facts_final'])
        for question in context.questions:
            if question.origin == 'TEST_ONLY':
                facts.setdefault(f'{question.question_id}_ANSWER', 'NOT_ANSWERED')
        packet = P._context_payload(context)
        prompt = P.build_prompt(context)
        # The packet is taken from the prompt, not rebuilt here. ``build_prompt``
        # hashes its own payload into ``prompt_sha256``; a second call to
        # ``_context_payload`` would produce a second dict that is equal today and
        # could silently stop being equal later — and the authorization binds the
        # hash of one while the disclosure reads the other.
        assert prompt['context'] == packet, 'prompt payload drifted from _context_payload'
        built.append({'call': call, 'context': context, 'packet': prompt['context'],
                      'prompt': prompt, 'facts': facts})
    return built, contract_sha


# ---------------------------------------------------------------------------
# Authorization artifact
# ---------------------------------------------------------------------------

def authorize() -> int:
    """Refuse: issuing authority lives in exactly one script.

    This module used to be able to write an authorization artifact as well as
    spend one, and its artifact shape had drifted from the one the dispatcher
    reads (a list of calls rather than a mapping, no consent block, no owner).
    Two authorizers is the same defect as two executors: whichever one ran last
    decided what authority meant. ``scripts/authorize_routing_design.py`` is the
    single issuer; this script only spends what that one wrote.
    """
    print('Issuing authority is not handled here. Run:\n'
          '  backend/.venv/Scripts/python.exe backend/scripts/authorize_routing_design.py '
          '--round <round>')
    return 2


# ---------------------------------------------------------------------------
# Pre-dispatch gates
# ---------------------------------------------------------------------------

def verify_gates(built: list[dict], artifact: dict,
                 targets: list[dict] | None = None) -> dict:
    """Eight gates, each evaluated from the artifact on disk and the packets this
    run would actually send.

    Why this is not a call to ``RoutingDesignDispatcher.verify``
    ------------------------------------------------------------
    The dispatcher is the executor; it verifies one call immediately before that
    call's socket. A pre-dispatch gate has a different job: it must prove, *before
    any attempt is reserved*, that the authorization on disk and the packets this
    process built are the same packets — and that no call has already been spent.
    The interesting check is therefore the **cross-derivation**: the artifact's
    digests were computed by ``authorize_routing_design.py`` and these packets
    were built by ``build_all()``. If both derivations agree, the authorization
    names what would be sent. If they disagree, the two scripts have drifted
    again, which is exactly the defect that would have refused all four calls
    with ``RD_CALL_CONTEXT_MISMATCH`` on the last round.

    State convention: ``OPEN`` means the gate found nothing to refuse;
    ``BLOCKED`` means it did, and the run must not proceed. ``run()`` treats any
    non-``OPEN`` state as a refusal, so a gate that raises is reported as
    ``BLOCKED`` rather than crashing the check.

    ``built`` and ``targets`` are deliberately different when a single call is
    dispatched. Packet identity and disclosure are properties of a *packet*, so
    every authorized packet is checked. Whether a call has already been recorded
    and whether the budget covers the dispatch are properties of *this act*, so
    they are checked against ``targets`` only — otherwise dispatching R4-04 alone
    would be refused because R4-03, already spent, is also authorized.
    """
    gates: dict[str, dict] = {}
    if targets is None:
        targets = built

    def record(name: str, ok: bool, **detail) -> None:
        gates[name] = {'state': 'OPEN' if ok else 'BLOCKED', **detail}

    # -- 1. Authorization artifact, read from disk -------------------------
    # The in-memory ``artifact`` is what the caller parsed; the file is the
    # authority. Re-reading catches a half-written or hand-edited file that the
    # caller's copy would hide.
    try:
        on_disk = load_authorization(ARTIFACT)
        record('authorization', True,
               path=str(ARTIFACT.relative_to(ROOT)),
               max_attempts=on_disk['max_attempts'],
               calls_requested=on_disk.get('calls_requested'),
               prompt_version=on_disk['prompt_version'],
               max_tokens=on_disk.get('max_tokens'),
               max_tokens_origin=on_disk.get('max_tokens_origin'),
               timeout_seconds=on_disk.get('timeout_seconds'),
               timeout_origin=on_disk.get('timeout_origin'))
    except Exception as exc:  # noqa: BLE001 - the code is the finding
        record('authorization', False, code=str(exc) or type(exc).__name__)
        on_disk = None

    auth = on_disk or artifact

    # -- 2. Prompt identity -------------------------------------------------
    # A registered key with the wrong instruction is the failure a version
    # string alone misses, so both are checked against the registry.
    if 'ROUTING_DESIGN' not in PROMPTS:
        record('prompt_identity', False, code='PROMPT_KEY_NOT_REGISTERED')
    else:
        entry = PROMPTS['ROUTING_DESIGN']
        mismatches = []
        if entry.version != auth.get('prompt_version'):
            mismatches.append(f"registry version {entry.version} != "
                              f"artifact {auth.get('prompt_version')}")
        if entry.fingerprint != auth.get('prompt_fingerprint'):
            mismatches.append(f"registry fingerprint {entry.fingerprint[:16]} != "
                              f"artifact {str(auth.get('prompt_fingerprint'))[:16]}")
        for b in built:
            body = b['prompt']
            if body.get('prompt_version') != entry.version:
                mismatches.append(f"{b['call']['call_id']} body carries "
                                  f"{body.get('prompt_version')}")
        record('prompt_identity', not mismatches,
               version=entry.version, fingerprint=entry.fingerprint,
               mismatches=mismatches)

    # -- 3. Consent block ---------------------------------------------------
    # Recomputed digest, not a stored one: a block whose terms were edited
    # fails here rather than at the socket.
    try:
        verified = verify_rd_consent(
            auth['consent'], endpoint=ENDPOINT, model=MODEL,
            owner_id=auth.get('consent_owner_id') or auth.get('actor_id') or '')
        record('consent', True, consent_version=verified.get('contract_version'),
               decision=verified.get('decision'),
               digest=str(verified.get('consent_digest'))[:16])
    except Exception as exc:  # noqa: BLE001
        record('consent', False, code=str(exc) or type(exc).__name__)

    # -- 4. Packet binding: the cross-derivation ---------------------------
    bindings = auth.get('calls') or {}
    target_ids = {b['call']['call_id'] for b in targets}
    problems = []
    for b in built:
        call_id = b['call']['call_id']
        binding = bindings.get(call_id)
        if not isinstance(binding, dict):
            problems.append(f'{call_id}: not named by the artifact')
            continue
        # Consumption is only a refusal for a call about to be dispatched. An
        # already-spent sibling stays in the artifact so its packet can still be
        # verified against the authority it ran under.
        if binding.get('consumed') and call_id in target_ids:
            problems.append(f'{call_id}: binding already consumed '
                            f"at {binding.get('consumed_at')}")
        body = b['prompt']
        if binding.get('context_digest') != body.get('context_digest'):
            problems.append(
                f"{call_id}: artifact approved {str(binding.get('context_digest'))[:12]} "
                f"but this run built {str(body.get('context_digest'))[:12]}")
        if binding.get('prompt_sha256') != body.get('prompt_sha256'):
            problems.append(
                f"{call_id}: artifact approved body "
                f"{str(binding.get('prompt_sha256'))[:12]} but this run built "
                f"{str(body.get('prompt_sha256'))[:12]}")
        if binding.get('configuration_id') != b['call']['configuration_id']:
            problems.append(f"{call_id}: configuration "
                            f"{binding.get('configuration_id')} != "
                            f"{b['call']['configuration_id']}")
    # An authorized call this run will not dispatch is a mismatch too: the
    # artifact would then describe a packet that is never sent.
    unused = sorted(set(bindings) - {b['call']['call_id'] for b in built})
    if unused:
        problems.append(f'authorized but not built: {unused}')
    record('packet_binding', not problems, problems=problems,
           calls=len(built), authorized=len(bindings))

    # -- 5. Disclosure ------------------------------------------------------
    # The real predicate, per packet. This is the check that would refuse a
    # packet whose schema, purpose or receipt is not the one this stage
    # authorises — the same call the socket path makes.
    problems = []
    for b in built:
        call_id = b['call']['call_id']
        try:
            disclosure = SyntheticRoutingDesignDisclosure(
                SyntheticRoutingDesignAuthorization(
                    run_id=call_id,
                    source_fingerprint=b['prompt']['context_digest'],
                    operator_receipt=auth.get('operator_receipt', ''),
                    max_attempts=1))
            disclosure.require_current('ROUTING_DESIGN', b['packet'],
                                       ENDPOINT, MODEL)
        except Exception as exc:  # noqa: BLE001
            problems.append(f'{call_id}: {exc}')
    record('disclosure', not problems, problems=problems,
           schema_version=RD_SCHEMA_VERSION)

    # -- 6. No call already recorded ---------------------------------------
    # Durable duplicate handling. The artifact's ``consumed`` flag is written
    # after the reservation, so a crash between the two leaves it unset while an
    # evidence row exists. Checking the record closes that window — it is the
    # check that would have stopped the second batch of four calls.
    try:
        already = {row.get('call_id') for row in read_evidence(OUT_DIR / 'evidence.jsonl')}
        clashes = sorted(already & {b['call']['call_id'] for b in targets})
        record('not_already_recorded', not clashes, recorded=clashes,
               evidence_rows=len(already))
    except Exception as exc:  # noqa: BLE001
        record('not_already_recorded', False, code=type(exc).__name__)

    # -- 7. Output budget: the ceiling must fit inside the timeout -----------
    # The two were authorized separately and R4-02 spent an attempt proving why
    # that is wrong: approved at 12,000 tokens, dispatched under a 30-second read
    # timeout, timed out with an unknown outcome. ``MIN_THROUGHPUT_TOKENS_PER_SEC``
    # is deliberately far below the rate this provider was observed to sustain
    # (~157 tokens/second on R4-01), so the gate refuses only a pairing that
    # cannot plausibly finish, never one that is merely tight.
    try:
        ceiling = auth.get('max_tokens')
        timeout = auth.get('timeout_seconds')
        if ceiling is None:
            record('output_budget', True, note='deployment default ceiling in use',
                   ceiling=ceiling, timeout=timeout)
        else:
            needed = ceiling / MIN_THROUGHPUT_TOKENS_PER_SEC
            if timeout is None:
                # A ceiling above the deployment default with no authorized
                # timeout is the exact R4-02 shape.
                from sitewise.core.config import provider_timeout_seconds
                timeout = provider_timeout_seconds()
                origin = 'DEPLOYMENT_DEFAULT'
            else:
                origin = 'AUTHORIZATION'
            record('output_budget', timeout >= needed,
                   ceiling=ceiling, timeout=timeout, timeout_origin=origin,
                   seconds_needed_at_floor=round(needed, 1),
                   floor_tokens_per_second=MIN_THROUGHPUT_TOKENS_PER_SEC)
    except Exception as exc:  # noqa: BLE001
        record('output_budget', False, code=type(exc).__name__)

    # -- 8. Budget ----------------------------------------------------------    # Compared against what this run will actually dispatch, not against the
    # artifact's cap: a cap of four is not permission to spend four if three
    # remain.
    try:
        status = budget.status()
        needed = len(targets)
        record('budget', status['remaining'] >= needed,
               spent=status['spent'], limit=status['authorized_limit'],
               remaining=status['remaining'], needed=needed)
    except Exception as exc:  # noqa: BLE001
        record('budget', False, code=type(exc).__name__)

    return gates


def run(only: str | None = None) -> int:
    """Dispatch every authorised call, sequentially, through the one executor.

    There is deliberately no reservation loop here. The dispatcher reserves one
    slot immediately before that call's socket, keyed by a durable request id, so
    two processes running this script cannot book the same call twice and a crash
    cannot refund an attempt already made. The previous version claimed all four
    slots up front and had no request identity, which is how four authorised
    calls became eight real ones on 2026-11-29.

    ``only`` dispatches a single call while still *building and verifying all
    four*. That combination is deliberate: the gates stay at full strictness
    (every authorized binding is checked against a real packet, so a drift in any
    of them is caught before any socket opens), but at most one attempt is spent
    per invocation. It is what makes the directive's "evaluate each response
    before proceeding" a property of the process rather than a promise about the
    operator's attention.
    """
    if not ARTIFACT.exists():
        print(f'{ARTIFACT.relative_to(ROOT)} is absent; run --authorize first.')
        return 2
    artifact = json.loads(ARTIFACT.read_text(encoding='utf-8'))
    # Build only what the artifact names. A re-issued round names the calls that
    # remain, so the round table and the artifact can legitimately differ; the
    # gates then check exactly the packets that could be spent.
    authorized_ids = sorted((artifact.get('calls') or {}).keys())
    built, _contract_sha = build_all(authorized_ids or None)

    if only is not None:
        targets = [b for b in built if b['call']['call_id'] == only]
        if not targets:
            print(f'{only} is not one of this round\'s calls: '
                  f'{[b["call"]["call_id"] for b in built]}')
            return 2
    else:
        targets = built

    gates = verify_gates(built, artifact, targets=targets)
    closed = [k for k, v in gates.items() if v['state'] != 'OPEN']
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / 'gates.json').write_text(
        json.dumps({'checked_at': datetime.now(timezone.utc).isoformat(),
                    'gates': gates, 'closed': closed}, indent=1,
                   ensure_ascii=False), encoding='utf-8')
    if closed:
        print(f'REFUSED before dispatch: {closed}')
        for name in closed:
            print(json.dumps(gates[name], indent=1, default=str)[:900])
        return 3

    authorization = load_authorization(ARTIFACT)
    dispatcher = RoutingDesignDispatcher(
        authorization=authorization, authorization_path=ARTIFACT,
        evidence_path=OUT_DIR / 'evidence.jsonl')

    summary = []
    for b in targets:
        call = b['call']
        record = dispatcher.dispatch(call['call_id'], context=b['context'],
                                     prompt_body=b['prompt'], facts=b['facts'])
        (OUT_DIR / f"{call['call_id']}.json").write_text(
            json.dumps(record, indent=1, ensure_ascii=False, default=str),
            encoding='utf-8')
        execution = record.get('provider_execution') or {}
        validation = record.get('validation') or {}
        level = record.get('set_level') or {}
        summary.append({
            'call_id': call['call_id'],
            'configuration_id': call['configuration_id'],
            'returned_model': execution.get('model_returned'),
            'identity_verified': execution.get('identity_verified'),
            'http_status': execution.get('http_status'),
            'seconds': record.get('seconds'),
            'proposals': level.get('proposals'),
            'abstentions': level.get('abstentions'),
            'admitted': level.get('admitted'),
            'failure': validation.get('code'),
        })
        print(f"  {call['call_id']}  {record.get('seconds')}s  "
              f"status={execution.get('http_status')}  "
              f"proposals={level.get('proposals')}  "
              f"abstentions={level.get('abstentions')}  "
              f"admitted={level.get('admitted')}  {validation.get('code') or ''}")
        # Sequential by construction: this record is written before the next call
        # is made, so a provider failure stops the round instead of being skipped
        # past. No automatic retry, per the directive.
        if validation.get('result') == 'FAIL':
            print(f"  stopping after {call['call_id']}: {validation.get('code')} "
                  "(no automatic retry)")
            break

    # A single-call invocation writes its own summary so it cannot overwrite the
    # record of the calls dispatched before it.
    name = f'summary-{only}.json' if only else 'summary.json'
    (OUT_DIR / name).write_text(
        json.dumps({'generated_at': datetime.now(timezone.utc).isoformat(),
                    'run_id': RUN_ID, 'calls': summary,
                    'budget_after': budget.status()}, indent=1,
                   ensure_ascii=False), encoding='utf-8')
    print(f"wrote {len(summary)} record(s) to {OUT_DIR.relative_to(ROOT)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--authorize', action='store_true')
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--only', default=None,
                        help='dispatch a single call id; all four are still verified')
    parser.add_argument('--round', default='cloud_round1',
                        help='record directory and authorization basename')
    args = parser.parse_args()
    _configure(args.round)
    if args.authorize:
        return authorize()
    if args.run:
        return run(only=args.only)
    parser.print_help()
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
