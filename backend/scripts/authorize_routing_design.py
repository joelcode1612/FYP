#!/usr/bin/env python3
"""Issue the owner's routing-design authorization artifact.

What this does
--------------
1. Rebuilds the four configuration contexts exactly as the pretest harness does,
   so the digests it approves are the digests the runner will send.
2. Builds the dedicated routing-design consent block through
   ``build_rd_consent`` — the same function an interface would call — rather than
   writing the dict by hand.
3. Writes one artifact with a **per-call binding**: four contexts, four digests,
   four prompt hashes. The owner approved four specific packets, not "a routing
   evaluation".
4. Caps the round at ``min(12, budget.remaining)``.

What this does not do
---------------------
It does not dispatch. Issuing authority and spending it are separate acts, and the
runner refuses to start if the artifact is absent — which is what makes the
separation real rather than stylistic.

Usage
-----
    python scripts/authorize_routing_design.py [--out PATH] [--dry-run]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / 'src'))

from sitewise.project1 import budget  # noqa: E402
from sitewise.project1 import routing_design_prompt as P  # noqa: E402
from sitewise.project1 import routing_design_scenarios as SCN  # noqa: E402
from sitewise.core.config import provider_max_tokens, provider_timeout_seconds  # noqa: E402
from sitewise.project1.ai_processing_consent import (  # noqa: E402
    RD_CONSENT_VERSION, RD_PURPOSE as RD_PURPOSE_TEXT, build_rd_consent, rd_disclosure,
)
from sitewise.project1.disclosure import RD_PURPOSE  # noqa: E402
from sitewise.project1.provider import ENDPOINT, MODEL  # noqa: E402
from sitewise.project1.routing_design_cloud import (  # noqa: E402
    MAX_CALLS_THIS_ROUND, RD_AUTHORIZATION_PATH, save_authorization,
)
from sitewise.project1.routing_design_context import build_context  # noqa: E402

#: The owner principal for this evaluation. A stable string rather than a
#: ``public.users`` UUID: this round has no customer assessment, and inventing a
#: user row to hold a synthetic evaluation would put the evaluation inside the
#: customer data model. ``verify_rd_consent`` compares the string, so it is a
#: real binding rather than a label.
OWNER_ID = 'owner:project1-routing-design-evaluation'

#: The receipt recorded in the artifact. It quotes the act that authorised the
#: round so a reader can trace it without the conversation.
#: The owner's receipt, **per round**. A receipt that still says "one call per
#: configuration A/B/C/D" while the artifact binds a single B-A5 call describes a
#: different act from the one being authorised, which is how a reviewer ends up
#: approving one thing and spending another.
RECEIPTS = {
    'cloud_round4': (
        'PROJECT1 owner direction 2026-11-29: authorize controlled cloud LLM '
        'evaluation of adaptive routing design, synthetic assessment data only, '
        'one call per configuration A/B/C/D, no publication, no customer fielding, '
        'no automatic adoption.'),
    'cloud_round7': (
        'PROJECT1 owner direction 2026-11-29 (revision 3): authorize ONE controlled '
        'cloud LLM evaluation of adaptive routing design, configuration B-A5 only '
        '(call CL-05; additional objective TEST-OBJ-A5; question TESTQ-A5-1; '
        'respondent-answer-dependent dependency Q04_ANSWER EQ SUBSTANTIVE_NONZERO), '
        'synthetic assessment data only, one attempt, no retry, no publication, no '
        'customer fielding, no automatic adoption.'),
}
RECEIPT = RECEIPTS['cloud_round4']


def _load_retest():
    path = BACKEND / 'scripts' / 'adaptive_routing_retest.py'
    spec = importlib.util.spec_from_file_location('_retest_auth', path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class _Echo:
    """The owner's echo, as an interface would present it.

    ``build_rd_consent`` compares every field against what it re-derives, so this
    object is what makes the consent block a *decision recorded* rather than a
    dict assembled by the same code that checks it.
    """

    def __init__(self, *, endpoint: str, model: str):
        self.granted = True
        self.disclosure_version = RD_CONSENT_VERSION
        self.provider = 'tokenharbor'
        self.purpose = RD_PURPOSE_TEXT
        self.endpoint = endpoint
        self.model = model


def build_artifact(round_name: str = 'cloud_round4', *,
                   max_tokens: int | None = None,
                   timeout_seconds: int | None = None,
                   call_ids: list[str] | None = None) -> dict:
    retest = _load_retest()
    contract, sha, _nbytes, _spec, _candidate, policy = retest.load_inputs()

    # Round 4 and any successor round that re-authorizes part of it share one
    # call table. The suffix exists because a re-issue must be a *separate*
    # artifact: the earlier one named the ceiling each spent call ran under, and
    # overwriting it would erase the record of what was approved.
    # Each round has its own call table. Round 7 is the single focused
    # respondent-answer-dependent call; it is a separate table rather than an
    # extra entry in BASELINE_CALLS so the historical rounds keep the exact call
    # set they were authorised under.
    if round_name.startswith('cloud_round4'):
        calls_to_authorise = SCN.ROUND4_CALLS
    elif round_name.startswith('cloud_round7'):
        calls_to_authorise = SCN.ROUND7_CALLS
    else:
        calls_to_authorise = SCN.BASELINE_CALLS
    if call_ids:
        known = {c['call_id'] for c in calls_to_authorise}
        unknown = sorted(set(call_ids) - known)
        if unknown:
            raise SystemExit(f'not calls of {round_name}: {unknown}')
        calls_to_authorise = tuple(c for c in calls_to_authorise
                                   if c['call_id'] in set(call_ids))
    calls: dict[str, dict] = {}
    for call in calls_to_authorise:
        manifest = retest.build_manifest(
            contract, policy, q02_policy=call['q02_policy'],
            optional_context=call['optional_context'], delivered=call['delivered'],
            # One convention, shared with the runner. When the two derived this
            # separately, the artifact approved a digest the runner never sent.
            version=SCN.manifest_version(call['configuration_id']))
        context = build_context(call['configuration_id'], contract=contract,
                                policy=policy, manifest=manifest)
        body = P.build_prompt(context)
        calls[call['call_id']] = {
            'configuration_id': call['configuration_id'],
            'label': call['label'],
            'repeat_of': call.get('repeat_of'),
            'context_digest': body['context_digest'],
            'prompt_sha256': body['prompt_sha256'],
            'consumed': False,
        }

    status = budget.status()
    # `max_attempts` is the number of attempts this artifact can actually spend.
    # The round ceiling and the remaining budget are upper bounds; the bindings are
    # the real limit, because each binding can be dispatched once and is then
    # marked consumed. Reporting 12 here for a one-call round would overstate the
    # authority the artifact carries.
    cap = min(MAX_CALLS_THIS_ROUND, int(status['remaining']), len(calls))
    if cap < len(calls):
        raise SystemExit(
            f'only {cap} attempt(s) remain but {len(calls)} calls are requested; '
            'not issuing an artifact that cannot be spent')

    disclosure = rd_disclosure(endpoint=ENDPOINT, model=MODEL)
    consent = build_rd_consent(
        request=_Echo(endpoint=ENDPOINT, model=MODEL),
        endpoint=ENDPOINT, model=MODEL, owner_id=OWNER_ID)

    from sitewise.project1.prompts import PROMPTS
    if 'ROUTING_DESIGN' not in PROMPTS:
        raise SystemExit('ROUTING_DESIGN is not registered; issuing an artifact that '
                         'binds an unregistered prompt would authorise a dispatch that '
                         'the dispatcher must refuse')

    return {
        'purpose': RD_PURPOSE,
        'consent_version': RD_CONSENT_VERSION,
        'authorized_by': 'PROJECT1 owner direction 2026-11-29',
        'operator_receipt': RECEIPTS.get(round_name, RECEIPT),
        'issued_at': datetime.now(timezone.utc).isoformat(),
        'actor_id': OWNER_ID,
        'consent_owner_id': OWNER_ID,
        'max_attempts': cap,
        'calls_requested': len(calls),
        # The output ceiling this round is approved at. R4-01 was truncated at
        # the deployment default of 4,000 because contract 1.2 made three prose
        # fields required; the remaining calls are approved with more room, and
        # the difference is recorded rather than assumed.
        'max_tokens': max_tokens,
        'max_tokens_deployment_default': provider_max_tokens(),
        'max_tokens_origin': ('AUTHORIZATION_OVERRIDE' if max_tokens is not None
                              else 'DEPLOYMENT_DEFAULT'),
        # Approved with the ceiling, because a large ceiling under a short read
        # timeout cannot complete: R4-02 spent an attempt proving that.
        'timeout_seconds': timeout_seconds,
        'timeout_deployment_default': provider_timeout_seconds(),
        'timeout_origin': ('AUTHORIZATION_OVERRIDE' if timeout_seconds is not None
                           else 'DEPLOYMENT_DEFAULT'),
        'prompt_key': 'ROUTING_DESIGN',
        'prompt_version': P.PROMPT_VERSION,
        # Read from the registry, not from build_prompt's return: that carries the
        # version, not the fingerprint. Binding a version while leaving the hash
        # unset is exactly the gap the dispatcher's second check exists to close.
        'prompt_fingerprint': PROMPTS['ROUTING_DESIGN'].fingerprint,
        'prompt_registered': True,
        'model': MODEL,
        'endpoint': ENDPOINT,
        'data_class': 'SYNTHETIC_NONHUMAN',
        'fielding_authorized': False,
        'publication_authorized': False,
        'adoption_authorized': False,
        'budget_at_issue': {'authorized_limit': status['authorized_limit'],
                            'spent': status['spent'],
                            'remaining': status['remaining']},
        'disclosure_shown': disclosure,
        'consent': consent,
        'calls': calls,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--round', default='cloud_round4',
                        help='record directory and authorization basename')
    parser.add_argument('--out', default=None)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--max-tokens', type=int, default=None,
                        help='output ceiling to approve; omit for the deployment default')
    parser.add_argument('--timeout', type=int, default=None,
                        help='read timeout to approve; must be sized for --max-tokens')
    parser.add_argument('--calls', default=None,
                        help='comma-separated call ids to authorize (default: all)')
    args = parser.parse_args()

    call_ids = [c.strip() for c in args.calls.split(',')] if args.calls else None
    artifact = build_artifact(args.round, max_tokens=args.max_tokens,
                              timeout_seconds=args.timeout, call_ids=call_ids)
    out = args.out or str(BACKEND / 'var' / f'{args.round}_authorization.json')

    if args.dry_run:
        print(json.dumps(artifact, indent=2, ensure_ascii=False))
        return 0
    target = save_authorization(artifact, out)
    print(f'wrote {target}')
    print(f"  purpose        {artifact['purpose']}")
    print(f"  prompt         {artifact['prompt_version']} "
          f"{artifact['prompt_fingerprint'][:16]}…")
    print(f"  calls          {len(artifact['calls'])} "
          f"({', '.join(sorted(artifact['calls']))})")
    print(f"  cap            {artifact['max_attempts']} "
          f"(budget remaining {artifact['budget_at_issue']['remaining']})")
    print(f"  max_tokens     {artifact['max_tokens']} "
          f"({artifact['max_tokens_origin']}, deployment default "
          f"{artifact['max_tokens_deployment_default']})")
    print(f"  timeout        {artifact['timeout_seconds']}s "
          f"({artifact['timeout_origin']}, deployment default "
          f"{artifact['timeout_deployment_default']}s)")
    print(f"  consent digest {artifact['consent']['consent_digest'][:16]}…")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
